"""Deterministic Factorio 2.x blueprint export from validated physical snapshots."""

import base64
import json
import zlib
from collections import defaultdict

from .database import Analysis
from .technology.library import Technology


def output_filters(analysis: Analysis):
    """Whitelist multi-product exports and pickups along shared belt runs."""
    design = analysis.design
    filters = defaultdict(set)
    if not design.routing:
        return filters
    channels = {c.id: c for c in design.routing.channels}
    edges = {t.id: t for t in design.implementation.transfers}
    mixed = {
        mid
        for mid, transfers in analysis.connectivity.outgoing.items()
        if len({t.material for t in transfers}) > 1
    }
    by_belt = defaultdict(set)
    lane_inputs = {p.id for p in design.problem.supplies if p.lane}
    for route in design.routing.paths:
        for cid in route.channels:
            ch = channels[cid]
            if ch.kind in ("left", "right"):
                by_belt[ch.entity].add(edges[route.transfer].material)
    for route in design.routing.paths:
        edge = edges[route.transfer]
        if len(route.channels) >= 2:
            feed, hand = (channels[cid] for cid in route.channels[-2:])
            if hand.kind == "inserter" and (
                len(by_belt.get(feed.entity, ())) > 1 or edge.source in lane_inputs
            ):
                filters[hand.entity].add((edge.material.name, edge.material.quality))
        if edge.source in mixed and route.channels and edge.material.kind == "item":
            first = channels[route.channels[0]]
            if first.kind == "inserter":
                filters[first.entity].add((edge.material.name, edge.material.quality))
    return filters


def version_number(version: str) -> int:
    fields = [int(v) for v in version.split(".")]
    if len(fields) != 3 or fields[0] != 2 or any(not 0 <= v < 65536 for v in fields):
        raise ValueError(f"Expected a Factorio 2.x version, got {version!r}.")
    major, minor, patch = fields
    return major << 48 | minor << 32 | patch << 16


def blueprint(analysis: Analysis, tech: Technology, *, layout_only: bool = False) -> dict:
    d, space = analysis.design, analysis.space
    if not space:
        raise ValueError("Blueprint export requires a placed layout.")
    if not d.routing and not layout_only:
        raise ValueError("This layout is unrouted. Use --layout-only to export a placement study.")
    numbers = {name: i for i, name in enumerate(sorted(space.placements), 1)}
    operations = {p.id: p for p in (*d.production.processes, *d.production.mining)}
    machines = {m.id: m for m in d.implementation.machines}
    filters = output_filters(analysis)
    entities = []
    for name, number in numbers.items():
        pose, prototype = space.world[name], space.prototypes[name]
        entity = {
            "entity_number": number,
            "name": prototype,
            "position": {"x": pose.x2 / 2, "y": pose.y2 / 2},
            "direction": pose.turns * 4,
        }
        if space.placements[name].underground:
            entity["type"] = space.placements[name].underground
        if name in filters:
            if len(filters[name]) > tech.entities[prototype].get("filter_count", 0):
                raise ValueError(
                    f"Insufficient filter slots on {name}. Regenerate the technology library."
                )
            entity["use_filters"] = True
            entity["filters"] = [
                {"index": i, "name": item, "quality": grade, "comparator": "="}
                for i, (item, grade) in enumerate(sorted(filters[name]), 1)
            ]
        if machine := machines.get(name):
            op = operations[machine.operation]
            kind = tech.entities[prototype]["type"]
            if machine.quality != "normal":
                entity["quality"] = machine.quality
            if kind == "assembling-machine":
                entity["recipe"] = op.recipe
                if op.quality != "normal":
                    entity["recipe_quality"] = op.quality
            if modules := op.modules:
                # Factorio 2.x uses inventory 4 for crafter modules and 2 for drill modules.
                inventory = 2 if kind == "mining-drill" else 4
                entity["items"] = [
                    {
                        "id": {"name": modules.name, "quality": modules.quality},
                        "items": {
                            "in_inventory": [
                                {"inventory": inventory, "stack": i} for i in range(modules.count)
                            ]
                        },
                    }
                ]
        entities.append(entity)
    label = "Factorio EDA" + (" · placement only" if not d.routing else "")
    result = {
        "item": "blueprint",
        "label": label,
        "entities": entities,
        "version": version_number(tech.version),
    }
    if d.routing and d.routing.wires:
        result["wires"] = [[numbers[w.a], 5, numbers[w.b], 5] for w in d.routing.wires]
    return {"blueprint": result}


def encode(data: dict) -> str:
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()
    return "0" + base64.b64encode(zlib.compress(raw, 9)).decode("ascii")
