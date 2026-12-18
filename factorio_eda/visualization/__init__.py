"""Bundle resolved geometry and connectivity into a portable, offline inspector."""

import json
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path

import networkx as nx

from ..blueprint import blueprint, encode, output_filters
from ..database import Analysis, Design, operation
from ..database.codec import encode as record
from ..technology.library import Technology
from ..verification import simulate


def _columns(nodes, links):
    """Layer a directed graph. Cyclic production groups stay in the same column."""
    graph = nx.DiGraph()
    graph.add_nodes_from(nodes)
    graph.add_edges_from((e["source"], e["destination"]) for e in links)
    dag = nx.condensation(graph)
    for i, layer in enumerate(nx.topological_generations(dag)):
        for component in layer:
            for name in dag.nodes[component]["members"]:
                nodes[name]["column"] = i


def _flow(analysis, operations):
    """Aggregate mapped transfers. Preserve unassigned material pools before mapping."""
    d = analysis.design
    nodes = {name: dict(row) for name, row in operations.items()}
    draws = {r.port: str(r.per_minute) for r in d.production.imports}
    for t in (*d.problem.targets, *d.problem.supplies):
        nodes[t.id] = {
            "id": t.id,
            "label": t.id,
            "kind": "target",
            "material": t.name,
            "supply": t in d.problem.supplies,
            "quality": t.quality,
            "rate": draws.get(t.id, "0") if t in d.problem.supplies else str(t.per_minute),
        }
    rates = Counter()
    if d.implementation:
        owners = {m.id: m.operation for m in d.implementation.machines}
        for edge in d.implementation.transfers:
            rates[
                owners.get(edge.source, edge.source),
                owners.get(edge.destination, edge.destination),
                edge.material,
            ] += edge.per_minute
    else:
        pools = {}
        for (owner, side, material), rate in analysis.production_ports.items():
            if material not in pools:
                name = f"material-{len(pools)}"
                while name in nodes:
                    name += "-"
                pools[material] = name
                nodes[name] = {
                    "id": name,
                    "kind": "pool",
                    "label": material.name,
                    "quality": material.quality,
                    "material": material.name,
                }
            pool = pools[material]
            src, dst = (owner, pool) if side == "out" else (pool, owner)
            rates[src, dst, material] += rate
    links = [
        {
            "id": f"flow-{i}",
            "source": a,
            "destination": b,
            "material": record(m),
            "per_minute": str(rate),
        }
        for i, ((a, b, m), rate) in enumerate(rates.items())
    ]
    _columns(nodes, links)
    return {"nodes": list(nodes.values()), "links": links}


