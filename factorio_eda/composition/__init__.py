"""Exact machine covering followed by bounded, local physical composition."""

import json
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from heapq import nsmallest

from ..blueprint import blueprint, encode
from ..database import Design
from ..structures import Candidate
from ..structures import Options as EquipmentOptions
from ..structures.groups import Network
from ..structures.physical import build, physical
from ..structures.transport import streams
from .cover import exact_covers, index_cells
from .interface import dimensions, interface, load_cells
from .stitch import proposals

__all__ = ["Options", "compose", "load_cells", "interface", "index_cells", "exact_covers"]


@dataclass(frozen=True)
class Options:
    max_cells: int = 5
    covers: int = 4
    beam: int = 4
    variants: int = 3
    budget: int = 600


@dataclass
class Blocks:
    source: Design
    candidates: list[Candidate]
    report: dict

    def write(self, root, tech, reports=None):
        from ..visualization import bundle, scene

        root.mkdir(exist_ok=True, parents=True)
        entries, scenes = [], []
        for i, c in enumerate(self.candidates, 1):
            name = f"block-{i:03d}"
            c.design.write(root / (name + ".json"), tech)
            analysis = c.design.validate(tech)
            (root / (name + ".txt")).write_text(encode(blueprint(analysis, tech)) + "\n")
            data = scene(
                analysis,
                tech,
                f"Block {i:03d} · {len(c.info['units'])} cells · {c.info['area']} tiles",
            )
            data["structure"] = c.info
            entry = {**c.info, "checkpoint": name + ".json"}
            if reports and i in reports:
                data["verification"] = entry["measurement"] = reports[i]
            entries.append(entry)
            scenes.append(data)
        data = {
            "schema": 1,
            "technology": asdict(self.source.technology),
            "candidates": entries,
            **self.report,
        }
        (root / "catalog.json").write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
        if scenes:
            (root / "index.html").write_text(bundle(scenes), encoding="utf-8")


def _cross(net, left, right):
    return tuple(
        e
        for e in net.analysis.design.implementation.transfers
        if (e.source in left and e.destination in right)
        or (e.source in right and e.destination in left)
    )


def _estimate(part):
    b = dimensions(part)
    length = sum(
        1
        + abs(link.source.belt[0] - link.sink.belt[0])
        + abs(link.source.belt[1] - link.sink.belt[1])
        for link in part.links
    )
    return b.width * b.height, length, b.width + b.height


def _rank(row):
    part, plan = row
    area, _, belts, poles = plan.cost
    ports = {path[0 if t.side == "in" else -1] for path, taps, _ in plan.lines for t in taps}
    return area, len(ports), belts, poles


def _prune(rows, beam):
    selected, extra, seen = [], [], set()
    for row in sorted(rows, key=_rank):
        part, plan = row
        key = (
            plan.area.width,
            plan.area.height,
            tuple(
                sorted(
                    (t.side, t.material.name, t.material.quality, t.face, t.reach)
                    for t in part.sketch.taps
                )
            ),
        )
        (extra if key in seen else selected).append(row)
        seen.add(key)
    return (selected + extra)[:beam]


def _grow(net, cover, library, eq, options, sinks, stats):
    """Start at a well-connected cell. Try every connected extension at each depth."""
    groups = cover.groups
    scope = set().union(*groups)
    root = max(groups, key=lambda g: len(_cross(net, set(g), scope - set(g))))
    frontier = {frozenset([root]): [p for _, p in library[root][: options.variants]]}
    for _ in range(len(groups) - 1):
        batches = defaultdict(list)
        for chosen, states in frontier.items():
            members = set().union(*chosen)
            for group in groups:
                if group in chosen:
                    continue
                edges = _cross(net, members, set(group))
                if not edges:
                    continue
                for state in states:
                    for _, other in library[group][: options.variants]:
                        # Keep alternatives for each input variant. Otherwise many
                        # cheap but blocked joins can starve a feasible port layout.
                        trials = nsmallest(
                            options.budget + 1, proposals(state, other, edges, eq), key=_estimate
                        )
                        if not trials:
                            stats["incompatible_pairs"] += 1
                        successes = 0
                        for i, part in enumerate(trials):
                            if i >= options.budget:
                                stats["capped_pairs"] += 1
                                break
                            stats["tried"] += 1
                            plan = physical(
                                part.sketch,
                                eq,
                                net.tech,
                                links=part.links,
                                sinks=sinks,
                                balance_ends=True,
                            )
                            if plan:
                                batches[chosen | {group}].append((part, plan))
                                stats["routed"] += 1
                                successes += 1
                                if successes >= 2:
                                    break
        if not batches:
            return []
        survivors = {key: _prune(rows, options.beam) for key, rows in batches.items()}
        frontier = {key: [part for part, _ in rows] for key, rows in survivors.items()}
    return survivors[frozenset(groups)]


