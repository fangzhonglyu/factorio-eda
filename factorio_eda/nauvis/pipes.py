"""Pipe headers for the refinery, cracking, chemical and fluid crafting rows."""

from collections import defaultdict, deque
from itertools import groupby
from math import ceil, floor


def bury_runs(f, minimum):
    """Replace straight, untapped pipe spans without changing the two end connections."""
    pipes = {
        (floor(e["x"]), floor(e["y"])): i
        for i, e in enumerate(f.entities, 1)
        if e["name"] == "pipe"
        and not any(e.get(k) for k in ("macro", "inlet", "terminal", "control_behavior"))
    }
    gone = set()
    length = f.tech.entities["pipe-to-ground"]["fluid_box"]["pipe_connections"][1][
        "max_underground_distance"
    ]
    # Preserve underground crossings along the same axis. A new pair
    # placed inside a longer span would steal that span's connection.
    buried = set()
    mouths = {
        (floor(e["x"]), floor(e["y"])): e["direction"] // 4
        for e in f.entities
        if e["name"] == "pipe-to-ground"
    }
    for (x, y), d in mouths.items():
        if d not in (0, 3):
            continue
        dx, dy = (1, 0) if d == 3 else (0, 1)
        for i in range(1, length + 1):
            p = (x + i * dx, y + i * dy)
            if mouths.get(p) == (d + 2) % 4:
                break
            buried.add((*p, dy))
    # A gap of length-1 leaves the next open connection above ground.
    for axis in (0, 1):
        runs = defaultdict(list)
        for p, i in pipes.items():
            if (*p, axis) in buried:
                continue
            along, cross = p[axis], p[1 - axis]

            def at(a, b, axis=axis):
                return (b, a) if axis else (a, b)

            if not all(at(along + d, cross) in pipes for d in (-1, 1)):
                continue
            if any(at(along, cross + d) in f.occupied for d in (-1, 1)):
                continue
            runs[cross, f.entities[i - 1]["fluid"]].append((along, i))
        for line in runs.values():
            for _, group in groupby(enumerate(sorted(line)), lambda pair: pair[1][0] - pair[0]):
                ids = [i for _, (_, i) in group]
                for j in range(0, len(ids), length + 1):
                    chunk = ids[j : j + length + 1]
                    if len(chunk) < minimum:
                        continue
                    for i, d in ((chunk[0], 3 + axis), (chunk[-1], 1 + axis)):
                        f.entities[i - 1].update(name="pipe-to-ground", direction=(d % 4) * 4)
                    gone.update(chunk[1:-1])
    # Entity numbers are referenced by both copper and circuit wires.
    kept = []
    remap = {}
    for i, e in enumerate(f.entities, 1):
        if i in gone:
            f.occupied.remove((floor(e["x"]), floor(e["y"])))
            continue
        if "regulator" in e:
            e["regulator"]["arm"] = remap[e["regulator"]["arm"]]
        kept.append(e)
        remap[i] = len(kept)
    f.wires = [(remap[a], remap[b]) for a, b in f.wires]
    f.entities = kept


