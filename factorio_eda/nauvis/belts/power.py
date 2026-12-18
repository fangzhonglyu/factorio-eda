"""Pack medium poles into the free tiles of an already routed factory."""

from collections import Counter, defaultdict
from heapq import heapify, heappop, heappush
from math import ceil, floor, hypot

from ...optimization import footprint

POLE = "medium-electric-pole"


def _cover(f, radius, blocked):
    """Cover electric footprints with a preference for gaps between inserters."""
    covers = defaultdict(set)
    row = Counter()
    loads = set()
    fixed = {(floor(e["x"]), floor(e["y"])) for e in f.entities if e["name"] == POLE}
    for i, e in enumerate(f.entities):
        proto = f.tech.entities[e["name"]]
        if proto.get("energy_source", {}).get("type") != "electric":
            continue
        w, h = footprint(f.tech, e["name"], e["direction"])
        x, y = int(e["x"] - w / 2), int(e["y"] - h / 2)
        if any(
            x - radius <= a < x + w + radius and y - radius <= b < y + h + radius for a, b in fixed
        ):
            continue
        loads.add(i)
        # Any tile of a multi-tile consumer can intersect the supply square.
        for u in range(x - radius, x + w + radius):
            for v in range(y - radius, y + h + radius):
                if (u, v) not in blocked:
                    covers[u, v].add(i)
        if proto["type"] == "inserter":
            for step in (-2, -1, 1, 2):
                if e["direction"] % 8:
                    row[x, y + step] += 1
                else:
                    row[x + step, y] += 1

    def priority(site, count):
        # A position in an arm row can trade one load for a tighter placement.
        return -count - bool(row[site]), -row[site], site

    queue = [priority(p, len(ids)) for p, ids in covers.items()]
    heapify(queue)
    chosen = []
    # Re-evaluate only the current winner. Every cached gain is an upper bound.
    while loads and queue:
        rank = heappop(queue)
        p = rank[-1]
        gain = len(covers[p] & loads)
        if not gain:
            continue
        updated = priority(p, gain)
        if updated != rank:
            heappush(queue, updated)
            continue
        chosen.append(p)
        loads.difference_update(covers[p])
    if loads:
        e = f.entities[min(loads)]
        raise ValueError(f"No free medium pole site for {e['name']} at {(e['x'], e['y'])}")

    # Drop poles made redundant by the overlap of later supply squares.
    counts = Counter(i for p in chosen for i in covers[p])
    retained = set()
    for p in reversed(chosen):
        if all(counts[i] > 1 for i in covers[p]):
            counts.subtract(covers[p])
        else:
            retained.add(p)
    return retained


def critical_sites(f, nets):
    """Keep a minimal set of shared pole sites for consumers in tight channels."""
    radius = floor(f.tech.entities[POLE]["supply_area_distance"])
    blocked = f.blocked | f.occupied | f.sockets | {p[:2] for n in nets for p in (n.start, n.end)}
    choices = []
    for e in f.entities:
        if e["name"] not in {"beacon", "big-mining-drill", "electric-mining-drill"}:
            continue
        w, h = footprint(f.tech, e["name"], e["direction"])
        x, y = int(e["x"] - w / 2), int(e["y"] - h / 2)
        free = {
            (i, j)
            for i in range(x - radius, x + w + radius)
            for j in range(y - radius, y + h + radius)
            if (i, j) not in blocked
        }
        if 0 < len(free) <= radius * (w + 2 * radius):
            choices.append(free)
    sites = set()
    while choices:
        cover = Counter(p for options in choices for p in options)
        site = min(cover, key=lambda p: (-cover[p], p))
        sites.add(site)
        choices = [opts for opts in choices if site not in opts]
    return sites


def _tree(sites):
    """Prim tree of pole centers, using linear storage and deterministic ties."""
    previous = min(sites)
    costs = {p: (float("inf"), previous) for p in sorted(sites) if p != previous}
    while costs:
        x, y = previous
        for p, (value, _) in costs.items():
            dist = (x - p[0]) ** 2 + (y - p[1]) ** 2
            if dist < value:
                costs[p] = dist, previous
        previous = min(costs, key=costs.get)
        d2, start = costs.pop(previous)
        yield start, previous, d2


def _bridge(a, b, reach, steps, blocked, bounds):
    """Find a minimum-hop wire path. Only pole tiles need to be free."""
    left, top, right, bottom = bounds
    queue = [(0, 0, 0, a)]
    parent = {a: None}
    best = {a: 0}
    while queue:
        _, distance, hops, p = heappop(queue)
        if best[p] != hops:
            continue
        if p != a and distance <= reach:
            while p != a:
                yield p
                p = parent[p]
            return
        for dx, dy in steps:
            x, y = p[0] + dx, p[1] + dy
            q = x, y
            if q in blocked or best.get(q, hops + 2) <= hops + 1:
                continue
            if not (left <= x <= right and top <= y <= bottom):
                continue
            best[q] = hops + 1
            parent[q] = p
            distance = hypot(b[0] - x, b[1] - y)
            heappush(queue, (hops + 1 + ceil(distance / reach), distance, hops + 1, q))
    raise ValueError(f"No medium pole bridge from {a} to {b}")


def power(f):
    """Place 1×1 poles and wire them after the last physical route is fixed."""
    proto = f.tech.entities[POLE]
    radius = floor(proto["supply_area_distance"])
    reach = proto["maximum_wire_distance"]
    blocked = f.occupied | f.blocked
    ids = {
        (floor(e["x"]), floor(e["y"])): i for i, e in enumerate(f.entities, 1) if e["name"] == POLE
    }
    sites = _cover(f, radius, blocked) | ids.keys()
    if not sites:
        raise ValueError("No electric consumers to power")
    limit = floor(reach)
    steps = [
        (u, v)
        for u in range(-limit, limit + 1)
        for v in range(-limit, limit + 1)
        if 0 < u * u + v * v <= reach**2
    ]
    xs, ys = zip(*sites, strict=True)
    bounds = min(xs) - limit, min(ys) - limit, max(xs) + limit, max(ys) + limit
    relays = set()
    for a, b, d2 in _tree(sites):
        if d2 > reach**2:
            relays.update(_bridge(a, b, reach, steps, blocked, bounds))
    sites.update(relays)
    f.group = "power"
    ids.update({p: f.place(POLE, *p) for p in sorted(sites - ids.keys())})
    # Neighboring bridges can share connections. Recompute the tree on the
    # actual poles so the copper circuit contains exactly one spanning tree.
    f.wires = [(ids[a], ids[b]) for a, b, _ in _tree(sites)]
    # The 2×2 scenario-only generator needs just one covered tile. In
    # a dense module a short temporary connection can power it from outside
    # the block, without changing the copper network or the blueprint.
    for x, y in ids:
        for i in range(x - radius - 1, x + radius + 1):
            for j in range(y - radius - 1, y + radius + 1):
                if f.free(i, j, 2, 2):
                    f.power = (i + 1, j + 1)
                    return
    for dx, dy in sorted(steps, key=lambda p: p[0] ** 2 + p[1] ** 2):
        for (x, y), index in ids.items():
            u, v = x + dx, y + dy
            if not f.free(u, v):
                continue
            for a, b in ((1, 0), (-2, 0), (0, 1), (0, -2)):
                if f.free(u + a, v + b, 2, 2):
                    f.power = (u + a + 1, v + b + 1)
                    f.test_pole = (u, v, index)
                    return
    raise ValueError("No clear site within a temporary pole span of the factory")
