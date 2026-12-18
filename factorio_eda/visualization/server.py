"""Serve the design workspace over loopback. Keep browser connections separate from jobs."""

import argparse
import gzip
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import uuid
from functools import lru_cache
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from ..nauvis import policy
from ..nauvis.stages import STAGES, plan
from ..technology.engine import DEFAULT_ENGINE, available
from ..technology.library import Technology
from ..vulcanus import stages as vulcanus
from ..vulcanus.plan import catalog as vulcanus_catalog
from ..vulcanus.plan import import_choices
from . import cells, expansion, game_icons, installation, simulation, space_age, staged
from . import maps as world_maps
from .dashboard import dashboard
from .design import JOBS, LIBRARY, ROOT, catalog, validate
from .studio import render_data, replay_page, research_icons, symbols, workspace_page


class Workspace:
    """One active compiler and independent simulations for saved revisions."""

    def __init__(self, engine):
        engine, self.save_directory = installation.configured(engine)
        self.engine = engine.resolve()
        self.tech = Technology.load(LIBRARY)
        self.items = catalog(self.tech)
        self.game_icons = game_icons.icons(self.tech, self.engine)
        self.icons = symbols(self.tech, self.items)
        self.icons.update({k: f"/api/game-icon/{k}.png" for k in self.game_icons})
        self.expansion = lru_cache(maxsize=1)(
            lambda: space_age.catalog(self.tech, LIBRARY.with_name("prototypes.json"))
        )
        self.sheets = {}
        self.research_icons = research_icons(self.tech, self.engine)
        self.templates = lru_cache(maxsize=1)(lambda: cells.templates(self.tech, self.items))
        self.estimate_lock = threading.Lock()
        self.cached_forecast = lru_cache(maxsize=12)(self._forecast)
        self.estimate = lru_cache(maxsize=32)(self._estimate)
        self.lock = threading.RLock()
        self.worker = None
        self.active = None
        self.simulations = simulation.Jobs()
        JOBS.mkdir(parents=True, exist_ok=True)

    def running(self):
        with self.lock:
            if self.worker is not None and self.worker.poll() is None:
                return self.active

    def config(self):
        active = self.running()
        maps = {77} if (ROOT / "nauvis-resource/terrain.json").exists() else set()
        maps.update(
            int(p.parent.name)
            for p in (ROOT / "map-survey").glob("*/terrain.json")
            if p.parent.name.isdigit()
        )
        designs = list(staged.history(active))
        versions = [d.pop("macroVersions") for d in designs]
        products = vulcanus_catalog(self.tech)
        return dict(
            inputItems=sorted(set(self.items).difference(self.tech.fluids) | set(staged.RAW)),
            inputFluids=staged.INPUT_FLUIDS,
            recipeInputs={
                key: [item["name"] for item in self.tech.recipes[key]["ingredients"]]
                for key in self.items
                if key in self.tech.recipes
            },
            synthesis=policy.catalog(self.tech),
            researchIcons=sorted(self.research_icons),
            previewSteps=staged.PREVIEW_STEPS,
            macros=[group[0] for group in versions if group],
            macroRevisions={m["id"]: m for group in versions for m in group[1:]},
            items=self.items,
            fluids=[k for k in self.items if k in self.tech.fluids],
            stages=STAGES,
            vulcanus=dict(
                version=self.tech.version,
                products=products,
                sources={k: import_choices(self.tech, products, [k]) for k in products},
                fluids=sorted(self.tech.fluids.keys() & products.keys()),
                engine=available(self.engine),
            ),
            designs=designs,
            blueprint=True,
            simulation=True,
            mapLimits=dict(
                radius=world_maps.MAX_RADIUS,
                chunks=world_maps.MAX_CHUNKS,
                uploadBytes=world_maps.MAX_UPLOAD,
            ),
            nextName=staged.unique_name(None, (d["name"] for d in designs)),
            active=active,
            surveys=[
                dict(
                    seed=seed,
                    radius=384,
                    world=f"/map-survey/{seed}/Nauvis-{seed}-unbuilt.zip"
                    if (ROOT / f"map-survey/{seed}/Nauvis-{seed}-unbuilt.zip").is_file()
                    else None,
                )
                for seed in sorted(maps)
            ],
            export=available(self.engine),
        )

    def _estimate(self, order, inputs=(), modules=()):
        # Independent of any map, so editing a rate never starts a survey or a placement.
        sample = dict(radius=384, water=[], cliffs=[], nests=[], resources={})
        with self.estimate_lock:
            result, _ = plan(
                self.tech,
                dict(order),
                sample,
                lambda *_: None,
                inputs=dict(inputs),
                macros=staged.macros(
                    [
                        dict(id=k, x=x, y=y, **({"outputs": list(outputs)} if outputs else {}))
                        for k, x, y, outputs in modules
                    ]
                ),
            )
        return result

    def _forecast(self, key, seed):
        from ..nauvis.belts.routability import estimate
        from ..nauvis.checkpoint import restore

        folder = staged.directory(key)
        records = staged.read(staged.data_path(folder, "placement", True))
        selected = next((r for r in records if r["seed"] == seed), None)
        if not selected:
            return None
        f = restore(selected, self.tech, staged.read(staged.data_path(folder, "map")))
        return estimate(f, f.nets)

    def design(self, key):
        # Older checkpoints retain their geometry. Compare the new prediction
        # against the real paths in the same saved placement without rerouting.
        from ..nauvis.belts.congestion import measured

        data = staged.status(key, self.running())
        if data.get("surface") == "vulcanus":
            return data
        for stage in ("placement", "routing", "refinement"):
            result = data["results"].get(stage)
            if not result or result["estimate"].get("model") == "directed-v1":
                continue
            forecast = self.cached_forecast(key, result["seed"])
            if forecast is None:
                continue
            result["estimate"] = forecast
            if stage != "placement":
                events = result["trace"]["events"]
                paths = {e["net"]: e["path"] for e in events if "path" in e}
                result["routing"]["actual"] = measured(paths.items(), events, forecast)
        return data

    def start(self, order, *, stages=False):
        with self.lock:
            if self.running():
                raise ValueError("A run is already active. Wait for it or cancel it first.")
            if stages:
                key = staged.create(order, self.items, tech=self.tech)
                folder = staged.directory(key)
                module = "staged"
            else:
                validate(order, self.items)
                key = uuid.uuid4().hex
                folder = JOBS / key
                folder.mkdir()
                (folder / "request.json").write_text(json.dumps(order))
                module = "design"
            with (folder / "compiler.log").open("w") as log:
                self.worker = subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        f"factorio_eda.visualization.{module}",
                        str(folder),
                        str(self.engine),
                    ],
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
            self.active = key
            return key

    def pause(self, key):
        with self.lock:
            if self.running() != key:
                raise ValueError("This design has already stopped")
            (staged.directory(key) / "pause").touch()

    def cancel(self, key):
        with self.lock:
            if not key or self.running() != key:
                raise ValueError("This run is no longer active")
            os.killpg(self.worker.pid, signal.SIGTERM)
            try:
                self.worker.wait(timeout=4)
            except subprocess.TimeoutExpired:
                os.killpg(self.worker.pid, signal.SIGKILL)
                self.worker.wait()
            if (staged.DESIGNS / key).is_dir():
                path = staged.directory(key) / "meta.json"
                meta = staged.read(path)
                if meta.get("state") == "running":
                    meta.update(
                        state="cancelled",
                        message="Cancelled. Completed checkpoints are available.",
                        activeStage=None,
                    )
                    staged.save(path, meta)
                return
            result = JOBS / key / "result.json"
            if not result.exists():
                result.write_text(json.dumps({"state": "cancelled", "message": "Run cancelled"}))

    def history(self):
        files = sorted(JOBS.glob("*/request.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for path in files:
            key = path.parent.name
            if not re.fullmatch("[0-9a-f]{32}", key):
                continue
            try:
                order = json.loads(path.read_text())
                result = self.status(key)
                production = path.with_name("production.json")
                measurements = (
                    json.loads(production.read_text())["outputs"] if production.exists() else []
                )
                seed = result.get("seed")
                winner = next(
                    (
                        v
                        for v in result.get("placement", {}).get("candidates", [])
                        if v["settings"]["seed"] == seed
                    ),
                    {},
                )
                yield dict(
                    id=key,
                    order=order,
                    state=result["state"],
                    time=int(path.stat().st_mtime),
                    seed=seed,
                    area=winner.get("area"),
                    cost=winner.get("raw_cost"),
                    travel=winner.get("travel"),
                    entities=result.get("entities"),
                    measurements=measurements,
                )
            except (OSError, ValueError):
                continue

    def status(self, key):
        if self.running() == key:
            return {"state": "running"}
        path = JOBS / key / "result.json"
        if path.is_file():
            return json.loads(path.read_text())
        return {"state": "error", "message": "The compiler stopped before completing the run."}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        art = self.path.startswith(("/api/game-icon/", "/api/research-icon/"))
        self.send_header("Cache-Control", "private, max-age=3600" if art else "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def reply(self, data, status=200, mime="application/json", attachment=None):
        if not isinstance(data, bytes):
            data = json.dumps(data).encode()
        self.send_response(status)
        if attachment:
            self.send_header("Content-Disposition", f'attachment; filename="{attachment}"')
        if (
            len(data) > 32768
            and mime != "image/png"
            and "gzip" in self.headers.get("Accept-Encoding", "")
        ):
            data = gzip.compress(data, compresslevel=1)
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        return re.fullmatch(r"(localhost|127\.0\.0\.1|\[::1\])(:[0-9]{1,5})?", host) and (
            not origin or origin == "http://" + host
        )

    def do_POST(self):
        if not self.local() or self.headers.get("X-Factorio-EDA") != "1":
            return self.reply({"message": "Use the local dashboard to start a run"}, 403)
        path = urlsplit(self.path).path
        app = self.server.workspace
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if path == "/api/worlds":
                if not available(app.engine):
                    raise ValueError(
                        "Importing worlds requires a local Factorio installation with Space Age"
                    )
                try:
                    key = world_maps.receive(self.rfile, length)
                except OSError as exc:
                    raise ValueError(
                        "Unable to store this world. Check the available disk space."
                    ) from exc
                return self.reply({"id": key}, 201)
            limit = {
                "/api/import": 128 * 1024 * 1024,
                "/api/designs": 16 * 1024 * 1024,
                "/api/space-age/plan": 256 * 1024,
            }.get(path, 4096)
            if not 0 <= length <= limit:
                raise ValueError("Request is too large")
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object")
            if match := re.fullmatch(r"/api/designs/([0-9a-f]{32})/simulation(/cancel)?", path):
                if match[2]:
                    return self.reply(app.simulations.cancel(match[1]))
                return self.reply(app.simulations.start(match[1], body, app.engine), 202)
            if path == "/api/installation":
                with app.lock:
                    if body.get("configure") is True:
                        if app.running():
                            raise ValueError(
                                "Wait for the current job before changing Factorio installations."
                            )
                        app.engine, app.save_directory = installation.choose(body, app.tech.version)
                        app.game_icons = game_icons.icons(app.tech, app.engine)
                        app.icons = symbols(app.tech, app.items)
                        app.icons.update({k: f"/api/game-icon/{k}.png" for k in app.game_icons})
                        app.research_icons = research_icons(app.tech, app.engine)
                        app.sheets.clear()
                    details = installation.describe(app.engine, app.save_directory)
                    if body.get("configure") is True:
                        details["gameIcons"] = sorted(app.game_icons)
                    return self.reply(details)
            if path == "/api/worlds/local":
                return self.reply(
                    installation.copy_save(app.engine, app.save_directory, body.get("id")), 201
                )
            if path == "/api/space-age/rates":
                return self.reply(expansion.calculate(app.tech, body))
            if path == "/api/space-age/plan":
                return self.reply(space_age.plan(app.tech, body.get("steps")))
            if path == "/api/runs":
                return self.reply({"id": app.start(body)}, 202)
            if path == "/api/designs":
                key = app.start(body, stages=True)
                m = staged.read(staged.directory(key) / "meta.json")
                return self.reply({"id": key, "name": m["name"]}, 202)
            if path == "/api/estimate":
                if body.get("surface") == "vulcanus":
                    return self.reply(vulcanus.planning(app.tech, body)[0])
                inputs, modules = staged.boundary(body, app.items, 1024)
                items = staged.targets(body.get("targets"), app.items, allow_empty=bool(modules))
                return self.reply(
                    app.estimate(
                        tuple(items.items()),
                        tuple(inputs.items()),
                        tuple(
                            (m["id"], m["x"], m["y"], tuple(m.get("outputs", ()))) for m in modules
                        ),
                    )
                )
            if path == "/api/import":
                with app.lock:
                    key = staged.upload(body, app.tech, app.items)
                return self.reply({"id": key}, 201)
            if match := re.fullmatch(r"/api/designs/([0-9a-f]{32})/(rename|save-as)", path):
                with app.lock:
                    action = staged.rename if match[2] == "rename" else staged.save_as
                    result = action(match[1], body.get("name"), app.running())
                if match[2] == "rename":
                    return self.reply({"name": result})
                return self.reply({"id": result}, 201)
            if match := re.fullmatch(r"/api/designs/([0-9a-f]{32})/(pause|cancel)", path):
                if match[2] == "pause":
                    app.pause(match[1])
                else:
                    app.cancel(match[1])
                return self.reply({"id": match[1]})
            if match := re.fullmatch(r"/api/runs/([0-9a-f]{32})/cancel", path):
                app.cancel(match[1])
                return self.reply({"id": match[1]})
        except (
            ValueError,
            KeyError,
            TypeError,
            IndexError,
            AttributeError,
            OverflowError,
            ZeroDivisionError,
        ) as err:
            return self.reply({"message": str(err)}, 400)
        return self.reply({"message": "Unknown request"}, 404)

    def stream(self, key, *, stages=False):
        app = self.server.workspace
        folder = staged.directory(key) if stages else JOBS / key
        if not stages and not (folder / "request.json").is_file():
            return self.reply({"message": "Run unavailable"}, 404)
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        self.close_connection = True
        path = folder / "events.jsonl"
        try:
            while not path.exists() and app.running() == key:
                time.sleep(0.05)
            if path.exists():
                with path.open("rb") as stream:
                    tail = b""
                    while True:
                        running = app.running() == key
                        chunk = stream.read(65536)
                        if chunk:
                            # A cancel can interrupt a large write. Only expose
                            # full JSON records to the browser.
                            tail += chunk
                            if b"\n" in chunk:
                                records, tail = tail.rsplit(b"\n", 1)
                                self.wfile.write(records + b"\n")
                        elif running:
                            time.sleep(0.025)
                        else:
                            break
            # Include a terminal record even if the worker was cancelled or crashed.
            state = staged.status(key, app.running(), results=False) if stages else app.status(key)
            self.wfile.write(b"\n" + json.dumps(["end", state]).encode() + b"\n")
        except (BrokenPipeError, ConnectionResetError):
            return

    def do_GET(self):
        if not self.local():
            return self.reply({"message": "Connect through localhost"}, 403)
        path = urlsplit(self.path).path
        app = self.server.workspace
        try:
            if path in ("/", "/index.html"):
                return self.reply(workspace_page(app.icons), mime="text/html; charset=utf-8")
            if path in ("/archive/", "/archive"):
                self.send_response(302)
                self.send_header("Location", "/archive.html")
                self.end_headers()
                return
            if path == "/archive.html":
                page = (ROOT / "index.html").read_bytes().replace(b"/*SERVICE*/false", b"true")
                return self.reply(page, mime="text/html; charset=utf-8")
            if path == "/replay.html":
                q = parse_qs(urlsplit(self.path).query)
                key = q.get("job", [""])[0]
                return self.reply(
                    replay_page(key, app.icons, q.get("stage", [None])[0]),
                    mime="text/html; charset=utf-8",
                )
            if path == "/api/space-age":
                return self.reply(app.expansion())
            if match := re.fullmatch(r"/api/game-icon/((?:recipe/)?[a-zA-Z0-9_-]+)\.png", path):
                if file := app.game_icons.get(match[1]):
                    return self.reply(file.read_bytes(), mime="image/png")
                return self.reply({"message": "No matching local icon"}, 404)
            if path == "/api/config":
                return self.reply(app.config())
            if match := re.fullmatch(r"/api/designs/([0-9a-f]{32})/simulation", path):
                return self.reply(app.simulations.status(match[1]))
            if match := re.fullmatch(r"/api/designs/([0-9a-f]{32})/render", path):
                return self.reply(render_data(match[1], app.tech, app.engine, app.sheets))
            if match := re.fullmatch(r"/api/sprites/([0-9a-f]{64})\.png", path):
                if file := app.sheets.get(match[1]):
                    return self.reply(file.read_bytes(), mime="image/png")
                return self.reply({"message": "No matching local artwork"}, 404)
            if path == "/api/cells":
                with app.estimate_lock:
                    templates = app.templates()
                return self.reply([*cells.discovered(ROOT), templates])
            if match := re.fullmatch(r"/api/research-icon/([a-z0-9-]+)\.png", path):
                file = app.research_icons.get(match[1])
                if file:
                    return self.reply(file.read_bytes(), mime="image/png")
                return self.reply({"message": "Technology artwork unavailable"}, 404)
            if match := re.fullmatch(
                r"/api/designs/([0-9a-f]{32})(?:/(events|checkpoint/([a-z]+)))?", path
            ):
                if match[2] == "events":
                    return self.stream(match[1], stages=True)
                if match[3]:
                    payload = staged.download(match[1], match[3], app.tech)
                    return self.reply(payload, attachment=f"factory-{match[1][:8]}-{match[3]}.json")
                return self.reply(app.design(match[1]))
        except (ValueError, FileNotFoundError) as err:
            return self.reply({"message": str(err)}, 404)
        if path == "/api/runs":
            return self.reply(
                dict(
                    items=app.items,
                    runs=list(app.history()),
                    active=app.running(),
                    export=True,
                )
            )
        if match := re.fullmatch(r"/api/runs/([0-9a-f]{32})/events", path):
            return self.stream(match[1])
        if not Path(self.translate_path(path)).resolve().is_relative_to(ROOT.resolve()):
            return self.send_error(404)
        super().do_GET()

    def list_directory(self, path):
        self.send_error(404)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--engine", type=Path, default=DEFAULT_ENGINE)
    args = parser.parse_args()
    if not LIBRARY.exists():
        parser.error("Run make technology first to extract the Space Age library")
    dashboard(ROOT)
    app = Workspace(args.engine)
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.workspace = app
        print(f"Design workspace at http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            if key := app.running():
                app.cancel(key)
        finally:
            app.simulations.close()


if __name__ == "__main__":
    main()
