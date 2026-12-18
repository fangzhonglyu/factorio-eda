"""Persistent, branchable stage runs for the design studio. All on-disk state is data."""

import base64
import gzip
import json
import os
import re
import sys
import time
import traceback
import uuid
from copy import deepcopy
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

from ..nauvis.belts.extraction import floorplan_settings
from ..nauvis.checkpoint import dump, restore
from ..nauvis.interfaces import INPUT_FLUIDS, macro_spec, make_macro
from ..nauvis.plan import FLUID_OUTPUTS, RAW
from ..nauvis.policy import normalize
from ..nauvis.run import build
from ..nauvis.stages import DEFAULT_SETTINGS, STAGES, floorplan, physical, plan, synthesis
from ..technology.library import Technology
from .design import LIBRARY, ROOT, check_collectors, survey

DESIGNS = ROOT / "designs"
FORMAT = "factorio-eda/nauvis-checkpoint-v1"
ARTIFACTS = ("factory.zip", "blueprint.txt")


def number(value, label, lo, hi, *, whole=True):
    types = (int,) if whole else (float, int)
    if type(value) not in types or not lo <= value <= hi or not isfinite(value):
        raise ValueError(f"{label} must be between {lo} and {hi}")
    return value


def targets(values, items):
    if not isinstance(values, dict) or not values:
        raise ValueError("Select at least one product")
    for k, v in values.items():
        if k not in items:
            raise ValueError(f"Unsupported product {k}")
        number(v, k + " per minute", 1, 72000 if k in FLUID_OUTPUTS else 1500)
    return values


def valid_map(data):
    if not isinstance(data, dict) or data.get("peaceful") is not True:
        raise ValueError("Load a peaceful Nauvis terrain.json survey")
    r = number(data.get("radius"), "Survey radius", 16, 1024)
    number(data.get("seed"), "Map seed", 1, 4294967295)
    if not isinstance(data.get("resources"), dict):
        raise ValueError("Survey has no resource data")

    def coordinates(name, points, n):
        if not isinstance(points, list):
            raise ValueError(f"Missing or invalid {name} data")
        for p in points:
            if not isinstance(p, list) or len(p) != n or any(type(v) is not int for v in p):
                raise ValueError(f"Invalid {name} coordinates")
            if any(abs(v) > r + 16 for v in (p if n == 4 else p[:2])):
                raise ValueError(f"{name} is outside the survey")
            if n == 3 and not 0 < p[2] <= 4294967295:
                raise ValueError("Invalid ore quantity")
            if n == 4 and (p[2] <= p[0] or p[3] <= p[1]):
                raise ValueError("Invalid cliff bounds")

    for k, pts in data["resources"].items():
        coordinates(k, pts, 3)
    for key, n in (("water", 2), ("cliffs", 4), ("nests", 2)):
        coordinates(key, data.get(key), n)
    return data


def boundary(options, items, radius=384):
    inputs = options.get("inputs", {})
    allowed = (set(items) - set(FLUID_OUTPUTS)) | set(RAW) | set(INPUT_FLUIDS)
    if not isinstance(inputs, dict) or inputs.keys() - allowed:
        raise ValueError("Choose a supported item or fluid input")
    for key, cap in inputs.items():
        if cap is not None:
            number(cap, key + " supply", 0.001, 1000000, whole=False)
    modules = options.get("macros", [])
    if not isinstance(modules, list):
        raise ValueError("Choose a list of saved macros")
    for m in modules:
        if (
            not isinstance(m, dict)
            or not isinstance(m.get("id"), str)
            or not re.fullmatch("[0-9a-f]{32}", m["id"])
        ):
            raise ValueError("Choose a saved factory module")
        for axis in "xy":
            number(m.get(axis), "Macro " + axis, -radius, radius - 1)
    return inputs, modules


def macros(placements):
    modules = []
    for m in placements:
        folder = directory(m["id"])
        spec = read(folder / "meta.json").get("macro")
        if not spec:
            raise ValueError("Select a refined single-output factory with belt inputs")
        record = read(data_path(folder, "refinement", True))[0]
        modules.append(make_macro(record, spec, m))
    return modules


