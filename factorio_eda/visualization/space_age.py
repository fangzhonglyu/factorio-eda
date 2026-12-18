"""Studio's surface-specific recipe index and expected production ledger."""

import json
from collections import defaultdict
from math import fsum

from . import expansion


def catalog(tech, dump):
    """Join normalized recipes to the travel and resource data in the same stock dump."""
    data = expansion.catalog(tech)
    data["locations"] = {name: dict(record, resources=[]) for name, record in tech.surfaces.items()}
    data["routes"] = []
    data["exclusions"] = tech.excluded
    if dump.is_file():
        raw = json.loads(dump.read_bytes())
        for name, planet in raw.get("planet", {}).items():
            if name in data["locations"]:
                automatic = planet.get("map_gen_settings", {}).get("autoplace_settings", {})
                entities = automatic.get("entity", {}).get("settings", {})
                data["locations"][name]["resources"] = sorted(set(entities) & tech.resources.keys())
        data["routes"] = [
            {key: route[key] for key in ("from", "to", "length")}
            for route in raw.get("space-connection", {}).values()
        ]
    unlocks = defaultdict(list)
    for name, research in tech.research.items():
        for effect in research.get("effects", []):
            if effect["type"] == "unlock-recipe":
                unlocks[effect["recipe"]].append(name)
    data["unlocks"] = dict(unlocks)
    return data


def plan(tech, steps):
    """Cancel intermediate products locally. An interplanetary shipment is never implicit."""
    if not isinstance(steps, list) or len(steps) > 256:
        raise ValueError("Provide up to 256 production steps")
    rows = []
    flows = defaultdict(list)
    for step in steps:
        if not isinstance(step, dict):
            raise ValueError("Choose a recipe for each production step")
        result = expansion.calculate(tech, step)
        surface = step.get("surface", "nauvis")
        rows.append(dict(settings=step, result=result))
        for side, sign in (("inputs", -1), ("outputs", 1)):
            for material in result[side]:
                key = surface, material["name"], material["type"], material["quality"]
                flows[key].append(sign * material["rate"])
    balance = {}
    for (surface, name, kind, grade), amounts in sorted(flows.items()):
        rate = fsum(amounts)
        if abs(rate) < 1e-9:
            continue
        ledger = balance.setdefault(surface, dict(inputs=[], outputs=[]))
        ledger["outputs" if rate > 0 else "inputs"].append(
            dict(name=name, type=kind, quality=grade, rate=abs(rate))
        )
    return dict(
        version=tech.version,
        profile=tech.profile,
        steps=rows,
        balance=balance,
        machines=sum(row["result"]["count"] for row in rows),
    )
