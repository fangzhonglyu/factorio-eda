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
from functools import lru_cache
from math import isfinite
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from ..nauvis.belts.extraction import floorplan_settings
from ..nauvis.blueprint import export_blueprint
from ..nauvis.checkpoint import dump, restore
from ..nauvis.interfaces import INPUT_FLUIDS, macro_spec, make_macro, public_targets
from ..nauvis.plan import FLUID_OUTPUTS, RAW
from ..nauvis.policy import normalize
from ..nauvis.run import build, replay
from ..nauvis.stages import DEFAULT_SETTINGS, STAGES, floorplan, physical, plan, synthesis
from ..nauvis.terrain import generate
from ..nauvis.view import summary
from ..technology.engine import isolated
from ..technology.library import Technology
from ..vulcanus import stages as vulcanus
from ..vulcanus.survey import generate as survey_vulcanus
from . import maps
from .design import LIBRARY, ROOT, check_collectors, survey

DESIGNS = ROOT / "designs"
FORMAT = "factorio-eda/stage-checkpoint"
ARTIFACTS = ("blueprint.txt",)
SIMULATION = "simulation.json"
PREVIEW_STEPS = {
    "floorplan": ("bounds", "discovery"),
    "refinement": ("cleanup", "aesthetic", "downgrade"),
}


class PreviewReady(Exception):
    """Stop a single candidate at a requested boundary before committing a stage."""


def number(value, label, lo, hi, *, whole=True):
    types = (int,) if whole else (float, int)
    if type(value) not in types or not lo <= value <= hi or not isfinite(value):
        raise ValueError(f"{label} must be between {lo} and {hi}")
    return value


def targets(values, items, *, allow_empty=False):
    if not isinstance(values, dict) or (not values and not allow_empty):
        raise ValueError("Select at least one product")
    for k, v in values.items():
        if k not in items:
            raise ValueError(f"Unsupported product {k}")
        number(v, k + " per minute", 1, 72000 if k in FLUID_OUTPUTS else 1500)
    return values


def valid_map(data, surface="nauvis"):
    if not isinstance(data, dict) or data.get("surface", surface) != surface:
        raise ValueError("The map must match the selected planet")
    if surface == "vulcanus":
        data = vulcanus.terrain(data)
    if not isinstance(data, dict) or data.get("peaceful") is not True:
        raise ValueError("Choose a Factorio world or generate a map")
    r = number(data.get("radius"), "Map radius", 16, maps.MAX_RADIUS)
    number(data.get("seed"), "Map seed", 0, 4294967295)
    maps.validate_extent(data)
    if not isinstance(data.get("resources"), dict):
        raise ValueError("Map has no resource data")

    def coordinates(name, points, n):
        if not isinstance(points, list):
            raise ValueError(f"Missing or invalid {name} data")
        for p in points:
            if not isinstance(p, list) or len(p) != n or any(type(v) is not int for v in p):
                raise ValueError(f"Invalid {name} coordinates")
            if any(abs(v) > r + 16 for v in (p if n == 4 else p[:2])):
                raise ValueError(f"{name} is outside the loaded map")
            if n == 3 and not 0 < p[2] <= 4294967295:
                raise ValueError("Invalid ore quantity")
            if n == 4 and (p[2] <= p[0] or p[3] <= p[1]):
                raise ValueError("Invalid cliff bounds")

    for k, pts in data["resources"].items():
        coordinates(k, pts, 3)
    claims = data.get("occupiedResources", {})
    if not isinstance(claims, dict):
        raise ValueError("Invalid occupied resources")
    for key, points in claims.items():
        coordinates(key, points, 2)
        observed = {(x, y) for x, y, _ in data["resources"].get(key, ())}
        if len(points) != len(set(map(tuple, points))) or any(
            tuple(p) not in observed for p in points
        ):
            raise ValueError("Occupied resources must match unique deposit tiles")
    for key, n in (("water", 2), ("cliffs", 4), ("nests", 2)):
        coordinates(key, data.get(key), n)
    if "blank" in data and type(data["blank"]) is not bool:
        raise ValueError("Invalid blank map flag")
    if data.get("blank") and any(data[k] for k in ("resources", "water", "cliffs", "nests")):
        raise ValueError("A blank map must have no resources or obstacles")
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
        if "outputs" in m:
            keys = m["outputs"]
            if (
                not isinstance(keys, list)
                or not keys
                or any(not isinstance(k, str) or k not in items for k in keys)
                or len(set(keys)) != len(keys)
            ):
                raise ValueError("Choose distinct products supplied by this macro")
    return inputs, modules


def macros(placements):
    modules = []
    tech = Technology.load(LIBRARY) if placements else None
    for m in placements:
        folder = directory(m["id"])
        if not data_path(folder, "refinement", True).is_file():
            raise ValueError("Select a refined module with external inputs")
        record = read(data_path(folder, "refinement", True))[0]
        spec = macro_spec(restore(record, tech, stage_data(folder, "map")))
        if not spec:
            raise ValueError("Select a refined module with external inputs and item outputs")
        modules.append(make_macro(record, spec, m))
    return modules