def manifold(f, left=-188, top_edge=-165, *, tight=False, reverse=False, solid_rows=None):
    """Place the connected wet rows, leaving the two map feeds open."""

    def stride(k):
        if not tight:
            return 6 if f.types[k] == "oil-refinery" else 7
        proto = f.tech.entities[f.types[k]]
        width = ceil(proto["collision_box"][1][0] - proto["collision_box"][0][0])
        recipe = f.tech.recipes[k]
        return width + 2 * sum(
            any(i["type"] == "item" for i in recipe[role]) for role in ("ingredients", "results")
        )

    keys = [k for k in f.count if f.fluid(k)]
    outputs = defaultdict(list)
    order = sorted(keys, key=lambda k: (-f.count[k] * stride(k), k))
    if reverse:
        order.reverse()
    for key in order:
        r = f.tech.recipes[key]
        for p in r["ingredients"] + r["results"]:
            if p["type"] == "fluid":
                outputs[p["name"]].append(key)
    # Give the two remote feeds the outside of the bus.
    materials = ["crude-oil", "water", *sorted(set(outputs) - {"crude-oil", "water"})]
    # Adjacent fluid trunks need a one-tile gap. Leave an extra tile
    # at each span boundary so a pair can end and another can start.
    reach = f.tech.entities["pipe-to-ground"]["fluid_box"]["pipe_connections"][1][
        "max_underground_distance"
    ]
    bundle = reach // 2
    columns = {k: left + (2 * i + i // bundle if tight else 4 * i) for i, k in enumerate(materials)}
    start = max(columns.values()) + (4 if tight else 6)
    connections = defaultdict(list)

    def pipe(x, y, material, turn=None):
        f.place("pipe" if turn is None else "pipe-to-ground", x, y, turn or 0, fluid=material)

    def header(x, y, m):
        connections[m].append(y)
        cursor = columns[m] + 1
        # Jump a whole bundle in one pair of undergrounds. The first
        # open end faces the source, and the second faces the consumers.
        for _, crossings in groupby(
            (v for v in columns.values() if v > columns[m]),
            key=lambda v: (v - left) // (2 * bundle + 1) if tight else v,
        ):
            span = list(crossings)
            for i in range(cursor, span[0] - 1):
                pipe(i, y, m)
            pipe(span[0] - 1, y, m, 3)
            pipe(span[-1] + 1, y, m, 1)
            cursor = span[-1] + 2
        for i in range(cursor, x + 1):
            pipe(i, y, m)

    if solid_rows is not None:
        order = [
            k
            for k in order
            if not any(
                i["type"] == "item"
                for role in ("ingredients", "results")
                for i in f.tech.recipes[k][role]
            )
        ]
    gap = 2 if solid_rows is not None else (f.tuning.utility_height if tight else 4)
    y = top_edge + gap
    for key in order:
        r = f.tech.recipes[key]
        f.group = key
        proto = f.tech.entities[f.types[key]]
        inputs = [p["name"] for p in r["ingredients"] if p["type"] == "fluid"]
        products = [p["name"] for p in r["results"] if p["type"] == "fluid"]
        n = f.count[key]
        dx = stride(key)
        points = defaultdict(list)
        ports = {}
        for role, streams in (("input", inputs), ("output", products)):
            slots = [b for b in proto["fluid_boxes"] if b["production_type"] == role]
            for i, item in enumerate(streams):
                p = slots[i]["pipe_connections"][0]
                ox, oy = p["position"]
                sign = -1 if p["direction"] == 0 else 1
                ports[item] = (ox, oy + sign, oy + sign * (2 + 2 * i), sign)
        bottom = min([-1] + [p[2] for p in ports.values()])
        top = max([1] + [p[2] for p in ports.values()])
        cy = y - bottom
        for j in range(n):
            x = start + j * dx
            f.machine(key, x, cy, "side")
            for m, (ox, oy, hy, sign) in ports.items():
                points[m].append(x + ox)
                if abs(hy - oy) == 1:
                    pipe(x + ox, cy + oy, m)
                else:
                    pipe(x + ox, cy + oy, m, 2 if sign < 0 else 0)
                    pipe(x + ox, cy + hy - sign, m, 0 if sign < 0 else 2)
        for m, xs in points.items():
            header(max(xs), cy + ports[m][2], m)
        # Free utility stripes between rows for poles and charging stations.
        for x in range(start - 2, start + (n - 1) * dx + 6, 14):
            f.place("substation", x, y - gap // 2)
            if gap >= 4 and f.free(x + 3, y - 4, 4, 4):
                f.place("roboport", x + 5, y - 2)
        y = cy + top + gap + 1
    if solid_rows is not None:
        for key, cy, centers in solid_rows:
            f.group = key
            r = f.tech.recipes[key]
            proto = f.tech.entities[f.types[key]]
            for role, field, sign in (("input", "ingredients", -1), ("output", "results", 1)):
                ports = [p for p in proto["fluid_boxes"] if p["production_type"] == role]
                fluids = [p["name"] for p in r[field] if p["type"] == "fluid"]
                for i, m in enumerate(fluids):
                    ox = ports[i]["pipe_connections"][0]["position"][0]
                    taps = [x + ox for x in centers]
                    # One lateral feeds every machine. Tunnel through the
                    # item belts or beneath the nearer fluid header.
                    depth = (
                        6
                        if sign < 0 and any(p["type"] == "item" for p in r["ingredients"])
                        else 3 + 2 * i
                    )
                    for x in taps:
                        if depth == 3:
                            pipe(x, cy + sign * 2, m)
                        else:
                            pipe(x, cy + sign * 2, m, 2 if sign < 0 else 0)
                            pipe(x, cy + sign * (depth - 1), m, 0 if sign < 0 else 2)
                    header(max(taps), cy + sign * depth, m)
    return columns, connections


def oil_field(f):
    return sorted(
        (
            (v, x, y)
            for (x, y), v in f.resources["crude-oil"].items()
            if -243 < x < -191 and -171 < y < -110
        ),
        reverse=True,
    )


def plumb(f, left=-188, top_edge=-165, *, tight=False, reverse=False, solid_rows=None):
    columns, connections = manifold(
        f, left, top_edge, tight=tight, reverse=reverse, solid_rows=solid_rows
    )

    def pipe(x, y, material):
        f.place("pipe", x, y, fluid=material)

    f.group = "water"
    water = set(map(tuple, f.terrain["water"]))
    sites = [(x - 1, y) for x, y in water if x > 49 and -40 <= y < 0 and f.free(x - 3, y, 3, 1)]
    sx, sy = min(sites, key=lambda p: p[0] + p[1])
    f.place("offshore-pump", sx, sy, 1)
    wx = columns["water"]
    north = top_edge - 3 if solid_rows is None else -6
    connections["water"].append(north)
    for i in range(wx + 1, 53):
        if solid_rows is not None and 35 <= i <= 45:
            if i in (35, 45):
                f.place("pipe-to-ground", i, north, 3 if i == 35 else 1, fluid="water")
        else:
            pipe(i, north, "water")
    for j in range(north + 1, sy + 1) if north < sy else range(sy, north):
        pipe(52, j, "water")
    for i in range(53, sx):
        pipe(i, sy, "water")
    f.group = "crude-oil"
    oil = columns["crude-oil"]
    sources = []
    for _, x, y in oil_field(f):
        if f.free(x - 1, y - 2, 3, 4):
            f.place("pumpjack", x, y)
            sources.append((x + 1, y - 2))
        if len(sources) >= 7:
            break
    if not sources:
        raise ValueError("No reachable oil well")
    network = {(oil, min(connections["crude-oil"]))}
    for src in sources:
        q = deque([src])
        parent = {src: None}
        while q:
            pos = q.popleft()
            if pos in network:
                break
            x, y = pos
            for p in ((x + 1, y), (x, y + 1), (x, y - 1), (x - 1, y)):
                if (
                    p not in parent
                    and -254 < p[0] <= oil
                    and -180 < p[1] < max(-86, min(connections["crude-oil"]) + 5)
                    and (p in network or f.free(*p))
                ):
                    parent[p] = pos
                    q.append(p)
        else:
            raise ValueError("Pumpjack route exhausted")
        while parent[pos]:
            pos = parent[pos]
            network.add(pos)
    for x, y in sorted(network):
        if x != oil or y < min(connections["crude-oil"]) or y > max(connections["crude-oil"]):
            pipe(x, y, "crude-oil")
    for k, ys in connections.items():
        f.group = k
        for j in range(min(ys), max(ys) + 1):
            pipe(columns[k], j, k)