def validate(settings, items, through, radius=384):
    number(settings["map"].get("seed"), "Map seed", 1, 4294967295)
    if through == "map":
        return
    products = targets(settings["planning"].get("targets"), items)
    boundary(settings["planning"], items, radius)
    center = settings["planning"].get("center")
    if center is not None:
        if not isinstance(center, list) or len(center) != 2:
            raise ValueError("Choose both center coordinates or leave both automatic")
        for coord in center:
            number(coord, "Factory center", -radius, radius - 1)
    if through == "planning":
        return
    normalize(settings["synthesis"])
    if through == "synthesis":
        return
    floorplan_settings(settings["floorplan"], products, radius)
    if through == "floorplan":
        return
    for k, low, high in (
        ("seed", 1, 999999),
        ("iterations", 1, 500000),
        ("gap", 2, 16),
        ("vertical", 0, 8),
        ("balance", 0, 1),
        ("trials", 1, 4),
    ):
        number(settings["placement"][k], k.capitalize(), low, high, whole=k != "balance")
    if through == "placement":
        return
    number(settings["routing"]["retries"], "Router retries", 0, 150)
    for k in ("routing", "refinement"):
        if type(settings[k]["repair"]) is not bool:
            raise ValueError("Choose whether to repair violations")
    if type(settings["refinement"]["cleanup"]) is not bool:
        raise ValueError("Choose whether to clean up routes")
    if settings["refinement"]["objective"] not in ("materials", "area", "balanced"):
        raise ValueError("Unknown refinement objective")


def encode(data):
    return json.dumps(data, separators=(",", ":"), allow_nan=False).encode()


def save(path, data):
    """Publish a file only after all its bytes have been written."""
    payload = encode(data)
    tmp = path.with_suffix(".part")
    tmp.write_bytes(gzip.compress(payload, compresslevel=1) if path.suffix == ".gz" else payload)
    tmp.replace(path)


def read(path):
    payload = path.read_bytes()
    return json.loads(gzip.decompress(payload) if path.suffix == ".gz" else payload)


def completed(stage):
    return STAGES[: STAGES.index(stage) + 1] if stage else ()


def data_path(folder, stage, internal=False):
    if stage not in STAGES:
        raise ValueError("Unknown stage")
    return folder / (stage + (".state" if internal else "") + ".json.gz")


def directory(key):
    if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{32}", key):
        raise ValueError("Invalid design ID")
    folder = DESIGNS / key
    if not (folder / "meta.json").is_file():
        raise ValueError("Design unavailable")
    return folder


