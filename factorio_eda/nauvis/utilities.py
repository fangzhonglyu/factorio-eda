"""Close coverage gaps over the actual terrain and wire all networks together."""

from math import hypot

import networkx as nx


def positions(f, kind):
    return {i: (e["x"], e["y"]) for i, e in enumerate(f.entities, 1) if e["name"] == kind}


def site(f, p, w, r):
    x, y = map(int, p)
    for distance in range(r + 1):
        for j in range(-distance, distance + 1):
            for i in range(-distance, distance + 1):
                if max(abs(i), abs(j)) == distance and f.free(x + i - w // 2, y + j - w // 2, w, w):
                    return x + i, y + j
    raise ValueError(f"No {w}x{w} utility site near {p}")


def connect(f, kind, size, reach):
    points = positions(f, kind)
    g = nx.Graph()
    for i, (x, y) in points.items():
        g.add_node(i)
        for j, (u, v) in points.items():
            dist = hypot(x - u, y - v)
            if i < j and dist <= reach:
                g.add_edge(i, j, weight=dist)
    while not nx.is_connected(g):
        group = nx.node_connected_component(g, next(iter(g)))
        _, i, j = min(
            (hypot(x - u, y - v), i, j)
            for i, (x, y) in points.items()
            if i in group
            for j, (u, v) in points.items()
            if j not in group
        )
        x, y = points[i]
        u, v = points[j]
        loc = site(f, ((x + u) / 2, (y + v) / 2), size, int(reach * 0.5))
        new = f.place(kind, *loc)
        for k, (x, y) in points.items():
            dist = hypot(loc[0] - x, loc[1] - y)
            if dist <= reach:
                g.add_edge(k, new, weight=dist)
        g.add_node(new)
        points[new] = loc
        if len(points) > 500:
            raise ValueError("Utility network could not connect")
    return nx.minimum_spanning_tree(g)


def utilities(f, *, infill=None, freight=True):
    f.group = "logistics"
    # Charging headroom near mines and less populated smelting rows.
    spacing = f.tuning.spacing if f.tuning else 16
    last = max(e["y"] for e in f.entities if e["name"] == "requester-chest") if f.tuning else 130
    if infill is None:
        infill = ((x, y) for y in range(-76, int(last), spacing) for x in range(-193, 48, spacing))
    for x, y in infill:
        if f.free(x - 2, y - 2, 4, 4):
            f.place("roboport", x, y)

    def cover(kind, targets, width, radius):
        points = list(positions(f, kind).values())
        for e in list(f.entities):
            if e["name"] not in targets:
                continue
            x, y = e["x"], e["y"]
            if any(max(abs(x - u), abs(y - v)) <= radius for u, v in points):
                continue
            p = site(f, (x, y), width, int(radius))
            if max(abs(p[0] - x), abs(p[1] - y)) > radius + 0.5:
                raise ValueError("coverage")
            f.place(kind, *p)
            points.append(p)

    if freight:
        cover("roboport", {"requester-chest", "passive-provider-chest"}, 4, 24)
        connect(f, "roboport", 4, 46)
    f.group = "power"
    cover(
        "substation",
        {
            "pumpjack",
            "oil-refinery",
            "chemical-plant",
            "assembling-machine-3",
            "electric-furnace",
            "big-mining-drill",
            "roboport",
            "fast-inserter",
            "bulk-inserter",
            "long-handed-inserter",
            "beacon",
            "arithmetic-combinator",
            "decider-combinator",
        },
        2,
        9,
    )
    g = connect(f, "substation", 2, 18)
    f.wires = list(g.edges)
    for x, y in positions(f, "substation").values():
        if f.free(int(x) + 2, int(y), 2, 2):
            f.power = (int(x) + 3, int(y) + 1)
            break
    else:
        raise ValueError("No site for test power supply")