def validate(settings, items, through, radius=384, macro_outputs=None, tech=None):
    number(
        settings["map"].get("seed"),
        "Map seed",
        0 if settings["map"].get("worldName") else 1,
        4294967295,
    )
    planet = settings["map"].get("surface", "nauvis")
    if planet not in ("nauvis", "vulcanus"):
        raise ValueError("Choose Nauvis or Vulcanus")
    if planet == "vulcanus":
        for key in ("cleanup", "aesthetic", "downgrade", "generation"):
            if type(settings["refinement"][key]) is not bool:
                raise ValueError(f"Invalid refinement option {key}")
        if settings["synthesis"].get("transport", "belts") not in ("belts", "robots"):
            raise ValueError("Choose belt or robot transport")
        if type(settings["export"]["verify"]) is not bool:
            raise ValueError("Choose whether to test in Factorio")
    if through == "map":
        return
    center = settings["floorplan"].get("center", settings["planning"].get("center"))
    if center is not None and STAGES.index(through) >= STAGES.index("floorplan"):
        if not isinstance(center, list) or len(center) != 2:
            raise ValueError("Choose both center coordinates or leave both automatic")
        for coord in center:
            number(coord, "Factory center", -radius, radius - 1)
    if planet == "vulcanus":
        vulcanus.order(tech or Technology.load(LIBRARY), settings["planning"])
        return
    _, modules = boundary(settings["planning"], items, radius)
    products = targets(settings["planning"].get("targets"), items, allow_empty=bool(modules))
    if through == "planning":
        return
    normalize(settings["synthesis"])
    if through == "synthesis":
        return
    # A combined Planning → Floorplan run resolves the public ports later.
    # Floorplan checks them again against the actual solved targets.
    if modules and macro_outputs is None and settings["floorplan"].get("pins"):
        macro_outputs = {k: q for m in macros(modules) for k, q in m["outputs"].items()}
    floorplan_settings(settings["floorplan"], {**products, **(macro_outputs or {})}, radius)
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
    if type(settings["placement"].get("reduceCongestion", False)) is not bool:
        raise ValueError("Choose whether to reduce routing congestion")
    if through == "placement":
        return
    number(settings["routing"]["retries"], "Router retries", 0, 150)
    for k in ("routing", "refinement"):
        if type(settings[k]["repair"]) is not bool:
            raise ValueError("Choose whether to repair violations")
    for key in ("cleanup", "aesthetic", "downgrade", "generation"):
        if type(settings["refinement"][key]) is not bool:
            raise ValueError(f"Invalid refinement option {key}")
    if settings["refinement"]["objective"] not in ("materials", "area", "balanced"):
        raise ValueError("Unknown refinement objective")
    if through == "export" and type(settings["export"]["verify"]) is not bool:
        raise ValueError("Choose whether to test in Factorio")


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


def unique_name(requested, names):
    """Assign names at save time as several open tabs can suggest the same default."""
    taken = {name.casefold() for name in names}
    title = str(requested or "").strip()[:100]
    if not title or (title.casefold() in taken and re.fullmatch(r"Factory \d+", title, re.I)):
        last = max((int(k[8:]) for k in taken if re.fullmatch(r"factory \d+", k)), default=0)
        return f"Factory {last + 1}"
    candidate = title
    n = 1
    while candidate.casefold() in taken:
        n += 1
        suffix = f" ({n})"
        candidate = title[: 100 - len(suffix)] + suffix
    return candidate


def stored_macro_outputs(meta):
    # Some revisions copied the planning files without copying the derived
    # rates into revision metadata.
    if "macroOutputs" in meta:
        return meta["macroOutputs"]
    if meta["settings"]["planning"].get("macros") and "planning" in completed(meta["stage"]):
        path = data_path(DESIGNS / meta["id"], "planning")
        if path.is_file():
            return read(path).get("macroOutputs", {})
    return {}


def _projects(active=None):
    """Group all branches by design ID, inferring the root of pre-ID revision chains."""
    groups, roots = {}, {}
    records = (
        read(path)
        for path in DESIGNS.glob("*/meta.json")
        if re.fullmatch("[0-9a-f]{32}", path.parent.name)
    )
    for m in sorted(records, key=lambda m: m["time"]):
        key = m["id"]
        root = m.get("design") or roots.get(m.get("parent"), key)
        roots[key] = root
        if m.get("expand") and m["state"] != "complete":
            # New terrain becomes visible only after a successful, atomic merge.
            continue
        item = {
            k: m.get(k)
            for k in ("id", "time", "stage", "state", "parent", "message", "macro", "mapSource")
        }
        if item["state"] == "running" and active != item["id"]:
            item["state"] = "paused"
        item.update(
            surface=m["settings"]["map"].get("surface", "nauvis"),
            seed=m["settings"]["map"]["seed"],
            targets=public_targets(m["settings"]["planning"]["targets"], stored_macro_outputs(m)),
        )
        rows = groups.setdefault(root, [])
        name = m.get("name")
        if "design" not in m and name in ("Nauvis factory", f"Nauvis {item['seed']}"):
            # Display distinct names for old defaults without changing saved checkpoints.
            name = rows[0]["name"] if rows else f"Factory {len(groups)}"
        rows.append(dict(item, design=root, name=name))
    names = []
    for rows in groups.values():
        rows.reverse()
        rows[0]["name"] = unique_name(rows[0]["name"], names)
        names.append(rows[0]["name"])
    return groups, roots


