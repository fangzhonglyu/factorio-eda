"""Assemble the local design studio and its standalone stage replays."""

import base64
import json

from .dashboard import ART, HERE, page
from .staged import data_path, directory, read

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


def workspace_page(images):
    html = (HERE / "studio.html").read_text()
    for asset in ("studio.js", "studio.css"):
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
    t["terrain"]["water"] = terrain["water"]
    files = {"index.html": "/#design/" + key}
    if m["stage"] == "export" and stage == "refinement":
        files["blueprint.txt"] = f"/designs/{key}/blueprint.txt"
    targets = m["settings"]["planning"]["targets"]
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
        name=m["name"],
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
