"""Independent Studio simulations stream real game data and leave revisions unchanged."""

import io
import json
import os
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from factorio_eda.verification.live import benchmark
from factorio_eda.visualization import simulation, staged
from factorio_eda.visualization.design import catalog
from factorio_eda.visualization.server import Handler


def test_follows_partial_measurements_while_game_is_running(tmp_path):
    output = tmp_path / "script-output"
    output.mkdir()
    first_read = threading.Event()
    received = []

    def run(*args):
        assert args == ("--benchmark", "test.zip", "--benchmark-ticks", "600")
        with (output / "progress.jsonl").open("w") as stream:
            stream.write('{"second":5}\n{"seco')
            stream.flush()
            assert first_read.wait(timeout=5)
            stream.write('nd":10}\n')
        return "done"

    def accept(row):
        received.append(row)
        first_read.set()

    game = SimpleNamespace(path=tmp_path, run=run)
    assert benchmark(game, "test.zip", 600, accept) == "done"
    assert received == [{"second": 5}, {"second": 10}]


@pytest.mark.parametrize(
    "settings",
    [
        {"warmup": True},
        {"warmup": -1},
        {"warmup": 31},
        {"minutes": 0},
        {"minutes": 31},
        {"minutes": 1.5},
    ],
)
def test_reject_invalid_simulation_options(settings):
    with pytest.raises(ValueError, match="minutes"):
        simulation._initial(settings)


def _request(app, key, body=None, suffix=""):
    handler = Handler.__new__(Handler)
    handler.path = f"/api/designs/{key}/simulation{suffix}"
    handler.local = lambda: True
    handler.server = SimpleNamespace(workspace=app)
    handler.reply = lambda data, status=200: (status, data)
    if body is None:
        return handler.do_GET()
    data = json.dumps(body).encode()
    handler.headers = {"Content-Length": str(len(data)), "X-Factorio-EDA": "1"}
    handler.rfile = io.BytesIO(data)
    return handler.do_POST()


def test_idle_and_interrupted_status_do_not_modify_stages(tmp_path, monkeypatch):
    monkeypatch.setattr(staged, "DESIGNS", tmp_path)
    key = "9" * 32
    folder = tmp_path / key
    folder.mkdir()
    meta = dict(stage="routing", state="complete")
    staged.save(folder / "meta.json", meta)
    app = SimpleNamespace(simulations=simulation.Jobs(), engine=tmp_path)
    code, state = _request(app, key)
    assert code == 200 and state["state"] == "idle"
    assert state["settings"] == dict(warmup=8, minutes=4)
    code, error = _request(app, key, {})
    assert code == 400 and "refinement" in error["message"]
    staged.save(folder / simulation.STATUS, dict(state, state="running"))
    assert _request(app, key)[1]["state"] == "failed"
    assert staged.read(folder / "meta.json") == meta


