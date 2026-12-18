"""Read local discovery catalogs and preview reusable Nauvis row geometries."""

import json
import logging
import re
from collections import Counter
from urllib.parse import quote

from ..database import Design
from ..nauvis.interfaces import compose
from ..nauvis.stages import synthesis
from ..technology.library import Technology


def templates(tech, items):
    """Group the emitter's single-craft samples by layout, independent of the open order."""
    terrain = dict(radius=384, water=[], cliffs=[], nests=[], resources={})
    shapes = {}

    def preview(targets, supplies):
        f = compose(tech, terrain, targets, dict.fromkeys(supplies), [], None)
        return synthesis(f, {}, lambda *_: None)["cells"][0]

    for key in items:
        recipe = tech.recipes.get(key)
        if not recipe or recipe.get("hidden") or key == "lubricant":
            # Pure fluid processes share the refinery, extraction has no production row.
            continue
        c = preview(
            {key: recipe["results"][0]["amount"]}, (i["name"] for i in recipe["ingredients"])
        )
        # Material labels vary with the recipe. Geometry, facing and tunnel roles define a cell.
        shape = tuple(sorted((*e[:6], e[7]) for e in c["entities"]))
        if shape not in shapes:
            shapes[shape] = dict(c, recipes=[])
        shapes[shape]["recipes"].append(key)

    rows = list(shapes.values())
    # The compiler folds high-volume single-ingredient predecessors into paired rows.
    # Show both forms and the complete oil bank alongside the single-machine samples.
    rows.extend(
        (
            preview({"electronic-circuit": 720}, ["copper-plate", "iron-plate"]),
            preview({"steel-plate": 500}, ["iron-ore"]),
            preview({"petroleum-gas": 60, "lubricant": 60}, []),
        )
    )
    for i, c in enumerate(rows, 1):
        c["id"] = f"{c['kind']}-{i:02}"
    return dict(name="Nauvis", profile=tech.profile, templates=True, cells=rows)


def _discovered(path, tech):
    """Read world poses, including mirrored and nested machines, from the actual checkpoint."""
    a = Design.inspect(path, tech)
    d, space = a.design, a.space
    if not space or not d.problem.targets:
        raise ValueError("Missing cell layout or outputs")
    machines = {m.id: m for m in d.implementation.machines}
    recipes = {p.id: p.recipe for p in d.production.processes}
    entities = []
    for k, placement in space.placements.items():
        p, box = space.world[k], space.boxes[k]
        recipe = recipes.get(machines[k].operation) if k in machines else None
        entities.append(
            [
                space.prototypes[k],
                p.x2 / 2,
                p.y2 / 2,
                box.width,
                box.height,
                p.turns,
                recipe,
                placement.underground,
            ]
        )
    ports = []
    inputs, outputs = Counter(), Counter()
    for side, targets, rates in (
        ("in", d.problem.supplies, inputs),
        ("out", d.problem.targets, outputs),
    ):
        for t in targets:
            key = t.name if t.quality == "normal" else t.name + "#" + t.quality
            rates[key] += float(t.per_minute)
            ports.append([*t.tile, side, key, float(t.per_minute)])
    return dict(
        id=path.stem,
        recipe=d.problem.targets[0].name,
        recipes=sorted(set(recipes.values())),
        kind="discovered",
        width=d.problem.width,
        height=d.problem.height,
        buildings=Counter(m.prototype for m in machines.values()),
        inputs=inputs,
        outputs=outputs,
        ports=ports,
        entities=entities,
    )


def discovered(root):
    """Only inspect project-local cell checkpoints written by the discovery pass."""
    profiles = {}
    for manifest in sorted(root.rglob("catalog.json")):
        if manifest.is_symlink():
            continue
        try:
            data = json.loads(manifest.read_text())
            if "searched_motifs" not in data or data["schema"] != 1:
                continue
            profile = data["technology"]["profile"]
            if profile not in ("base", "space-age"):
                continue
            if profile not in profiles:
                profiles[profile] = Technology.load(root / "technology" / profile / "library.json")
            cells = []
            for entry in data["candidates"]:
                name = entry["checkpoint"]
                if not re.fullmatch(r"cell-\d+\.json", name):
                    continue
                file = manifest.with_name(name)
                if file.is_file() and not file.is_symlink():
                    try:
                        cells.append(_discovered(file, profiles[profile]))
                    except (OSError, ValueError) as exc:
                        logging.warning("Cannot preview %s: %s", file, exc)
            if cells:
                folder = manifest.parent
                label = folder.relative_to(root).as_posix()
                library = dict(name=label.removeprefix("structures/"), profile=profile, cells=cells)
                if (folder / "index.html").is_file():
                    library["viewer"] = "/" + quote(label) + "/index.html"
                yield library
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
            logging.warning("Cannot preview %s: %s", manifest, exc)
