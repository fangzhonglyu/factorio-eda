"""Run disposable Factorio measurements without changing a design or its export."""

import os
import re
import signal
import subprocess
import sys
import threading
from pathlib import Path

from ..nauvis.checkpoint import restore
from ..technology.engine import available
from ..technology.library import Technology
from ..vulcanus import stages as vulcanus
from ..vulcanus.plan import production_targets
from ..vulcanus.verify import verify
from . import maps, staged

STATUS = staged.SIMULATION


def _message(exc):
    """Prefer the specific failed placement or running check over a game startup log."""
    text = str(exc).strip() or type(exc).__name__
    if "Error while running event " in text:
        detail = text.split("Error while running event ", 1)[1].partition("\n")[2]
        detail = detail.partition("\nstack traceback:")[0].strip()
        if detail:
            return re.sub(r"^__[^/]+__/\w+\.lua:\d+:\s*", "", detail)[:750]
    return text[-1100:]


def _initial(settings, targets=None):
    warmup = staged.number(settings.get("warmup", 8), "Warmup minutes", 0, 30)
    minutes = staged.number(settings.get("minutes", 4), "Measurement minutes", 1, 30)
    return dict(
        state="idle",
        message="",
        settings=dict(warmup=warmup, minutes=minutes),
        second=0,
        totalSeconds=60 * (warmup + minutes),
        targets=targets or {},
        productionTargets=targets or {},
        samples=[],
    )


def _production_targets(folder, record):
    if "steps" in record:
        return production_targets(record)
    # Nauvis stores the planned output of each recipe in synthesis. Composed
    # factories additionally supply their declared outputs at macro interfaces.
    recipes = staged.stage_data(folder, "synthesis").get("recipes", ())
    steps = [
        row for row in (*recipes, *record.get("macros", ())) if isinstance(row.get("outputs"), dict)
    ]
    return production_targets(dict(targets=record["targets"], steps=steps))


def _refinement(folder):
    meta = staged.read(folder / "meta.json")
    if meta.get("stage") not in ("refinement", "export"):
        raise ValueError("Finish refinement before running the simulation.")
    if meta.get("mapSource") == "snapshot":
        raise ValueError("Import the original Factorio save to simulate this world.")
    return meta, staged.stage_data(folder, "refinement", True)[0]


class Jobs:
    """Each immutable revision has its own worker, samples and latest result."""

    def __init__(self):
        self.workers = {}
        self.lock = threading.RLock()

    def _running(self, key):
        worker = self.workers.get(key)
        if worker and worker.poll() is not None:
            self.workers.pop(key)
            return None
        return worker

    def status(self, key):
        with self.lock:
            path = staged.directory(key) / STATUS
            if not path.is_file():
                return _initial({})
            worker = self._running(key)
            state = staged.read(path)
            if "productionTargets" not in state:
                # Existing runs lack consumption counters. Recover the plan
                # without estimating past consumption or changing saved files.
                record = staged.stage_data(path.parent, "refinement", True)[0]
                gross = state["productionTargets"] = _production_targets(path.parent, record)
                for output in state.get("report", {}).get("outputs", ()):
                    output["productionTarget"] = gross[output["name"]]
            if state["state"] == "running" and not worker:
                state.update(
                    state="failed", message="The simulation was interrupted. Run it again."
                )
            return state

    def start(self, key, settings, engine):
        with self.lock:
            if self._running(key):
                raise ValueError("This revision is already being simulated.")
            folder = staged.directory(key)
            _, record = _refinement(folder)
            state = _initial(settings, record["targets"])
            state["productionTargets"] = _production_targets(folder, record)
            if not available(engine):
                raise ValueError("Select a local Factorio installation with Space Age.")
            state.update(state="running", message="Preparing a private Factorio simulation")
            staged.save(folder / STATUS, state)
            try:
                self.workers[key] = subprocess.Popen(
                    [sys.executable, "-m", __name__, str(folder.resolve()), str(engine.resolve())],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
            except OSError as exc:
                state.update(state="failed", message="Could not launch the simulation worker.")
                staged.save(folder / STATUS, state)
                raise ValueError(state["message"]) from exc
            return state

    def cancel(self, key):
        with self.lock:
            worker = self._running(key)
            if not worker:
                return self.status(key)
            try:
                os.killpg(worker.pid, signal.SIGTERM)
                worker.wait(timeout=4)
            except subprocess.TimeoutExpired:
                os.killpg(worker.pid, signal.SIGKILL)
                worker.wait()
            except ProcessLookupError:
                worker.wait()
            self.workers.pop(key)
            path = staged.directory(key) / STATUS
            state = staged.read(path)
            if state["state"] == "running":
                state.update(state="cancelled", message="Simulation stopped")
                staged.save(path, state)
            return state

    def close(self):
        with self.lock:
            for key in tuple(self.workers):
                self.cancel(key)


def run(folder, engine):
    """Read the refined checkpoint and publish live counts from the running game."""
    path = folder / STATUS
    state = staged.read(path)
    settings = state["settings"]

    def send(_, message):
        state["message"] = message
        staged.save(path, state)

    def sample(row):
        second = row["second"]
        if second != state["second"] + 5 or second > state["totalSeconds"]:
            raise ValueError("Factorio returned incomplete simulation samples.")
        state["samples"].append(row)
        state["second"] = second
        send("stage", "Warming up" if second < settings["warmup"] * 60 else "Measuring production")

    try:
        meta, record = _refinement(folder)
        terrain = staged.stage_data(folder, "map")
        tech = Technology.load(staged.LIBRARY)
        world = (
            maps.archive(meta["settings"]["map"]["world"])
            if meta.get("mapSource") == "world"
            else None
        )
        if terrain.get("surface") == "vulcanus":
            send("stage", "Building the refined layout on Vulcanus")
            report = verify(
                dict(record, blueprint=vulcanus.blueprint(tech, record)),
                engine,
                tech=tech,
                terrain=terrain,
                world=world,
                on_sample=sample,
                **settings,
            )
        else:
            factory = restore(record, tech, terrain)
            report = staged._verify(
                terrain,
                factory,
                send,
                engine,
                world=world,
                settings=settings,
                on_sample=sample,
            )
            report.update(engine=tech.version, surface="nauvis", built=len(factory.entities))
            # Use only whole-minute snapshots, so each produced or consumed
            # unit in the measurement window contributes exactly once.
            end_times = {60 * minute for minute in report["minutes"]}
            measured = [s for s in state["samples"] if s["second"] in end_times]
            if len(measured) != len(end_times):
                raise ValueError("Factorio did not return all production samples.")
            for output in report["outputs"]:
                name = output["name"]
                output["productionTarget"] = state["productionTargets"][name]
                for field in ("produced", "consumed"):
                    output[field] = sum(row[field][name] for row in measured) / len(measured)
        if state["second"] != state["totalSeconds"]:
            raise ValueError("Factorio stopped before the last measurement.")
        state.update(state="complete", message="Simulation complete", report=report)
    except Exception as exc:
        state.update(state="failed", message=_message(exc))
    staged.save(path, state)


if __name__ == "__main__":
    # SIGTERM also reaches the game in this private process group. Unwind
    # temporary-directory contexts when the user cancels an active benchmark.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    run(Path(sys.argv[1]), Path(sys.argv[2]))