def scene(analysis: Analysis, tech: Technology, name: str) -> dict:
    """Only serialize projections needed for the inspector, never private file paths."""
    d, space = analysis.design, analysis.space
    payload = {
        "name": name,
        "summary": analysis.summary(),
        "problem": dict(
            record(d.problem), patches=[dict(record(p), id=p.id) for p in d.problem.patches]
        ),
        "entities": [],
        "groups": [],
        "transfers": [],
        "paths": [],
        "wires": [],
    }
    if d.production is None:
        return payload
    operations = {}
    machines = {m.id: m for m in d.implementation.machines} if d.implementation else {}
    membership = defaultdict(list)
    for m in machines.values():
        membership[m.operation].append(m.id)
    patches = {p.id: p.resource for p in d.problem.patches}
    for row in (*d.production.mining, *d.production.processes):
        coefficients = operation(tech, d.problem, row)
        outputs = coefficients.outputs
        operations[row.id] = {
            "id": row.id,
            "label": getattr(row, "recipe", None) or patches[row.patch],
            "kind": "process" if hasattr(row, "recipe") else "mine",
            "material": outputs[0][0].name if outputs else "",
            "rate": str(row.cycles_per_minute),
            "members": membership[row.id],
            "quality": getattr(row, "quality", "normal"),
            "modules": record(row.modules) if row.modules else None,
            "productivity": str(getattr(row, "productivity", 0)),
            "inputs": [[m.name, str(q * row.cycles_per_minute)] for m, q in coefficients.inputs],
            "outputs": [[m.name, str(q * row.cycles_per_minute)] for m, q in outputs],
        }
    payload["flow"] = _flow(analysis, operations)
    if d.implementation:
        payload["transfers"] = [record(e) for e in d.implementation.transfers]
        instances = {n["id"]: dict(n) for n in payload["flow"]["nodes"] if n["kind"] == "target"}
        for m in machines.values():
            op = operations[m.operation]
            instances[m.id] = {
                "id": m.id,
                "label": m.id,
                "kind": "machine",
                "prototype": m.prototype,
                "rate": str(m.cycles_per_minute),
                "material": op["material"],
                "quality": op["quality"],
                "machineQuality": m.quality,
                "modules": op["modules"],
                "productivity": op["productivity"],
            }
        _columns(instances, payload["transfers"])
        payload["instances"] = list(instances.values())
    if space is None:
        return payload
    payload["blueprint"] = encode(blueprint(analysis, tech, layout_only=True))
    filters = output_filters(analysis)
    patch_keys = {m.id: m.patch for m in d.production.mining}
    for k, p in space.placements.items():
        proto = space.prototypes[k]
        machine = machines.get(k)
        row = {
            "id": k,
            "prototype": proto,
            "kind": tech.entities[proto]["type"],
            "box": asdict(space.boxes[k]),
            "turns": space.world[k].turns,
            "parent": p.parent,
            "underground": p.underground,
        }
        if k in filters:
            row["filters"] = [
                {"name": item, "quality": quality} for item, quality in sorted(filters[k])
            ]
        if machine:
            op = operations[machine.operation]
            row.update(
                patch=patch_keys.get(machine.operation),
                quality=op["quality"],
                machineQuality=machine.quality,
                modules=op["modules"],
                operation=machine.operation,
                material=op["material"],
                label=op["label"],
                rate=str(machine.cycles_per_minute),
            )
        payload["entities"].append(row)
    payload["groups"] = [
        {
            "id": k,
            "parent": g.parent,
            "members": sorted(space.members[k]),
            "box": asdict(space.bounds(k)),
        }
        for k, g in space.groups.items()
    ]
    if d.routing:
        channels = {ch.id: ch for ch in d.routing.channels}
        for route in d.routing.paths:
            payload["paths"].append(
                {
                    "transfer": route.transfer,
                    "per_minute": str(route.per_minute),
                    "via": [channels[c].entity for c in route.channels],
                }
            )
        materials = {t.id: t.material for t in d.implementation.transfers}
        carried = defaultdict(set)
        lane_items = defaultdict(dict)
        for route in d.routing.paths:
            for cid in route.channels:
                channel = channels[cid]
                if channel.kind in ("left", "right"):
                    lane_items[channel.entity][channel.kind] = record(materials[route.transfer])
        for path in payload["paths"]:
            for entity in path["via"]:
                carried[entity].add(materials[path["transfer"]])
        for entity in payload["entities"]:
            choices = carried.get(entity["id"], ())
            if entity["id"] in lane_items:
                entity["lanes"] = lane_items[entity["id"]]
            if len(choices) == 1:
                entity["carrying"] = record(next(iter(choices)))
        payload["channels"] = [record(ch) for ch in channels.values()]
        payload["wires"] = [asdict(w) for w in d.routing.wires]
    return payload


def bundle(scenes: list[dict]) -> str:
    assets = Path(__file__).parent
    template = (assets / "index.html").read_text(encoding="utf-8")
    data = json.dumps(scenes, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    return (
        template.replace("/*STYLE*/", (assets / "viewer.css").read_text(encoding="utf-8"))
        .replace("/*SCRIPT*/", (assets / "viewer.js").read_text(encoding="utf-8"))
        .replace("/*DATA*/", data)
    )


def render(tech: Technology, paths: list[Path], output: Path, engine: Path | None = None):
    scenes = []
    for path in paths:
        analysis = Design.inspect(path, tech)
        data = scene(analysis, tech, path.stem)
        if engine and analysis.space:
            data["verification"] = simulate(
                analysis, tech, engine, layout_only=analysis.design.routing is None
            )
            data["verification"]["checkpoint"] = path.name
        scenes.append(data)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(bundle(scenes), encoding="utf-8")
    return [s["verification"] for s in scenes if "verification" in s]


def render_catalog(catalog, tech: Technology, output: Path, report: dict | None = None):
    """Expose local alternatives without treating them as global placement snapshots."""
    cases = []
    for i, candidate in enumerate(catalog.candidates, 1):
        info = candidate.info
        data = scene(
            candidate.design.validate(tech),
            tech,
            f"Cell {i:03d} · {info['width']} × {info['height']}",
        )
        data["structure"] = {
            k: info[k]
            for k in (
                "unit_counts",
                "mean_utilization",
                "ports",
                "internal_per_minute",
                "direct_inserters",
                "shared_belts",
                "underground_pairs",
                "long_inserters",
                "shared_pickups",
                "terminal_tiles",
                "contested_inputs",
                "columns",
                "rows",
                "mirror_x",
                "mirror_y",
                "belts",
                "poles",
            )
        }
        if "track" in info:
            data["structure"]["track"] = info["track"]
        if "periodic" in info:
            data["structure"]["periodic"] = info["periodic"]
        if i == 1 and report is not None:
            data["verification"] = report
        cases.append(data)
    if not cases:
        cases.append(scene(catalog.source.validate(tech), tech, "No cell found · source graph"))
    output.write_text(bundle(cases), encoding="utf-8")