def history(active=None):
    for path in sorted(DESIGNS.glob("*/meta.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        m = read(path)
        item = {
            k: m.get(k)
            for k in ("id", "name", "time", "stage", "state", "parent", "message", "macro")
        }
        if item["state"] == "running" and active != item["id"]:
            item["state"] = "paused"
        item.update(seed=m["settings"]["map"]["seed"], targets=m["settings"]["planning"]["targets"])
        yield item


def stage_data(folder, stage, internal=False):
    path = data_path(folder, stage, internal)
    if stage == "synthesis" and not path.exists():
        # Early projects combined mapping with planning. Preserve their exact
        # snapshot and never silently recompute their historical placement.
        if internal:
            return read(data_path(folder, "planning", True))
        return dict(
            legacy=True,
            policy=normalize(None),
            cells=[],
            recipes=[],
            buildings={},
            modules={},
            technologies=[],
        )
    return read(path)


def status(key, active=None, *, results=True):
    folder = directory(key)
    m = read(folder / "meta.json")
    if m["state"] == "running" and active != key:
        m.update(state="paused", message="Worker interrupted. Resume from the last saved stage.")
    if results:
        m["results"] = {k: stage_data(folder, k) for k in completed(m["stage"])}
    m["settings"] = _settings({}, m["settings"])
    return m


def _settings(values, previous=None, first="map"):
    if not isinstance(values, dict):
        raise ValueError("Expected settings by stage")
    config = deepcopy(DEFAULT_SETTINGS)
    if previous:
        for stage in STAGES:
            config[stage].update(previous.get(stage, {}))
    for stage in STAGES[STAGES.index(first) :]:
        edits = values.get(stage, {})
        if not isinstance(edits, dict):
            raise ValueError(f"Expected {stage} settings")
        config[stage].update({k: edits[k] for k in DEFAULT_SETTINGS[stage] if k in edits})
    return config


def create(order, items):
    """Start a new revision at a stage, sharing only completed predecessor files."""
    start = order.get("stage", "map")
    end = order.get("until") or start
    if start not in STAGES or end not in STAGES or STAGES.index(end) < STAGES.index(start):
        raise ValueError("Choose a valid stage range")
    original = None
    parent = order.get("parent")
    previous = STAGES[: STAGES.index(start)]
    if previous:
        original = directory(parent)
        prior = read(original / "meta.json")
        if previous[-1] not in completed(prior["stage"]):
            raise ValueError(f"Complete {previous[-1]} before running {start}")
    options = order.get("settings", {})
    settings = _settings(options, prior["settings"] if previous else None, start)
    uploaded = options.get("map", {}).get("terrain") if start == "map" else None
    if uploaded is not None:
        settings["map"]["seed"] = valid_map(uploaded)["seed"]
    radius = (
        read(data_path(original, "map"))["radius"]
        if previous
        else uploaded["radius"]
        if uploaded is not None
        else 384
    )
    validate(settings, items, end, radius)
    key = uuid.uuid4().hex
    folder = DESIGNS / key
    folder.mkdir(parents=True)
    for stage in previous:
        for private in (False, True):
            src = data_path(original, stage, private)
            if src.is_file():
                os.link(src, folder / src.name)
    if uploaded is not None:
        save(folder / "survey.json.gz", uploaded)
    name = str(order.get("name") or f"Nauvis {settings['map']['seed']}").strip()[:100]
    times = {s: prior["times"].get(s, 0) for s in previous}
    source = (
        prior.get("mapSource", "factorio")
        if previous
        else "survey"
        if uploaded is not None
        else "factorio"
    )
    save(
        folder / "meta.json",
        dict(
            id=key,
            name=name,
            mapSource=source,
            macro=prior.get("macro") if "refinement" in previous else None,
            stage=previous[-1] if previous else None,
            time=time.time(),
            state="running",
            start=start,
            until=end,
            settings=settings,
            times=times,
            parent=parent if previous else None,
            activeStage=start,
        ),
    )
    return key


def download(key, stage, tech):
    folder = directory(key)
    m = read(folder / "meta.json")
    if stage not in completed(m["stage"]):
        raise ValueError("This stage has no completed checkpoint")
    prior = completed(stage)
    doc = dict(
        format=FORMAT,
        mapSource=m.get("mapSource", "factorio"),
        version=tech.version,
        profile=tech.profile,
        name=m["name"],
        stage=stage,
        times={k: m["times"].get(k, 0) for k in prior},
        settings=m["settings"],
        results={k: stage_data(folder, k) for k in prior},
        snapshots={k: stage_data(folder, k, True) for k in prior if k not in ("map", "export")},
    )
    if stage == "export":
        doc["artifacts"] = {
            k: base64.b64encode((folder / k).read_bytes()).decode() for k in ARTIFACTS
        }
    return encode(doc)


def upload(doc, tech, items):
    if doc.get("format") != FORMAT or doc.get("stage") not in STAGES:
        raise ValueError("Select an exported Factorio EDA stage checkpoint")
    if doc.get("profile") != tech.profile or doc.get("version") != tech.version:
        raise ValueError(f"Checkpoint requires {doc.get('profile')} {doc.get('version')}")
    prior = completed(doc["stage"])
    terrain = valid_map(doc["results"]["map"])
    settings = _settings(doc["settings"])
    validate(settings, items, doc["stage"], terrain["radius"])
    if terrain["seed"] != settings["map"]["seed"]:
        raise ValueError("Survey and map settings have different seeds")
    DESIGNS.mkdir(parents=True, exist_ok=True)
    key = uuid.uuid4().hex
    with TemporaryDirectory(dir=DESIGNS) as tmp:
        folder = Path(tmp)
        module = None
        for k in prior:
            if k == "synthesis" and k not in doc["results"] and "synthesis" not in doc["settings"]:
                continue
            result = doc["results"][k]
            if not isinstance(result, dict):
                raise ValueError(f"Missing {k} result")
            save(data_path(folder, k), result)
            if k not in ("map", "export"):
                records = doc["snapshots"][k]
                if not isinstance(records, list) or not 1 <= len(records) <= 4:
                    raise ValueError(f"Invalid {k} candidate set")
                for record in records:
                    if record["targets"] != settings["planning"]["targets"]:
                        raise ValueError("Output requirements differ from the saved design")
                    candidate = restore(record, tech, terrain)
                    if k == "refinement" and record is records[0]:
                        module = macro_spec(candidate)
                save(data_path(folder, k, True), records)
        if doc["stage"] == "export":
            for k in ARTIFACTS:
                # Downloadable artifacts are never extracted or used as game input.
                (folder / k).write_bytes(base64.b64decode(doc["artifacts"][k], validate=True))
        save(
            folder / "meta.json",
            dict(
                id=key,
                name=str(doc["name"])[:100],
                macro=module,
                state="complete",
                mapSource="factorio" if doc.get("mapSource") == "factorio" else "survey",
                settings=settings,
                time=time.time(),
                stage=doc["stage"],
                parent=None,
                activeStage=None,
                times={k: float(doc.get("times", {}).get(k, 0)) for k in prior},
            ),
        )
        folder.rename(DESIGNS / key)
    return key


def _export(folder, tech, terrain, records, send, engine):
    send("stage", "Checking the map against the Factorio world")
    game_map = survey(folder, True, engine, terrain["seed"])
    for k in ("radius", "water", "cliffs", "nests", "resources"):
        if game_map[k] != terrain[k]:
            raise ValueError(
                "The loaded survey differs from the generated world. Export needs its matching terrain.zip and terrain.json in build/map-survey/<seed>."
            )
    f = restore(records[0], tech, terrain)
    send("stage", "Building the refined layout in Factorio")
    game_save = build(folder, engine=engine, factory=f)
    game_save.replace(folder / "factory.zip")
    return dict(blueprint=True, save=True, entities=len(f.entities), seed=f.seed, targets=f.targets)


def run(folder, engine):
    """Persist each pass before publishing its completion or honoring a pause."""
    meta = read(folder / "meta.json")
    meta.pop("message", None)
    meta.pop("failedStage", None)
    with (folder / "events.jsonl").open("w", encoding="utf-8") as stream:

        def send(kind, data):
            stream.write(encode([kind, data]).decode() + "\n")
            stream.flush()

        try:
            tech = Technology.load(LIBRARY)
            begin = STAGES.index(meta["start"])
            terrain = read(data_path(folder, "map")) if begin else None
            for i in range(begin, STAGES.index(meta["until"]) + 1):
                stage = STAGES[i]
                meta.update(activeStage=stage)
                save(folder / "meta.json", meta)
                send("start", dict(stage=stage))
                options = meta["settings"][stage]
                started = time.perf_counter()
                records = None
                if stage == "map":
                    uploaded = folder / "survey.json.gz"
                    send(
                        "stage",
                        "Reading map survey"
                        if uploaded.exists()
                        else "Generating or loading peaceful Nauvis",
                    )
                    terrain = valid_map(
                        read(uploaded)
                        if uploaded.exists()
                        else survey(folder, False, engine, options["seed"])
                    )
                    result = terrain
                elif stage == "planning":
                    if not options.get("inputs") and not options.get("macros"):
                        check_collectors(tech, options["targets"], terrain)
                    result, f = plan(
                        tech,
                        options["targets"],
                        terrain,
                        send,
                        inputs=options.get("inputs"),
                        macros=macros(options.get("macros", [])),
                    )
                    records = [dump(f)]
                else:
                    records = stage_data(folder, STAGES[i - 1], True)
                    if stage == "synthesis":
                        f = restore(records[0], tech, terrain)
                        result = synthesis(f, options, send)
                        records = [dump(f)]
                    elif stage == "floorplan":
                        f = restore(records[0], tech, terrain)
                        result = floorplan(
                            f,
                            dict(options, center=meta["settings"]["planning"].get("center")),
                            send,
                        )
                        records = [dump(f)]
                    elif stage == "export":
                        result = _export(folder, tech, terrain, records, send, engine)
                        records = None
                    else:
                        result, records = physical(stage, options, records, tech, terrain, send)
                if stage == "refinement":
                    meta["macro"] = result.get("macro")
                if records is not None:
                    save(data_path(folder, stage, True), records)
                save(data_path(folder, stage), result)
                meta["times"][stage] = round(time.perf_counter() - started, 3)
                meta.update(stage=stage, activeStage=None)
                save(folder / "meta.json", meta)
                send("result", dict(stage=stage, result=result, seconds=meta["times"][stage]))
                if (folder / "pause").exists() and stage != meta["until"]:
                    meta["state"] = "paused"
                    break
            else:
                meta["state"] = "complete"
        except Exception as exc:
            traceback.print_exc()
            meta.update(
                state="error",
                message=str(exc)[-1100:] or type(exc).__name__,
                failedStage=meta["activeStage"],
                activeStage=None,
            )
        save(folder / "meta.json", meta)


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
