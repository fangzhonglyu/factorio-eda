"""Compile a dashboard order in its own process, recording each candidate as it runs."""

import json
import sys
import traceback
from collections import Counter
from dataclasses import replace
from fractions import Fraction
from functools import cache
from pathlib import Path
from shutil import copyfile

from ..coverage import existing_claims
from ..nauvis.belts.compact import DEFAULTS, ranked
from ..nauvis.belts.sites import drill_rate
from ..nauvis.blueprint import export_blueprint
from ..nauvis.plan import FLUID_OUTPUTS, RAW
from ..nauvis.terrain import generate
from ..technology.engine import DEFAULT_ENGINE
from ..technology.library import Technology

ROOT = Path("build")
LIBRARY = ROOT / "technology/space-age/library.json"
JOBS = ROOT / "runs"


def catalog(tech):
    """Close over recipes the surveyed map's item banks and shared fluid headers support."""
    categories = set().union(
        *(
            tech.entities[p]["crafting_categories"]
            for p in ("electric-furnace", "assembling-machine-3", "chemical-plant")
        )
    )
    available = {*RAW, "water", "petroleum-gas", "lubricant"}
    outputs = set()
    while True:
        before = len(available)
        for key, recipe in tech.recipes.items():
            if (
                key in available
                or categories.isdisjoint(recipe.get("categories", [recipe["category"]]))
                or recipe.get("surface_conditions")
            ):
                continue
            results = recipe["results"]
            ingredients = recipe["ingredients"]
            if (
                len(results) != 1
                or results[0]["name"] != key
                or not ingredients
                or results[0].get("probability", 1) != 1
                or not all(part["name"] in available for part in ingredients)
            ):
                continue
            solid = sum(i["type"] == "item" for i in ingredients)
            if results[0]["type"] == "fluid":
                if key == "sulfuric-acid":
                    available.add(key)
                continue
            if solid != len(ingredients) and key not in {
                "plastic-bar",
                "sulfur",
                "battery",
                "processing-unit",
                "electric-engine-unit",
            }:
                continue
            if solid <= 4:
                available.add(key)
                outputs.add(key)
        if len(available) == before:
            return sorted(outputs | (set(FLUID_OUTPUTS) & tech.fluids.keys()))


def validate(order, items):
    if not isinstance(order, dict) or set(order) - {"mapSeed"} != {
        "targets",
        "objective",
        "trials",
        "seed",
        "width",
        "export",
    }:
        raise ValueError("Supply targets, objective, trials, seed, width and export")
    map_seed = order.get("mapSeed", 77)
    if type(map_seed) is not int or not 1 <= map_seed <= 4294967295:
        raise ValueError("Use a map seed from 1 to 4,294,967,295")
    targets = order["targets"]
    if not isinstance(targets, dict) or not targets:
        raise ValueError("Select at least one product")
    for key, rate in targets.items():
        if key not in items:
            raise ValueError(f"Unsupported output {key}")
        limit = 72000 if key in FLUID_OUTPUTS else 1500
        if type(rate) is not int or not 1 <= rate <= limit:
            raise ValueError(f"Enter a whole rate from 1 to {limit:,} per minute for {key}")
    if order["objective"] not in ("balanced", "materials", "area"):
        raise ValueError("Choose a supported optimization objective")
    for key, low, high in (("trials", 1, len(DEFAULTS)), ("seed", 1, 999999), ("width", 80, 300)):
        value = order[key]
        if key == "width" and value is None:
            continue
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{key.capitalize()} must be between {low} and {high}")
    if type(order["export"]) is not bool:
        raise ValueError("Choose whether to export a blueprint")
    return order


