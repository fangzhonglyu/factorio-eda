"""Assemble the local design studio and its standalone stage replays."""

import base64
import json
import re
from hashlib import sha256

from ..nauvis import render
from ..nauvis.interfaces import public_targets
from ..optimization import footprint
from ..technology.engine import PROFILES
from . import maps
from .dashboard import ART, HERE, page
from .game_icons import data_roots
from .staged import data_path, directory, project_identity, read, stored_macro_outputs

# Use the local demo art where installed. Items absent from the demo use
# compact drawn symbols, so the palette remains usable without Space Age art.
SYMBOLS = {
    "asteroid-collector": "M6 12h8v8l12 10 14-10V9h6v14L30 40h-9L6 24z M21 8l8-4 7 8-5 8-11-3z",
    "cargo-bay": "M5 12h38v28H5z M14 13v26m10-26v26m10-26v26M4 20h40",
    "crusher": "M5 8h38L32 24v16H16V24z M8 12l8 8 8-8 8 8 8-8",
    "infinity-pipe": "M17 5h14v38H17z M24 24C0-8 0 54 24 24S48 54 24 24",
    "quality-module": "M7 9h34v30H7z M24 13l3 7 7 1-5 5 1 7-6-4-6 4 1-7-5-5 7-1z",
    "quality-module-2": "M7 9h34v30H7z M12 22l12-8 12 8-12 7z M12 29l12 7 12-7",
    "space-platform-foundation": "M3 16l21-12 21 12-21 12z M3 16v13l21 12 21-12V16M24 28v13M13 10l21 12m-21 0 21-12",
    "space-platform-starter-pack": "M4 14h40v25H4z M21 14v25m7-25v25M13 8h22v6H13z",
    "thruster": "M13 6h22l-4 14 10 10H7l10-10z M15 35l3 8m6-8v10m9-10-3 8",
    "big-mining-drill": "M6 5h36v12H6z M11 17v25m26-25v25M19 17h10v17l-5 8-5-8z M16 22l16 5m-16 2 16 5",
}
ALIASES = {
    "recycling": "signal/signal-recycle",
    "stone-wall": "wall",
    "heat-exchanger": "heat-boiler",
    "barrel": "fluid/barreling/barrel-empty",
    "turbo-transport-belt": "express-transport-belt",
    "turbo-underground-belt": "express-underground-belt",
    "turbo-splitter": "express-splitter",
}


def symbols(tech, items):
    names = set(items) | set(SYMBOLS) | set(ALIASES) | set(tech.fluids) | set(tech.resources)
    names.update(
        (
            "speed-module",
            "speed-module-2",
            "speed-module-3",
            "productivity-module",
            "productivity-module-2",
            "productivity-module-3",
            "assembling-machine-1",
            "assembling-machine-2",
            "beacon",
            "assembling-machine-3",
            "electric-furnace",
            "electric-mining-drill",
            "oil-refinery",
            "chemical-plant",
            "offshore-pump",
            "pumpjack",
            "advanced-oil-processing",
            "light-oil-cracking",
            "heavy-oil-cracking",
        )
    )
    images = {}
    for name in sorted(names):
        file = ALIASES.get(name, name) + ".png"
        src = next((p for p in (ART / file, ART / "fluid" / file) if p.is_file()), None)
        if src:
            images[name] = "data:image/png;base64," + base64.b64encode(src.read_bytes()).decode()
        elif name in SYMBOLS:
            svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 48 48"><path d="{SYMBOLS[name]}" fill="#4c7288" stroke="#fed08d" stroke-linejoin="round" stroke-width="2.5"/></svg>'
            images[name] = "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()
    return images


def research_icons(tech, engine):
    """Resolve installed technology art by name, including shared and numbered icons."""
    paths = {}
    for data in data_roots(engine):
        for mod in PROFILES[tech.profile]:
            for file in (data / mod / "graphics" / "technology").glob("*.png"):
                if file.resolve() == file:
                    paths.setdefault(file.stem, file)
    aliases = {
        "electric-energy-accumulators": "electric-energy-acumulators",
        "modular-armor": "armor-making",
        "modules": "module",
    }
    icons = {}
    for key in tech.research:
        name = aliases.get(key, key.removeprefix("planet-discovery-"))
        for variant in (name, name + "-1", name.rsplit("-", 1)[0]):
            if variant in paths:
                icons[key] = paths[variant]
                break
    return icons