@lru_cache(maxsize=128)
def _legacy_macro(folder):
    """Recover immutable blank designs saved before multi-output modules."""
    path = data_path(folder, "refinement", True)
    if path.is_file():
        tech = Technology.load(LIBRARY)
        return macro_spec(restore(read(path)[0], tech, stage_data(folder, "map")))


def _heads(rows):
    """Newest checkpoint on each planet in a project, even when another is active."""
    return {r["surface"]: r for r in reversed(rows)}


def history(active=None):
    groups, _ = _projects(active)
    for rows in sorted(groups.values(), key=lambda rows: rows[0]["time"], reverse=True):
        for row in rows:
            if (
                not row["macro"]
                and row["surface"] == "nauvis"
                and row["stage"] in ("refinement", "export")
                and row["mapSource"] == "blank"
            ):
                row["macro"] = _legacy_macro(directory(row["id"]))
        # Offer one reusable instance per design, keeping existing placements
        # bound to the exact completed revision they originally referenced.
        versions = [
            dict(r["macro"], id=r["id"], name=rows[0]["name"])
            for r in rows
            if r["macro"] and r["stage"] in ("refinement", "export")
        ]
        heads = _heads(rows)
        yield dict(
            rows[0],
            revisionCount=len(rows),
            macroVersions=versions,
            planets={p: r["id"] for p, r in heads.items()},
            planetTargets={p: r["targets"] for p, r in heads.items()},
        )


def project_identity(key, requested=None):
    groups, roots = _projects()
    root = roots.get(key)
    others = [rows[0]["name"] for k, rows in groups.items() if k != root]
    if root and not requested:
        requested = groups[root][0]["name"]
    return root, unique_name(requested, others)


def rename(key, requested, active=None):
    """Update the design title on the current head even when viewing an older revision."""
    directory(key)
    groups, roots = _projects(active)
    head = groups[roots[key]][0]
    if head["id"] == active:
        raise ValueError("Finish the active run before renaming this design")
    _, name = project_identity(key, requested)
    path = directory(head["id"]) / "meta.json"
    save(path, dict(read(path), name=name, design=roots[key]))
    return name


@lru_cache(maxsize=1)
def _map_technology(path):
    return Technology.load(path)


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
    data = read(path)
    if stage == "map" and data.get("buildings") and "occupiedResources" not in data:
        # Recover the visible claims on older imported maps without editing
        # their on-disk snapshots or going back to the player's saves.
        from .world import mark_occupied

        mark_occupied(data, _map_technology(LIBRARY))
    return data


def _revision(folder):
    """Keep designs portable if their machine-local save copy is unavailable."""
    meta = read(folder / "meta.json")
    if meta.get("mapSource") == "world" and meta["stage"]:
        options = meta["settings"]["map"]
        if not maps.archive(options["world"], required=False):
            options["world"] = None
            meta["mapSource"] = "snapshot"
    return meta


def status(key, active=None, *, results=True):
    folder = directory(key)
    m = _revision(folder)
    m["surface"] = m["settings"]["map"].get("surface", "nauvis")
    if m["state"] == "running" and active != key:
        m.update(state="paused", message="Worker interrupted. Resume from the last saved stage.")
    if results:
        m["results"] = {k: stage_data(folder, k) for k in completed(m["stage"])}
        if m.get("previewStep") and (folder / "preview.json.gz").exists():
            m["preview"] = read(folder / "preview.json.gz")
        groups, roots = _projects(active)
        versions = groups[roots[key]]
        m.update(
            design=roots[key],
            name=versions[0]["name"],
            planets={p: r["id"] for p, r in _heads(versions).items()},
            revisions=[r for r in versions if r["surface"] == m["surface"]],
        )
    m["settings"] = _settings({}, m["settings"])
    return m


def _settings(values, previous=None, first="map"):
    if not isinstance(values, dict):
        raise ValueError("Expected settings by stage")
    config = deepcopy(DEFAULT_SETTINGS)
    config["map"].update(surface="nauvis", world=None, worldName="")
    config["synthesis"]["transport"] = "belts"
    if previous:
        for stage in STAGES:
            config[stage].update(previous.get(stage, {}))
    for stage in STAGES[STAGES.index(first) :]:
        edits = values.get(stage, {})
        if not isinstance(edits, dict):
            raise ValueError(f"Expected {stage} settings")
        config[stage].update({k: edits[k] for k in config[stage] if k in edits})
    # Move the site pin with the floorplan. Older API clients sent it with planning.
    legacy = config["planning"].pop("center", None)
    if "center" not in values.get("floorplan", {}):
        if first in ("map", "planning") and "center" in values.get("planning", {}):
            config["floorplan"]["center"] = values["planning"]["center"]
        elif "center" not in (previous or {}).get("floorplan", {}):
            config["floorplan"]["center"] = legacy
    if config["map"]["surface"] == "vulcanus" and not previous:
        if "targets" not in values.get("planning", {}):
            config["planning"]["targets"] = {"metallurgic-science-pack": 60}
    name = config["map"]["worldName"]
    if not isinstance(name, str) or len(name) > 255:
        raise ValueError("Use a world name of at most 255 characters")
    if config["map"]["world"] and not name:
        config["map"]["worldName"] = "Factorio world"
    return config