def _block(net, part, plan, eq, cover_index):
    groups = tuple(ids for _, ids in part.members)
    d, ports = build(net, plan, groups, eq, algorithm="cell-composition")
    inner, _ = net.partition(part.boxes)
    tabs = {t for link in part.links for t in (link.source, link.sink)}
    tabs.update(plan.sketch.taps)
    machines = Counter(m.operation for m in d.implementation.machines)
    info = {
        "unit_counts": dict(machines),
        "units": groups,
        "columns": len(groups),
        "rows": 1,
        "mirror_x": False,
        "mirror_y": False,
        "width": plan.area.width,
        "height": plan.area.height,
        "area": plan.cost[0],
        "poles": len(plan.poles),
        "belts": plan.cost[2],
        "long_inserters": len({t.arm for t in tabs if t.reach == 2}),
        "shared_pickups": len(tabs) - len({t.arm for t in tabs}),
        "underground_pairs": len(plan.tunnels) // 2,
        "shared_belts": sum(len(streams(ts)) > 1 for _, ts, _ in plan.lines),
        "direct": sorted(part.sketch.direct),
        "direct_inserters": sum(map(len, part.sketch.direct.values())),
        "internal_per_minute": str(sum(t.per_minute for t in inner)),
        "direct_per_minute": str(sum(t.per_minute for t in inner if t.id in part.sketch.direct)),
        "ports": ports,
        "terminal_tiles": len({tuple(p["tile"]) for p in ports}),
        "block": {
            "cover": cover_index,
            "children": [{"cell": name, "machines": ids} for name, ids in part.members],
            "joins": part.joins,
            "belt_transfers": sorted({link.transfer for link in part.links}),
        },
    }
    candidate = Candidate(d, info)
    # Re-read the same representation that will be used by the next level.
    _, pins = interface(net, candidate, "block")
    byid = {e.id: e for e in net.analysis.design.implementation.transfers}
    for p in pins:
        parent_pins = {
            getattr(byid[tid], "source" if p["side"] == "in" else "destination")
            for link in p["bindings"]
            for tid in link["original"]
        }
        p["outside"] = sorted(parent_pins)
    info["ports"] = pins
    return candidate


def compose(source, tech, cells, options=None, *, members=None, equipment=None):
    """Cover the requested machines exactly once. Preserve all external net bindings."""
    opts = options or Options()
    if opts.max_cells < 2 or min(opts.covers, opts.variants, opts.beam, opts.budget) < 1:
        raise ValueError("Need at least two cells and positive search limits")
    net = Network(source.validate(tech), tech)
    scope = set(net.graph if members is None else members)
    if not scope or scope - set(net.graph):
        raise ValueError("Select mapped item machines supported by structure discovery")
    policy = equipment or EquipmentOptions(shared_pickups=True, long_handed=True, underground=True)
    eq = policy.equipment(tech)
    library = index_cells(net, cells, scope)
    covers = exact_covers(library, scope, opts)
    targets = {t.id for t in source.problem.targets}
    sinks = defaultdict(set)
    for e in source.implementation.transfers:
        if e.destination in targets:
            sinks[e.source, e.material].add(e.destination)
    report = {
        "options": asdict(opts),
        "equipment": asdict(policy),
        "members": sorted(scope),
        "outside_scope": sorted(set(net.machines) - scope),
        "covers": [],
    }
    ranked = []
    for i, cover in enumerate(covers, 1):
        stats = Counter()
        rows = _grow(net, cover, library, eq, opts, sinks, stats)
        report["covers"].append({**asdict(cover), "search": dict(stats), "retained": len(rows)})
        for part, plan in rows:
            ranked.append((_rank((part, plan)), i, part, plan))
    result = [
        _block(net, p, plan, eq, i) for _, i, p, plan in sorted(ranked, key=lambda row: row[0])
    ]
    report["status"] = (
        "routed" if result else "stitch search exhausted" if covers else "no exact cover"
    )
    return Blocks(source, result, report)