def check_collectors(tech, targets, terrain):
    """Reject impossible ore loads before expanding a large machine graph."""

    @cache
    def cost(key):
        if key in FLUID_OUTPUTS and key not in tech.recipes:
            return Counter()
        if key in RAW:
            return Counter({key: Fraction(1)})
        # The fluid network has its own constraints. Count just the solid
        # recipe tree here, as in initial bank sizing before beacon credits.
        total = Counter()
        recipe = tech.recipes[key]
        for ingredient in recipe["ingredients"]:
            if ingredient["type"] == "item":
                amount = Fraction(ingredient["amount"]) / recipe["results"][0]["amount"]
                for resource, rate in cost(ingredient["name"]).items():
                    total[resource] += amount * rate
        return total

    claims = existing_claims(tech, terrain)
    for key in RAW:
        needed = sum(rate * cost(name)[key] for name, rate in targets.items())
        if not needed:
            continue
        # Even with perfect packing, a drill has to cover at least one ore
        # tile in its footprint. Bound the footprint union before synthesis.
        taken = claims.get(key, ())
        patches = {
            (x // 5, y // 5)
            for x, y, _ in terrain["resources"].get(key, ())
            if (x, y) not in taken
        }
        limit = 4 * len(patches) * drill_rate(tech, key)
        if needed > limit:
            note = f" Existing miners already use {len(taken):,} tiles." if taken else ""
            raise ValueError(
                f"The loaded {key} patches cannot fit enough drills for {float(needed):,.0f}/min."
                f"{note} Load more chunks in Map or add {key} as an input in Planning."
            )


def survey(folder, export, engine, seed=77):
    cache = ROOT / "map-survey" / str(seed)
    sources = [cache]
    if seed == 77:
        sources.extend(
            ROOT / name
            for name in (
                "nauvis-resource",
                "nauvis-materials",
                "nauvis-startup",
                "nauvis-dense",
                "nauvis-belts",
            )
        )
    for source in sources:
        if not (source / "terrain.json").is_file() or (
            export and not (source / "terrain.zip").is_file()
        ):
            continue
        data = json.loads((source / "terrain.json").read_text())
        if data["seed"] == seed and data.get("peaceful"):
            break
    else:
        # A survey can be reused for different output orders and placement seeds.
        data = generate(seed, cache, engine)
        source = cache
    if export:
        for name in ("terrain.zip", "terrain.json"):
            copyfile(source / name, folder / name)
    return data


def compile_order(folder, order, send, engine=DEFAULT_ENGINE):
    seed = order.get("mapSeed", 77)
    send("stage", f"Loading peaceful Nauvis · map {seed}")
    tech = Technology.load(LIBRARY)
    validate(order, catalog(tech))
    terrain = survey(folder, False, engine, seed)
    check_collectors(tech, order["targets"], terrain)
    send(
        "terrain",
        {
            k: [[x, y] for x, y, *_ in points]
            for k, points in {**terrain["resources"], "water": terrain["water"]}.items()
        },
    )
    searches = [
        replace(
            cfg,
            seed=(cfg.seed - DEFAULTS[0].seed + order["seed"] - 1) % 999999 + 1,
            width=order["width"] or cfg.width,
        )
        for cfg in DEFAULTS[: order["trials"]]
    ]
    failures = []

    def progress(kind, value):
        send(kind, value)
        if kind == "trial" and "rejected" in value:
            failures.append(value["rejected"])

    try:
        f = next(
            ranked(
                tech,
                terrain,
                targets=order["targets"],
                searches=searches,
                auto_width=order["width"] is None,
                objective=order["objective"],
                progress=progress,
            )
        )
    except ValueError as err:
        if failures:
            raise ValueError(
                f"No complete layout in {len(failures)} attempts. {failures[-1]}"
            ) from err
        raise
    result = dict(
        seed=f.seed,
        mapSeed=seed,
        entities=len(f.entities),
        placement=f.placement,
        targets=f.targets,
        resources=f.discovery,
    )
    (folder / "layout.json").write_text(
        json.dumps(dict(result, entities=f.entities, sinks=f.sinks, wires=f.wires))
    )
    send("selected", result)
    if order["export"]:
        send("stage", "Encoding the selected layout as a Factorio blueprint")
        (folder / "blueprint.txt").write_text(export_blueprint(f, "Factorio EDA"))
        result["blueprint"] = True
    result["state"] = "complete"
    return result


def run(folder, engine):
    with (folder / "events.jsonl").open("w", encoding="utf-8") as stream:

        def send(kind, data):
            stream.write(json.dumps([kind, data], separators=(",", ":")) + "\n")
            stream.flush()

        try:
            order = json.loads((folder / "request.json").read_text())
            result = compile_order(folder, order, send, engine)
        except Exception as exc:
            traceback.print_exc()
            result = dict(state="error", message=str(exc)[-1200:] or type(exc).__name__)
        (folder / "result.json").write_text(json.dumps(result))
        send("done", result)


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
