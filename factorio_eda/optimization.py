"""Construction bill and site utilization, independent of the search policy."""

from collections import Counter
from fractions import Fraction
from functools import cache
from math import ceil


def ingredients(tech, bill):
    """Expand conventional recipes at nominal yields, using ore for molten metals."""

    @cache
    def unit(name):
        recipe = tech.recipes.get(name)
        if name in ("molten-iron", "molten-copper"):
            recipe = tech.recipes.get(name.removeprefix("molten-") + "-ore-melting", recipe)
        if not recipe or len(recipe["results"]) != 1 or recipe["results"][0]["name"] != name:
            return {name: Fraction(1)}
        result = Counter()
        for item in recipe["ingredients"]:
            conversion = Fraction(item["amount"], recipe["results"][0]["amount"])
            for ingredient, qty in unit(item["name"]).items():
                result[ingredient] += qty * conversion
        return result

    total = Counter()
    for name, count in bill.items():
        for ingredient, qty in unit(name).items():
            total[ingredient] += qty * count
    return total


def footprint(tech, name, direction):
    """Return the integer tile dimensions for a Factorio direction (0, 4, 8, 12)."""
    a, b = tech.entities[name]["collision_box"]
    w, h = ceil(b[0] - a[0]), ceil(b[1] - a[1])
    if name == "offshore-pump":
        w = h = 1
    if direction % 8:
        w, h = h, w
    return w, h


def module_bill(entities):
    """Count actual installed modules, including mixed speed tiers in a machine."""
    result = Counter()
    for e in entities:
        if "loadout" in e:
            result.update(e["loadout"])
            continue
        if e.get("speeds"):
            result.update(e["speeds"])
        elif e.get("modules"):
            result[e.get("module", "speed-module-3")] += e["modules"]
        if e.get("productivity"):
            result[e.get("productivity_module", "productivity-module-3")] += e["productivity"]
    return result


def measure(tech, entities, robots):
    """Use the same conservative integer footprints as the placement pass."""
    placed = Counter()
    modules = module_bill(entities)
    area = 0
    x0 = y0 = float("inf")
    x1 = y1 = float("-inf")
    for e in entities:
        name = e["name"]
        placed[name] += 1
        w, h = footprint(tech, name, e["direction"])
        x, y = e["x"], e["y"]
        area += w * h
        x0 = min(x0, x - w / 2)
        x1 = max(x1, x + w / 2)
        y0 = min(y0, y - h / 2)
        y1 = max(y1, y + h / 2)
    width, height = int(x1 - x0), int(y1 - y0)
    return _bill(tech, placed, modules, robots, area, width, height)


def design_cost(tech, design):
    """Measure the final routed checkpoint including boundary infrastructure."""
    a = design.validate(tech)
    box = a.space.bounds()
    modules = Counter()
    for m in (*design.production.processes, *design.production.mining):
        if m.modules:
            modules[m.modules.name] += m.modules.count * sum(
                x.operation == m.id for x in design.implementation.machines
            )
    return _bill(
        tech,
        Counter(a.space.prototypes.values()),
        modules,
        0,
        len(a.space.occupancy),
        box.width,
        box.height,
    )


def _bill(tech, placed, modules, robots, area, width, height):
    items = placed + modules
    if robots:
        items["logistic-robot"] += robots
    raw = ingredients(tech, items)
    return {
        "entities": sum(placed.values()),
        "robots": robots,
        "modules": dict(modules),
        "build_items": sum(items.values()),
        "bill": dict(items),
        "occupied": area,
        "bounds": [width, height],
        "envelope": width * height,
        "solids": float(sum(v for k, v in raw.items() if k not in tech.fluids)),
        "inputs": {k: float(v) for k, v in sorted(raw.items())},
    }


OBJECTIVES = ("solids", "build_items", "entities", "occupied", "envelope")


def frontier(rows, objectives=OBJECTIVES):
    """Non-dominated alternatives. All objectives are minimized."""

    def dominates(a, b):
        return all(a[k] <= b[k] for k in objectives) and any(a[k] < b[k] for k in objectives)

    return [b for b in rows if not any(dominates(a, b) for a in rows)]