def split_artwork(name, entities, resolve):
    """Newer installations split some machine sprites into separately positioned layers."""
    if name not in {"assembling-machine-3", "oil-refinery", "chemical-plant"}:
        return None

    def layers(*stems):
        pictures = []
        for stem in stems:
            source = f"__base__/graphics/entity/{name}/{stem}.png"
            path = resolve(source)
            if not path or not path.with_suffix(".lua").is_file():
                return None
            # Read numeric sprite metadata only. Never evaluate game scripts.
            text = path.with_suffix(".lua").read_text()
            width = re.search(r"width\s*=\s*(\d+)", text)
            height = re.search(r"height\s*=\s*(\d+)", text)
            shift = re.search(r"by_pixel\(\s*(-?[\d.]+),\s*(-?[\d.]+)\s*\)", text)
            if not (width and height and shift):
                return None
            pictures.append(
                dict(
                    filename=source,
                    width=int(width[1]),
                    height=int(height[1]),
                    shift=[float(v) / 32 for v in shift.groups()],
                    scale=0.5,
                    draw_as_shadow="shadow" in stem,
                )
            )
        return dict(layers=pictures)

    if name.startswith("assembling-machine"):
        return dict(animation=layers(name + "-shadow", name + "-base", name + "-anim"))
    animation = {}
    directions = ("north", "east", "south", "west")
    for index in {e["direction"] // 4 for e in entities if e["name"] == name}:
        side = directions[index]
        if name == "chemical-plant":
            view = layers(*(f"{name}-{side}-{p}" for p in ("base", "anim-1", "anim-2")))
        else:
            count = (6, 6, 5, 7)[index]
            view = layers(
                f"{side}/{name}-shadow-{side}",
                f"{side}/{name}-{side}",
                *(f"{side}/{name}-anim-{side}-{i + 1}" for i in range(count)),
            )
        if not view:
            return None
        animation[side] = view
    return dict(animation=animation)


def production_art(raw, entities, layers):
    """Resolve the first animation frame and optional Space Age components."""
    names = {e["name"] for e in entities}
    if "foundry" in layers:
        graphics = raw["assembling-machine"]["foundry"]["graphics_set"]
        foundry = layers["foundry"]
        foundry["working"] = []
        for visual in graphics.get("working_visualisations", ()):
            if visual.get("name") in ("input-pipe", "output-pipe"):
                foundry[visual["name"]] = {
                    direction: visual[direction + "_animation"]
                    for direction in ("north", "south", "east", "west")
                    if direction + "_animation" in visual
                }
            elif visual.get("animation", {}).get("draw_as_glow"):
                foundry["working"].append(visual["animation"])
        foundry["connections"] = {}
        for entity in entities:
            if entity["name"] != "foundry" or "recipe" not in entity:
                continue
            name = entity["recipe"]
            recipe = raw["recipe"].get(name, {})
            foundry["connections"][name] = [
                any(p["type"] == "fluid" for p in recipe.get(field, ()))
                for field in ("ingredients", "results")
            ]
    if "cargo-landing-pad" in names and "cargo-landing-pad" in raw:
        pad = raw["cargo-landing-pad"]["cargo-landing-pad"]["graphics_set"]
        layers["cargo-landing-pad"] = dict(
            picture=dict(layers=pad["picture"]), animation=pad["animation"]
        )
    for name in names:
        if name in raw["logistic-container"] and not layers[name]:
            door = raw["logistic-container"][name].get("robot_door", {})
            if "animation" in door:
                layers[name]["animation"] = door["animation"]

    # Directional atlases (especially refineries) are large. Request only
    # the orientations used by the factory being viewed.
    directions = ("north", "east", "south", "west")
    for name in ("chemical-plant", "oil-refinery", "assembling-machine-3"):
        animation = layers.get(name, {}).get("animation", {})
        if "north" in animation:
            used = {directions[e["direction"] // 4] for e in entities if e["name"] == name}
            layers[name]["animation"] = {k: animation.get(k, animation["north"]) for k in used}

    def first_frame(value):
        if isinstance(value, dict):
            if value.get("filenames"):
                value["filename"] = value.pop("filenames")[0]
            for child in value.values():
                first_frame(child)
        elif isinstance(value, list):
            for child in value:
                first_frame(child)

    first_frame(layers)


def render_data(key, tech, engine, sheets):
    """Render the actual refined entities, even before Factorio export."""
    folder = directory(key)
    record = read(data_path(folder, "refinement", True))[0]
    entities = record["entities"]
    names = {p["name"] for p in entities}
    data = dict(
        entities=entities,
        sizes={name: footprint(tech, name, 0) for name in names},
        wires=[
            (wire[0], wire[2]) if len(wire) == 4 else wire
            for wire in record["wires"]
            if len(wire) == 2 or wire[1] == 5
        ],
        belts=render.belt_manifest(entities),
        art={},
        files={},
        tiles={},
        sheets={},
    )
    prototypes = render.DATA / "prototypes.json"
    if not prototypes.is_file():
        return data
    roots = list(data_roots(engine))
    space_age = any((root / "space-age/graphics/entity").is_dir() for root in roots)
    raw = read(prototypes)
    layers = render.artwork(raw, names, belt_only=True, space_age=space_age)
    production_art(raw, entities, layers)

    # The browser receives only opaque handles to known local prototype images.
    def resolve(source):
        mod, _, relative = source.partition("/graphics/")
        if mod not in ("__base__", "__space-age__") or not relative.endswith(".png"):
            return None
        for root in roots:
            graphics = (root / mod.strip("_") / "graphics").resolve()
            path = (graphics / relative).resolve()
            if path.is_relative_to(graphics) and path.is_file():
                return path

    def register(spec):
        files = {
            s: resolve(s) for s in set(render.sheet_names(spec)) - {"__core__/graphics/empty.png"}
        }
        if not files or not all(files.values()):
            return False
        for source, path in files.items():
            handle = sha256(str(path).encode()).hexdigest()
            sheets[handle] = path
            data["files"][source] = "/api/sprites/" + handle + ".png"
        return True

    for name, spec in layers.items():
        if not register(spec):
            spec = split_artwork(name, entities, resolve)
            if not spec or not register(spec):
                continue
        data["art"][name] = spec
    ground = folder / "ground.json"
    data["ground"] = read(ground) if ground.is_file() else []
    terrain = read(data_path(folder, "map"))
    # World imports and newly loaded chunks carry full-resolution ground.
    # Send only the region around this factory to the sprite renderer.
    chunk_file = folder / maps.GROUND
    if chunk_file.is_file() and entities:

        def span(axis):
            positions = [e[axis] for e in entities]
            return (min(positions) - 48) // maps.CHUNK, (max(positions) + 48) // maps.CHUNK

        west, east = span("x")
        north, south = span("y")
        data["groundChunks"] = [
            (x, y, rows)
            for x, y, rows in read(chunk_file)
            if west <= x <= east and north <= y <= south
        ]
    if terrain.get("surface") == "vulcanus":
        texture = "__space-age__/graphics/terrain/vulcanus/lava-textures/lava.png"
        if register(dict(filename=texture)):
            data["liquidTexture"] = texture
        data.update(
            west=-terrain.get("initialRadius", terrain["radius"]),
            north=-terrain.get("initialRadius", terrain["radius"]),
            tileStep=1,
            land="volcanic-ash-light",
            liquid="#f06723",
        )
    else:
        data["north"] = 174 - 2 * len(data["ground"])
    names = {data.get("land", "grass-1"), *(tile for row in data["ground"] for tile in row)}
    for _, _, rows in data.get("groundChunks", []):
        names.update(tile for row in rows for tile in row)
    for name in names:
        variants = raw["tile"].get(name, {}).get("variants", {}).get("main", [])
        if variants and (tile := variants[0]).get("picture") and register(tile):
            data["tiles"][name] = tile
    for name in terrain["resources"]:
        spec = raw["resource"].get(name, {}).get("stages", {}).get("sheet")
        if spec and register(spec):
            data["sheets"][name] = spec
    data["spaceAge"] = space_age
    return data


def workspace_page(images):
    html = (HERE / "studio.html").read_text()
    html = html.replace("/*raster.js*/", (HERE.parent / "nauvis/raster.js").read_text())
    for asset in (
        "studio.js",
        "studio.css",
        "installation.js",
        "simulation.js",
        "workspace.css",
        "synthesis.css",
        "synthesis.js",
        "gestures.js",
        "space_age.js",
        "space_age.css",
    ):
        html = html.replace(f"/*{asset}*/", (HERE / asset).read_text())
    return html.replace(
        "/*ICONS*/", json.dumps(images, separators=(",", ":")).replace("<", "\\u003c")
    ).encode()


def replay_page(key, images, stage=None):
    folder = directory(key)
    m = read(folder / "meta.json")
    stages = ("refinement", "routing", "placement")
    if not stage:
        stage = next((k for k in stages if data_path(folder, k).is_file()), None)
    if stage not in stages or not data_path(folder, stage).is_file():
        raise ValueError("Complete placement first to open the replay")
    r = read(data_path(folder, stage))
    terrain = read(data_path(folder, "map"))
    t = r["trace"]
    t["radius"] = terrain["radius"]
    t["terrain"] = {k: [[x, y] for x, y, *_ in v] for k, v in terrain["resources"].items()}
    liquid = "lava" if terrain.get("surface") == "vulcanus" else "water"
    t["terrain"][liquid] = terrain["water"]
    files = {"index.html": "/#design/" + key}
    if m["stage"] == "export" and stage == "refinement":
        files["blueprint.txt"] = f"/designs/{key}/blueprint.txt"
    targets = public_targets(m["settings"]["planning"]["targets"], stored_macro_outputs(m))
    stats = r["stats"]
    report = dict(
        seed=terrain["seed"],
        peaceful=True,
        regions=r["regions"],
        entities=stats["entities"],
        bill=r.get("bill", {}),
        minutes=[],
        outputs=[dict(name=k) for k in targets],
    )
    run = dict(
        name=project_identity(key)[1],
        files=files,
        seed=r["seed"],
        report=report,
        belts=stats["belts"],
        pairs=stats["tunnels"],
        trials=[],
        measurements=[],
        cost=stats["cost"],
        stage=stage,
    )
    return page(dict(runs=[run], studies=[], trace=t, icons=images)).encode()