@pytest.mark.skipif(not os.environ.get("EDA_TEST_ENGINE"), reason="Requires Factorio Space Age")
@pytest.mark.parametrize(
    "surface,stage,warmup", [("nauvis", "refinement", 1), ("vulcanus", "export", 0)]
)
def test_live_simulation_on_both_planets(tmp_path, monkeypatch, libraries, surface, stage, warmup):
    monkeypatch.setattr(staged, "DESIGNS", tmp_path)
    tech = libraries["space-age"]
    blank = dict(
        surface=surface,
        seed=77,
        peaceful=True,
        radius=128,
        blank=True,
        water=[],
        cliffs=[],
        nests=[],
        resources={},
    )
    settings = dict(map=dict(surface=surface, terrain=blank))
    if surface == "nauvis":
        settings.update(
            planning=dict(
                targets={"iron-gear-wheel": 60, "automation-science-pack": 60},
                inputs={"iron-plate": None, "copper-plate": None},
            ),
            placement=dict(iterations=2000),
        )
    else:
        settings.update(planning=dict(targets={"metallurgic-science-pack": 60}))
    key = staged.create(dict(until=stage, settings=settings), catalog(tech), tech=tech)
    folder = staged.directory(key)
    staged.run(folder, None)
    meta = staged.read(folder / "meta.json")
    assert meta["stage"] == stage, meta.get("message")
    originals = {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}
    jobs = simulation.Jobs()
    app = SimpleNamespace(simulations=jobs, engine=Path(os.environ["EDA_TEST_ENGINE"]))
    options = dict(warmup=warmup, minutes=2)
    try:
        code, start = _request(app, key, options)
        assert code == 202 and start["state"] == "running"
        assert _request(app, key, options)[0] == 400
        assert _request(app, key, {}, "/cancel")[1]["state"] == "cancelled"
        code, start = _request(app, key, options)
        assert code == 202 and start["targets"] == settings["planning"]["targets"]
        gross = dict(start["targets"])
        if surface == "nauvis":
            gross["iron-gear-wheel"] = 120
        assert start["productionTargets"] == gross
        assert start["samples"] == []
        observed = False
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            code, state = _request(app, key)
            assert code == 200
            if state["state"] != "running":
                break
            if 0 < state["second"] < state["totalSeconds"]:
                observed = True
            time.sleep(0.04)
        assert state["state"] == "complete", state.get("message")
        assert observed
        assert state["totalSeconds"] == state["second"] == 60 * (warmup + 2)
        assert state["report"]["minutes"] == [warmup + 1, warmup + 2]
        assert [row["second"] for row in state["samples"]] == list(range(5, state["second"] + 1, 5))
        rates = {r["second"]: r["rates"] for r in state["samples"]}
        produced = {r["second"]: r["produced"] for r in state["samples"]}
        assert all(row.keys() == start["targets"].keys() for row in produced.values())
        usage = {r["second"]: r["consumed"] for r in state["samples"]}
        assert all(row.keys() == start["targets"].keys() for row in usage.values())
        assert any(rates[t] != produced[t] for t in rates)
        for output in state["report"]["outputs"]:
            assert [rates[60 * i][output["name"]] for i in state["report"]["minutes"]] == output[
                "counts"
            ]
            assert output["average"] > 0
            made = [produced[60 * i][output["name"]] for i in state["report"]["minutes"]]
            assert sum(made) > 0
            assert sum(made) / len(made) == pytest.approx(output["produced"])
            used = [usage[60 * i][output["name"]] for i in state["report"]["minutes"]]
            assert sum(used) / len(used) == pytest.approx(output["consumed"])
            assert (output["consumed"] > 0) == (output["name"] == "iron-gear-wheel")
            assert output["productionTarget"] == gross[output["name"]]
        assert simulation.Jobs().status(key) == state
        assert {
            p.name: p.read_bytes() for p in folder.iterdir() if p.name in originals
        } == originals
        assert not list(folder.glob("*.zip"))
    finally:
        jobs.close()


def test_only_completed_measurements_follow_reused_refinement(tmp_path, monkeypatch, libraries):
    monkeypatch.setattr(staged, "DESIGNS", tmp_path)
    monkeypatch.setattr(
        staged,
        "survey_vulcanus",
        lambda *a, **kw: dict(
            seed=77,
            surface="vulcanus",
            radius=128,
            resources={},
            obstacles=dict(lava=[], cliffs=[], territory=[]),
        ),
    )
    tech = libraries["space-age"]
    items = catalog(tech)
    key = staged.create(
        dict(until="refinement", settings=dict(map=dict(surface="vulcanus", seed=77))),
        items,
        tech=tech,
    )
    folder = staged.directory(key)
    staged.run(folder, None)
    assert staged.status(key)["stage"] == "refinement"
    status = dict(simulation._initial({}), state="complete", report=dict(passed=False))
    staged.save(folder / simulation.STATUS, status)

    def next_revision(**order):
        return staged.directory(staged.create(dict(parent=key, **order), items, tech=tech))

    export = next_revision(stage="export")
    staged.run(export, None)
    assert (export / "blueprint.txt").is_file()
    expanded = next_revision(stage="map", expand=[[8, 1]])
    fork = staged.directory(staged.save_as(key, "Fork"))
    rerun = next_revision(stage="refinement")
    assert not (rerun / simulation.STATUS).exists()
    for state in ("running", "failed", "cancelled"):
        staged.save(folder / simulation.STATUS, dict(status, state=state))
        assert not (next_revision(stage="export") / simulation.STATUS).exists()
    for dest in (export, expanded, fork):
        assert staged.read(dest / simulation.STATUS) == status