def _copy_simulation(source, folder, previous):
    """Measurements belong to the exact refined layout reused by this revision."""
    if "refinement" not in previous:
        return
    try:
        snapshot = read(source / SIMULATION)
    except (OSError, ValueError):
        # Missing or damaged optional results must never block blueprint export.
        return
    if isinstance(snapshot, dict) and snapshot.get("state") == "complete":
        save(folder / SIMULATION, snapshot)


def create(order, items, *, tech=None):
    """Start a new revision at a stage, sharing only completed predecessor files."""
    start = order.get("stage", "map")
    end = order.get("until") or start
    if start not in STAGES or end not in STAGES or STAGES.index(end) < STAGES.index(start):
        raise ValueError("Choose a valid stage range")
    original = prior = None
    parent = order.get("parent")
    previous = STAGES[: STAGES.index(start)]
    if parent is not None or previous:
        original = directory(parent)
        prior = _revision(original)
        if previous and previous[-1] not in completed(prior["stage"]):
            raise ValueError(f"Complete {previous[-1]} before running {start}")
    options = order.get("settings", {})
    settings = _settings(options, prior["settings"] if prior else None, start)
    planet = settings["map"]["surface"]
    if previous and options.get("map", {}).get("surface", planet) != planet:
        raise ValueError("Open the selected planet's Map before running its stages")
    if prior and planet != prior["settings"]["map"].get("surface", "nauvis"):
        # Sharing the project ID must never copy another planet's settings,
        # cached survey, inputs or staged checkpoints into a new surface.
        prior = None
        settings = _settings(options)
    preview = order.get("previewStep")
    skip = order.get("skipStep", False)
    if type(skip) is not bool or (skip and (start != "refinement" or not preview)):
        raise ValueError("Only optional refinement steps can be skipped")
    if preview is not None:
        if planet == "vulcanus" and start == "refinement":
            raise ValueError("Vulcanus connects power in a single refinement pass")
        if start != end or preview not in PREVIEW_STEPS.get(start, ()):
            raise ValueError("Choose a substage of the current stage")
        if start == "refinement":
            settings[start][preview] = not skip
    uploaded = options.get("map", {}).get("terrain") if start == "map" else None
    expand = None
    if "expand" in order:
        if (
            start != "map"
            or end != "map"
            or not prior
            or not prior["stage"]
            or prior.get("mapSource") not in ("world", "factorio")
        ):
            raise ValueError("Open a generated map or imported world before loading chunks")
        saved = _settings({}, prior["settings"])
        if uploaded is not None or settings["map"] != saved["map"]:
            raise ValueError("Load the changed map before adding chunks")
        expand = maps.expansion(stage_data(original, "map"), order["expand"])
        previous = completed(prior["stage"])
        settings = saved
    if start == "map" and order.get("generate") is True and not expand:
        settings["map"].update(world=None, worldName="")
    world = settings["map"]["world"]
    if start == "map" and world is not None:
        if uploaded is not None:
            raise ValueError("Use one map source at a time")
        maps.archive(world)
        if settings["map"].get("seed") is None:
            settings["map"]["seed"] = 1
    # Retain the exact map, including individually loaded chunks, on a
    # rerun. A different planet, source, or seed starts with a new area.
    reuse = (
        start == "map"
        and not expand
        and prior is not None
        and bool(prior["stage"])
        and uploaded is None
        and not order.get("generate")
        and settings["map"] == _settings({}, prior["settings"])["map"]
    )
    if (
        start == "map"
        and world is None
        and uploaded is None
        and not reuse
        and prior
        and not prior["stage"]
        and prior.get("mapSource") == "blank"
        and not order.get("generate")
    ):
        uploaded = read(original / "survey.json.gz")
    if uploaded is not None:
        uploaded = valid_map(uploaded, planet)
        settings["map"]["seed"] = uploaded["seed"]
        settings["map"].update(world=None, worldName="")
    radius = (
        read(data_path(original, "map"))["radius"]
        if previous or reuse
        else uploaded["radius"]
        if uploaded is not None
        else 224
        if planet == "vulcanus"
        else 384
    )
    extra = stored_macro_outputs(prior) if "planning" in previous else None
    validate(settings, items, end, radius, extra, tech)
    if previous or reuse:
        source = prior.get("mapSource", "factorio")
    elif world is not None:
        source = "world"
    elif uploaded is not None:
        source = "blank" if uploaded.get("blank") else "survey"
    else:
        source = "factorio"
    key = uuid.uuid4().hex
    folder = DESIGNS / key
    folder.mkdir(parents=True)
    for stage in previous:
        for private in (False, True):
            src = data_path(original, stage, private)
            if src.is_file():
                os.link(src, folder / src.name)
    if reuse:
        os.link(data_path(original, "map"), folder / "survey.json.gz")
    if expand and prior.get("previewStep") and (original / "preview.json.gz").is_file():
        os.link(original / "preview.json.gz", folder / "preview.json.gz")
        preview = prior["previewStep"]
    if previous or reuse:
        _copy_simulation(original, folder, previous)
        for name in ("ground.json", maps.GROUND, *ARTIFACTS):
            if name in ARTIFACTS and "export" not in previous:
                continue
            if (original / name).is_file():
                os.link(original / name, folder / name)
    if uploaded is not None:
        save(folder / "survey.json.gz", uploaded)
    design, name = project_identity(parent, order.get("name"))
    times = {s: prior["times"].get(s, 0) for s in previous}
    save(
        folder / "meta.json",
        dict(
            id=key,
            design=design or key,
            name=name,
            surface=planet,
            mapSource=source,
            expand=expand,
            macro=prior.get("macro") if "refinement" in previous else None,
            macroOutputs=extra or {},
            stage=previous[-1] if previous else None,
            time=time.time(),
            state="running",
            start=start,
            until=end,
            settings=settings,
            times=times,
            parent=parent,
            activeStage=start,
            previewStep=preview,
            resnap=start == "floorplan" and order.get("resnap") is True,
        ),
    )
    return key


