"""Flatten inter-macro connections onto original transfers while retaining the hierarchy."""

from dataclasses import replace
from heapq import heappop, heappush
from math import ceil, hypot

import networkx as nx

from ..database import Channel, Group, Layout, PassInfo, Placement, Pose, Route, Routing, Wire
from ..structures.search import tiles
from .router import Fork, inside


def _bridge(a, b, reach, problem, blocked):
    """Find legal pole sites joining two components, including around keepouts."""

    def lower(p):
        return ceil(hypot(p[0] - b[0], p[1] - b[1]) / reach)

    moves = [
        (x, y)
        for x in range(-int(reach), int(reach) + 1)
        for y in range(-int(reach), int(reach) + 1)
        if 0 < x * x + y * y <= reach * reach
    ]
    heap = [(lower(a), 0, a)]
    costs = {a: 0}
    parent = {}
    while heap:
        _, neg, p = heappop(heap)
        if costs[p] != -neg:
            continue
        if lower(p) <= 1:
            route = []
            while p != a:
                route.append(p)
                p = parent[p]
            return route[::-1]
        for dx, dy in moves:
            q = (p[0] + dx, p[1] + dy)
            if not inside(problem, q) or q in blocked or costs.get(q, 10**9) <= 1 - neg:
                continue
            costs[q] = 1 - neg
            parent[q] = p
            heappush(heap, (costs[q] + lower(q), -costs[q], q))
    raise ValueError("No legal power bridge between placed groups")


def power(design, tech, wires, pole, allocate):
    space = design.validate(tech).space
    blocked = set(space.occupancy)
    for rect in design.problem.blocked:
        blocked.update(tiles(rect))
    graph = nx.Graph()
    locations = {}
    for mid, proto in space.prototypes.items():
        if tech.entities[proto]["type"] == "electric-pole":
            if proto != pole:
                raise ValueError("Mixed pole types are unsupported")
            pos = space.world[mid]
            locations[mid] = (pos.x2 // 2, pos.y2 // 2)
            graph.add_node(mid)
    graph.add_edges_from((w.a, w.b) for w in wires)
    reach = tech.entities[pole]["maximum_wire_distance"]
    posts = []
    while len(graph) and not nx.is_connected(graph):
        first = nx.node_connected_component(graph, next(iter(graph)))
        _, a, b = min(
            (hypot(x - u, y - v), a, b)
            for a, (x, y) in locations.items()
            for b, (u, v) in locations.items()
            if a in first and b not in first and graph.degree(a) < 5 and graph.degree(b) < 5
        )
        prev = a
        for p in _bridge(locations[a], locations[b], reach, design.problem, blocked):
            mid = allocate(f"bridge-{len(posts) + 1}")
            posts.append(Placement(mid, Pose.tile(*p), prototype=pole))
            locations[mid] = p
            blocked.add(p)
            wires.append(Wire(prev, mid))
            graph.add_edge(prev, mid)
            prev = mid
        wires.append(Wire(prev, b))
        graph.add_edge(prev, b)
    return posts


def build(source, tech, macros, sites, nets, routes, eq, options):
    ids = {m.id for m in source.implementation.machines} | {
        p.id for p in (*source.problem.supplies, *source.problem.targets)
    }
    ids.update(t.id for t in source.implementation.transfers)
    names = {}

    def allocate(label):
        while label in ids:
            label += "_"
        ids.add(label)
        return label

    def name(i, mid):
        if mid in macros[i].members:
            return mid
        if (i, mid) not in names:
            names[i, mid] = allocate(f"m{i + 1}/{mid}")
        return names[i, mid]

    places, groups, wires, paths = [], [], [], []
    channels = {}
    edge_by_id = {e.id: e for e in source.implementation.transfers}

    def reserve(mid, lane, capacity):
        key = mid, lane
        if key not in channels:
            cid = allocate(f"{mid}/{lane}")
            channels[key] = Channel(cid, mid, lane, capacity)
        return channels[key].id

    def local(i, part):
        return tuple(reserve(name(i, c.entity), c.kind, c.capacity_per_minute) for c in part)

    for i, (m, s) in enumerate(zip(macros, sites, strict=True)):
        root = allocate(f"macro-{i + 1}")
        groups.append(Group(root, s.pose(m)))
        for g in m.layout.groups:
            groups.append(Group(name(i, g.id), g.pose, name(i, g.parent) if g.parent else root))
        for p in m.layout.placements:
            places.append(
                Placement(
                    name(i, p.id),
                    p.pose,
                    name(i, p.parent) if p.parent else root,
                    p.prototype,
                    p.underground,
                )
            )
        wires.extend(Wire(name(i, w.a), name(i, w.b)) for w in m.wires)
        for edge, parts in m.internal.items():
            for part in parts:
                paths.append(
                    Route(edge, edge_by_id[edge].per_minute * part.fraction, local(i, part.path))
                )

    shared = {}
    for n, path in zip(nets, routes.runs, strict=True):
        backbone = []
        for item in path:
            if item not in shared:
                mid = allocate(f"trunk-{len(shared) + 1}")
                shared[item] = mid
                if isinstance(item, Fork):
                    (x, y), (u, v) = item.first, item.second
                    splitter = eq.belt.replace("transport-belt", "splitter")
                    if tech.entities.get(splitter, {}).get("type") != "splitter":
                        raise ValueError(f"No matching splitter for {eq.belt}")
                    pose = Pose(x + u + 1, y + v + 1, item.turns)
                    places.append(Placement(mid, pose, prototype=splitter))
                else:
                    places.append(
                        Placement(
                            mid,
                            Pose.tile(*item.tile, turns=item.turns),
                            prototype=eq.underground if item.role else eq.belt,
                            underground=item.role,
                        )
                    )
            backbone.append(shared[item])
        for f in n.flows:
            middle = tuple(reserve(k, f.lane, eq.lane_rate) for k in backbone)
            paths.append(
                Route(
                    f.edge,
                    f.rate,
                    local(n.start.index, f.prefix) + middle + local(n.end.index, f.suffix),
                )
            )

    provenance = PassInfo(
        "macro-annealing" if options.iterations else "greedy",
        "1",
        (("seed", str(options.seed)), ("iterations", str(options.iterations))),
    )

    def placed():
        return replace(source, seed=options.seed).with_stage(
            Layout(tuple(places), tuple(groups)), provenance
        )

    posts = power(placed(), tech, wires, eq.pole, allocate)
    places.extend(posts)
    final = placed().with_stage(
        Routing(tuple(channels.values()), tuple(paths), tuple(wires)),
        PassInfo("directional-a-star", "1"),
    )
    final.validate(tech)
    return final, len(posts)