def save_as(key, requested, active=None):
    """Fork all completed checkpoints and any exported artifacts without recompiling."""
    directory(key)
    groups, roots = _projects(active)
    heads = _heads(groups[roots[key]])
    if any(r["id"] == active for r in heads.values()):
        raise ValueError("Finish the active run before copying this design")
    current = read(directory(key) / "meta.json")
    if not current["stage"]:
        raise ValueError("Complete a stage before saving a separate design")
    new = uuid.uuid4().hex
    _, name = project_identity(None, requested)
    for surface, row in heads.items():
        if surface != current["settings"]["map"].get("surface", "nauvis") and row["stage"]:
            _copy_revision(row["id"], uuid.uuid4().hex, new, name)
    _copy_revision(key, new, new, name)
    return new


def _copy_revision(key, new, design, name):
    source = directory(key)
    m = read(source / "meta.json")
    with TemporaryDirectory(dir=DESIGNS) as tmp:
        folder = Path(tmp)
        files = [
            data_path(source, stage, private)
            for stage in completed(m["stage"])
            for private in (False, True)
        ]
        files.extend([source / "ground.json", source / maps.GROUND])
        _copy_simulation(source, folder, completed(m["stage"]))
        m.pop("expand", None)
        if m.get("previewStep") and (source / "preview.json.gz").is_file():
            files.append(source / "preview.json.gz")
        else:
            m.pop("previewStep", None)
        if m["stage"] == "export":
            files.extend(source / filename for filename in ARTIFACTS)
        for file in files:
            if file.is_file():
                os.link(file, folder / file.name)
        if m["stage"] == "export":
            result = stage_data(source, "export")
            if result.get("save"):
                save(data_path(folder, "export"), dict(result, save=False))
        for field in ("message", "failedStage"):
            m.pop(field, None)
        m.update(
            id=new,
            design=design,
            parent=None,
            name=name,
            time=time.time(),
            state="paused" if m["state"] == "paused" else "complete",
            activeStage=None,
        )
        save(folder / "meta.json", m)
        folder.rename(DESIGNS / new)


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
        name=project_identity(key)[1],
        stage=stage,
        times={k: m["times"].get(k, 0) for k in prior},
        settings=m["settings"],
        results={k: stage_data(folder, k) for k in prior},
        snapshots={k: stage_data(folder, k, True) for k in prior if k not in ("map", "export")},
    )
    if stage == "export":
        doc["results"]["export"]["save"] = False
        doc["artifacts"] = {
            k: base64.b64encode((folder / k).read_bytes()).decode() for k in ARTIFACTS
        }
    return encode(doc)


def upload(doc, tech, items):
    if (
        doc.get("format") not in (FORMAT, "factorio-eda/nauvis-checkpoint-v1")
        or doc.get("stage") not in STAGES
    ):
        raise ValueError("Select an exported Factorio EDA stage checkpoint")
    if doc.get("profile") != tech.profile or doc.get("version") != tech.version:
        raise ValueError(f"Checkpoint requires {doc.get('profile')} {doc.get('version')}")
    prior = completed(doc["stage"])
    settings = _settings(doc["settings"])
    planet = settings["map"]["surface"]
    terrain = valid_map(doc["results"]["map"], planet)
    source = "blank" if terrain.get("blank") else doc.get("mapSource")
    if source in ("world", "snapshot"):
        handle = settings["map"]["world"]
        if handle and maps.archive(handle, required=False):
            source = "world"
        else:
            settings["map"]["world"] = None
            source = "snapshot"
    else:
        settings["map"].update(world=None, worldName="")
        if source not in ("blank", "factorio"):
            source = "survey"
    planned = doc["results"].get("planning", {}) if "planning" in prior else {}
    if not isinstance(planned, dict):
        raise ValueError("Missing planning result")
    extra = planned.get("macroOutputs", {})
    shortfalls = planned.get("macroShortfalls", {})
    for rates in (extra, shortfalls):
        if not isinstance(rates, dict) or rates.keys() - set(items):
            raise ValueError("Invalid macro balances")
        for k, q in rates.items():
            number(q, k + " macro balance", 0, 1000000, whole=False)
            if q == 0:
                raise ValueError("Expected a positive macro balance")
    if extra.keys() & shortfalls.keys():
        raise ValueError("A macro product cannot have both surplus and shortfall")
    validate(settings, items, doc["stage"], terrain["radius"], extra, tech)
    requested = settings["planning"]["targets"]
    effective = public_targets(requested, extra)
    if (extra or shortfalls) and planned.get("targets") != effective:
        raise ValueError("Output requirements differ from the saved design")
    if terrain["seed"] != settings["map"]["seed"]:
        raise ValueError("The selected seed differs from the saved map")
    DESIGNS.mkdir(parents=True, exist_ok=True)
    key = uuid.uuid4().hex
    with TemporaryDirectory(dir=DESIGNS) as tmp:
        folder = Path(tmp)
        module = None
        previous = None
        for k in prior:
            if k == "synthesis" and k not in doc["results"] and "synthesis" not in doc["settings"]:
                continue
            result = doc["results"][k]
            if not isinstance(result, dict):
                raise ValueError(f"Missing {k} result")
            if k == "export":
                # Legacy checkpoints may include a world archive. Only import the blueprint.
                result = dict(result, save=False)
                if planet == "vulcanus":
                    encoded = vulcanus.blueprint(tech, previous)
                    exported = base64.b64decode(doc["artifacts"]["blueprint.txt"], validate=True)
                    if encoded.encode() != exported:
                        result.pop("verification", None)
                        result.pop("verificationError", None)
                    result.update(
                        native=True,
                        blueprint=True,
                        seed=terrain["seed"],
                        entities=len(previous["entities"]),
                        targets=previous["targets"],
                        extraction=previous["floorplan"]["extraction"],
                        transport=previous["transport"],
                    )
            if k == "map":
                result = terrain
            if planet == "vulcanus" and k not in ("map", "export"):
                # Never send a client-supplied blueprint to the game engine.
                result, previous = vulcanus.advance(
                    tech, terrain, settings, k, previous, lambda *_: None
                )
                save(data_path(folder, k, True), [previous])
                save(data_path(folder, k), result)
                continue
            save(data_path(folder, k), result)
            if k not in ("map", "export"):
                records = doc["snapshots"][k]
                if not isinstance(records, list) or not 1 <= len(records) <= 4:
                    raise ValueError(f"Invalid {k} candidate set")
                for record in records:
                    if (
                        record["targets"] != effective
                        or record.get("macro_outputs", {}) != extra
                        or record.get("macro_shortfalls", {}) != shortfalls
                    ):
                        raise ValueError("Output requirements differ from the saved design")
                    if extra or shortfalls:
                        supplied = {p: q for m in record["macros"] for p, q in m["outputs"].items()}
                        if (
                            any(effective[k] > supplied.get(k, 0) for k in extra)
                            or shortfalls.keys() - supplied.keys()
                        ):
                            raise ValueError("Macro outputs differ from saved capacities")
                    candidate = restore(record, tech, terrain)
                    if k == "refinement" and record is records[0]:
                        module = macro_spec(candidate)
                save(data_path(folder, k, True), records)
        if doc["stage"] == "export":
            for k in ARTIFACTS:
                if planet == "vulcanus":
                    (folder / k).write_text(encoded)
                else:
                    (folder / k).write_bytes(base64.b64decode(doc["artifacts"][k], validate=True))
        save(
            folder / "meta.json",
            dict(
                id=key,
                design=key,
                surface=planet,
                name=project_identity(None, doc.get("name"))[1],
                macro=module,
                macroOutputs=extra,
                state="complete",
                mapSource=source,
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


def _test_world(world, terrain, folder, engine):
    """Convert a private world copy into the scenario used by the Nauvis test."""
    with isolated(engine, "space-age") as game:
        saves = game.path / "saves"
        saves.mkdir(exist_ok=True)
        copyfile(world, saves / "world.zip")
        game.run("--map2scenario", "world.zip")
        copyfile(game.path / "scenarios/world.zip/blueprint.zip", folder / "terrain.zip")
    save(folder / "terrain.json", dict(terrain, imported=True))


def _verify(terrain, factory, send, engine, *, world=None, settings=None, on_sample=None):
    """Build and run a disposable test fixture, never a downloadable world."""
    if engine is None:
        raise ValueError("Testing requires a local Factorio installation.")
    warmup, minutes = (settings["warmup"], settings["minutes"]) if settings else (8, 4)
    duration = warmup + minutes
    with TemporaryDirectory() as tmp:
        benchmark = Path(tmp)
        send("stage", "Preparing a private map copy for the Factorio test")
        cache = ROOT / "map-survey" / str(terrain["seed"])
        if terrain.get("blank"):
            save(benchmark / "terrain.json", terrain)
        elif world:
            _test_world(world, terrain, benchmark, engine)
        elif (cache / "terrain.json").is_file() and (cache / "terrain.zip").is_file():
            game_map = read(cache / "terrain.json")
            for name in ("terrain.zip", "terrain.json"):
                copyfile(cache / name, benchmark / name)
        else:
            game_map = generate(terrain["seed"], benchmark, engine, terrain["radius"])
        if not world and not terrain.get("blank"):
            if terrain.get("chunks"):
                # An unbuilt seed cache covers the initial square. The test
                # scenario must generate far enough to include every new site.
                if game_map["seed"] != terrain["seed"]:
                    raise ValueError("The cached world seed differs from the selected map.")
                save(benchmark / "terrain.json", terrain)
            elif any(
                game_map[k] != terrain[k]
                for k in ("radius", "water", "cliffs", "nests", "resources")
            ):
                raise ValueError("The generated Factorio world does not match the selected map.")
        send("stage", "Building a temporary Factorio test layout")
        build(
            benchmark,
            engine=engine,
            factory=factory,
            test_inputs=bool(factory.inlets),
            **({"live": True} if on_sample else {}),
        )
        send("stage", f"Testing in Factorio · {duration} game minutes")
        records = replay(
            benchmark, 3600 * duration, engine, **({"on_sample": on_sample} if on_sample else {})
        )
        if not records or records[-1]["second"] < 60 * duration:
            raise ValueError("Factorio did not return all requested production data")
        report = summary(read(benchmark / "plan.json"), records, **(settings or {}))
    outputs = [o for o in report["outputs"] if o["name"] in factory.targets]
    if {o["name"] for o in outputs} != set(factory.targets):
        raise ValueError("Missing Factorio measurements for a requested output")
    return dict(
        passed=report["passed"],
        minutes=list(range(warmup + 1, duration + 1)),
        outputs=outputs,
        inputs=factory.inputs,
        robots=report.get("robots", 0),
        explanation="Each measured minute must meet the target for every requested output.",
    )


def _export(folder, tech, terrain, records, send, engine, *, label="Factorio EDA", verify=False):
    send("stage", "Encoding the refined layout as a Factorio blueprint")
    result = dict(blueprint=True, native=True, save=False)
    if terrain.get("surface") == "vulcanus":
        record = records[0]
        encoded = vulcanus.blueprint(tech, record)
        result.update(
            entities=len(record["entities"]),
            seed=terrain["seed"],
            targets=record["targets"],
            extraction=record["floorplan"]["extraction"],
            transport=record["transport"],
        )
    else:
        f = restore(records[0], tech, terrain)
        encoded = export_blueprint(f, label)
        result.update(entities=len(f.entities), seed=f.seed, targets=f.targets)
    (folder / "blueprint.txt").write_text(encoded)
    if verify:
        try:
            meta = read(folder / "meta.json")
            if meta.get("mapSource") == "snapshot":
                raise ValueError("Import the original save to test this world in Factorio.")
            world = (
                maps.archive(meta["settings"]["map"]["world"])
                if meta.get("mapSource") == "world"
                else None
            )
            if terrain.get("surface") == "vulcanus":
                from ..vulcanus.verify import verify as test_factory

                send("stage", "Testing on Vulcanus in Factorio · simulating 12 game minutes")
                result["verification"] = test_factory(
                    dict(record, blueprint=encoded), engine, tech=tech, terrain=terrain, world=world
                )
            else:
                result["verification"] = _verify(terrain, f, send, engine, world=world)
        except Exception as exc:
            # The optional simulation is independent of the completed blueprint.
            traceback.print_exc()
            result["verificationError"] = str(exc)[-1100:] or type(exc).__name__
            send("stage", "Blueprint ready. Factorio test failed to run.")
        else:
            send("verification", result["verification"])
    return result


def _fixed_layout(meta, tech, terrain, send):
    """Rebind a pin-only edit without throwing away an already placed layout."""
    if meta["start"] != "floorplan" or meta.get("previewStep"):
        return None
    from ..nauvis.belts.extraction import _validate_pins
    from ..nauvis.belts.ports import fit_edges

    parent = meta.get("parent")
    while parent:
        folder = directory(parent)
        prior = read(folder / "meta.json")
        if not prior.get("previewStep") or prior.get("start") != "floorplan":
            break
        parent = prior.get("parent")
    if not parent or "floorplan" not in completed(prior["stage"]):
        return None
    old = _settings({}, prior["settings"])
    settings = meta["settings"]
    before, after = old["floorplan"], settings["floorplan"]
    if (
        (before == after and not meta.get("resnap"))
        or old["placement"] != settings["placement"]
        or any(before[k] != after[k] for k in before if k not in ("inputPins", "pins", "snap"))
    ):
        return None
    floor = stage_data(folder, "floorplan", True)[0]
    if "placement" in completed(prior["stage"]):
        # Later stages may have selected another candidate. Keep the seed
        # actually visible to the user when the pin edit was made.
        latest = "refinement" if prior["stage"] == "export" else prior["stage"]
        result = stage_data(folder, latest)
        choices = stage_data(folder, "placement", True)
        placed = next((p for p in choices if p["seed"] == result["seed"]), choices[0])
        trace = placed["generation"]
        floor.update(
            sites=placed["sites"],
            outlets=placed["outlets"],
            inlets=placed["inlets"],
            row_lock=dict(
                options=settings["placement"],
                settings=placed["settings"],
                origin=placed["origin"],
                width=placed["window_width"],
                **{k: trace[k] for k in ("keys", "rows", "anchors", "edges")},
            ),
        )
        floor["extraction"]["fixedCore"] = result["regions"]["core"]
    elif not floor.get("row_lock"):
        return None
    f = restore(floor, tech, terrain)
    send("stage", "Keeping production rows and updating interface pins")
    normalized = floorplan_settings(after, f.outlets, terrain["radius"])
    pins, inputs = normalized["pins"], normalized["inputPins"]
    _validate_pins(f, pins, inputs)
    f.outlets.update(pins)
    f.inlets.update(inputs)
    f.extraction.update(fixedInputs=list(inputs), fixedOutputs=list(pins), snap=normalized["snap"])
    fit_edges(f)
    send("extraction", f.extraction)
    return f


def _read_map(folder, meta, tech, engine, send):
    options = meta["settings"]["map"]
    planet = options["surface"]
    uploaded = folder / "survey.json.gz"
    if uploaded.exists():
        send("stage", "Loading map")
        data = read(uploaded)
    elif meta.get("expand") or meta["mapSource"] == "world":
        from .world import generate as read_world

        selected = meta.get("expand") or []
        archive = maps.archive(options["world"]) if meta["mapSource"] == "world" else None
        initial = 224 if planet == "vulcanus" else 384
        if selected:
            send("stage", f"Loading {len(selected)} new chunks on {planet.capitalize()}")
        else:
            send("stage", f"Reading {planet.capitalize()} terrain and buildings from the save")
        data = read_world(
            tech,
            engine,
            surface=planet,
            seed=options["seed"],
            world=archive,
            initial_radius=0 if selected else initial,
            chunks=selected,
        )
        ground = data.pop("groundChunks", [])
        if selected:
            data = maps.merge(stage_data(folder, "map"), data, selected)
        else:
            options["seed"] = data["seed"]
            data.update(initialRadius=initial, chunks=[])
        if ground:
            path = folder / maps.GROUND
            tiles = read(path) if path.exists() else []
            save(path, tiles + ground)
    elif planet == "vulcanus":
        send("stage", "Generating Vulcanus terrain and locating demolisher territory")
        data = survey_vulcanus(tech, engine, options["seed"], ground=folder / "ground.json")
    else:
        send("stage", "Generating or loading peaceful Nauvis")
        data = survey(folder, False, engine, options["seed"])
    if meta["mapSource"] in ("factorio", "world"):
        data.setdefault("initialRadius", data["radius"])
        data.setdefault("chunks", [])
        data.setdefault("buildings", [])
        data.setdefault("surface", planet)
    return valid_map(data, planet)


def run(folder, engine):
    """Persist each pass before publishing its completion or honoring a pause."""
    meta = read(folder / "meta.json")
    meta.pop("message", None)
    meta.pop("failedStage", None)
    with (folder / "events.jsonl").open("w", encoding="utf-8") as stream:

        def send(kind, data):
            stream.write(encode([kind, data]).decode() + "\n")
            stream.flush()
            if (
                kind == "substage"
                and data["state"] == "complete"
                and data["id"] == meta.get("previewStep")
            ):
                raise PreviewReady

        try:
            tech = Technology.load(LIBRARY)
            planet = meta["settings"]["map"].get("surface", "nauvis")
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
                    terrain = _read_map(folder, meta, tech, engine, send)
                    result = terrain
                elif planet == "vulcanus" and stage != "export":
                    prior = (
                        stage_data(folder, STAGES[i - 1], True)[0] if stage != "planning" else None
                    )
                    result, record = vulcanus.advance(
                        tech, terrain, meta["settings"], stage, prior, send
                    )
                    records = [record]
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
                    meta["macroOutputs"] = result["macroOutputs"]
                    # A formerly public macro output may now be used internally.
                    # Only carry manual pin positions for remaining public outputs.
                    pins = meta["settings"]["floorplan"]["pins"]
                    for key in pins.keys() - f.targets.keys():
                        del pins[key]
                    records = [dump(f)]
                else:
                    records = stage_data(folder, STAGES[i - 1], True)
                    if stage == "synthesis":
                        f = restore(records[0], tech, terrain)
                        result = synthesis(f, options, send)
                        records = [dump(f)]
                    elif stage == "floorplan":
                        f = _fixed_layout(meta, tech, terrain, send)
                        if f is None:
                            f = restore(records[0], tech, terrain)
                            result = floorplan(f, options, send)
                        else:
                            result = f.extraction
                        records = [dump(f)]
                    elif stage == "export":
                        result = _export(
                            folder,
                            tech,
                            terrain,
                            records,
                            send,
                            engine,
                            label=meta["name"],
                            verify=options.get("verify", False),
                        )
                        records = None
                    else:
                        if stage == "placement":
                            # Older floorplan checkpoints saved the resolved center
                            # but only the revision settings distinguish a user pin.
                            records[0]["extraction"]["pinnedCenter"] = (
                                meta["settings"]["floorplan"].get("center") is not None
                            )
                        result, records = physical(stage, options, records, tech, terrain, send)
                if stage == "refinement":
                    meta["macro"] = result.get("macro")
                if records is not None:
                    save(data_path(folder, stage, True), records)
                save(data_path(folder, stage), result)
                meta["times"][stage] = round(time.perf_counter() - started, 3)
                if not meta.get("expand"):
                    meta["stage"] = stage
                meta["activeStage"] = None
                save(folder / "meta.json", meta)
                send("result", dict(stage=stage, result=result, seconds=meta["times"][stage]))
                if (folder / "pause").exists() and stage != meta["until"]:
                    meta["state"] = "paused"
                    break
            else:
                meta["state"] = "complete"
        except PreviewReady:
            # Keep a replayable preview, never a partially mutated factory.
            # The next action starts from the same immutable upstream checkpoint.
            events = [json.loads(s) for s in (folder / "events.jsonl").read_text().splitlines()]
            save(folder / "preview.json.gz", events)
            meta.update(state="paused", activeStage=None)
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
