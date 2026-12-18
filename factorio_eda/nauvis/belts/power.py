"""Size a solar field and wire every electrical load after routing."""

from collections import Counter, defaultdict
from heapq import heapify, heappop, heappush
from math import ceil, floor, hypot

from ...coverage import unavailable
from ...optimization import footprint, module_bill
from ..policy import available
from .economy import coverage

POLE = "medium-electric-pole"


def _kilo(value):
    """Read prototype energy or power strings as kJ or kW."""
    unit = value[-2]
    if unit in "kMG":
        return float(value[:-2]) * {"k": 1, "M": 1000, "G": 1_000_000}[unit]
    return float(value[:-1]) / 1000


def electric_load(f):
    """Estimate simultaneous active draw including local and broadcast effects."""

    def consumption(e):
        return sum(
            f.tech.items[k]["effect"].get("consumption", 0) * n for k, n in module_bill([e]).items()
        )

    beacons = [e for e in f.entities if e["name"] == "beacon"]
    tx = f.tech.entities["beacon"]
    total = 0
    for e in f.entities:
        p = f.tech.entities[e["name"]]
        supply = p.get("energy_source", {})
        if supply.get("type") != "electric":
            continue
        total += _kilo(supply.get("drain", "0W"))
        if p["type"] == "inserter":
            total += 60 * (
                _kilo(p["energy_per_movement"]) * p["extension_speed"]
                + _kilo(p["energy_per_rotation"]) * p["rotation_speed"]
            )
        elif p["type"].endswith("-combinator"):
            total += _kilo(p.get("active_energy_usage", "1kW"))
        elif "energy_usage" in p:
            factor = 1
            if "recipe" in e or p["type"] == "mining-drill":
                factor += consumption(e)
                hits = [b for b in beacons if coverage(f.tech, e, b)]
                if hits:
                    gain = tx["distribution_effectivity"] * tx["profile"][len(hits) - 1]
                    factor += gain * sum(map(consumption, hits))
            total += _kilo(p["energy_usage"]) * max(0.2, factor)
    return total


def _solar(f, sites, load, peak, counts, progress, *, cycle=25200, minimum=None):
    """Fit 6×7 blocks around the production floor, each with one central pole."""
    for name in ("solar-panel", "accumulator"):
        if not available(f, name):
            raise ValueError(f"Power generation requires locked research for {name}")
    # Nauvis averages 70% of peak and needs ~71 s of peak production in
    # storage (https://wiki.factorio.com/Solar_panel). Reserve 10% for starts.
    storage = f.tech.entities["accumulator"]["energy_source"]
    panels = ceil(1.1 * load / (0.7 * peak))
    batteries = max(
        ceil(71 * cycle / 25200 * peak * panels / _kilo(storage["buffer_capacity"])),
        ceil(load / _kilo(storage["output_flow_limit"])),
    )
    # Fixed modules can bring their own supply onto the common copper grid.
    minimum = minimum or Counter()
    panels = max(0, max(panels, minimum["solar-panel"]) - counts["solar-panel"])
    batteries = max(0, max(batteries, minimum["accumulator"]) - counts["accumulator"])
    if progress:
        progress("stage", f"Placing {panels:,} solar panels and {batteries:,} accumulators")
    radius = f.terrain["radius"]
    # The farthest collector pole may be hundreds of tiles from production.
    # Center the search on the floorplan and leave a one-tile survey margin.
    bounds = getattr(f, "extraction", {}).get("bounds")
    if bounds:
        x0 = bounds["x"] + bounds["width"] // 2
        y0 = bounds["y"] + bounds["height"] // 2
    else:
        xs, ys = zip(*sites, strict=True)
        x0, y0 = (min(xs) + max(xs)) // 2, (min(ys) + max(ys)) // 2
    candidates = sorted(
        ((x - x0) ** 2 + (y - y0) ** 2, x, y)
        for x in range(-radius + 4, radius - 3, 6)
        for y in range(-radius + 4, radius - 4, 7)
        if not getattr(f, "coverage", None) or f.coverage.connected((x0, y0), (x, y))
    )
    cells = iter(candidates)
    keep = sites | {(x + 1, y) for x, y in f.outlets.values()}
    f.group = "power"
    for name, count, offsets in (
        ("solar-panel", panels, [(a, b) for a in (-2, 1) for b in (-2, 2)]),
        ("accumulator", batteries, [(a, b) for a in (-2, 0, 2) for b in (-2, 0, 2) if a or b]),
    ):
        for start in range(0, count, len(offsets)):
            for _, x, y in cells:
                if f.free(x - 3, y - 3, 6, 7) and all(
                    (i, j) not in keep for i in range(x - 3, x + 3) for j in range(y - 3, y + 4)
                ):
                    break
            else:
                raise ValueError(
                    f"Insufficient clear land for {panels:,} solar panels and {batteries:,} "
                    "accumulators. Expand the map or use external power."
                )
            sites.add((x, y))
            for dx, dy in offsets[: count - start]:
                f.place(name, x + dx, y + dy)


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
        limit = f.terrain["radius"]
        for u in range(max(-limit, x - radius), min(limit, x + w + radius)):
            for v in range(max(-limit, y - radius), min(limit, y + h + radius)):
                if (u, v) not in blocked and not unavailable(f, u, v):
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
            if (i, j) not in blocked and not unavailable(f, i, j)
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


def _bridge(a, b, reach, steps, blocked, bounds, survey=None):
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
            if survey and survey.blocked(x, y):
                continue
            best[q] = hops + 1
            parent[q] = p
            distance = hypot(b[0] - x, b[1] - y)
            heappush(queue, (hops + 1 + ceil(distance / reach), distance, hops + 1, q))
    raise ValueError(f"No medium pole bridge from {a} to {b}")


def power(f, *, generation=False, progress=None):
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
    load = electric_load(f)
    surface = f.tech.surfaces.get(f.terrain.get("surface", "nauvis"), {}).get("properties", {})
    peak = _kilo(f.tech.entities["solar-panel"].get("production", "60kW"))
    peak *= surface.get("solar-power", 100) / 100
    # Rehouse any panels displaced for access to a nested factory even
    # when no additional generation was requested by the parent.
    existing = Counter(e["name"] for e in f.entities)
    inherited = Counter(
        e["name"]
        for module in f.macros
        for e in module["entities"]
        if e["name"] in ("solar-panel", "accumulator")
    )
    if generation or inherited - existing:
        _solar(
            f,
            sites,
            load if generation else 0,
            peak,
            existing,
            progress,
            cycle=surface.get("day-night-cycle", 25200),
            minimum=inherited,
        )
        blocked.update(f.occupied)
        if progress:
            progress("stage", "Connecting the solar field and factory to one copper grid")
    limit = floor(reach)
    steps = [
        (u, v)
        for u in range(-limit, limit + 1)
        for v in range(-limit, limit + 1)
        if 0 < u * u + v * v <= reach**2
    ]
    xs, ys = zip(*sites, strict=True)
    edge = f.terrain["radius"]
    bounds = (
        max(-edge, min(xs) - limit),
        max(-edge, min(ys) - limit),
        min(edge - 1, max(xs) + limit),
        min(edge - 1, max(ys) + limit),
    )
    relays = set()
    for a, b, d2 in _tree(sites):
        if d2 > reach**2:
            relays.update(
                _bridge(a, b, reach, steps, blocked, bounds, getattr(f, "coverage", None))
            )
    sites.update(relays)
    f.group = "power"
    ids.update({p: f.place(POLE, *p) for p in sorted(sites - ids.keys())})
    # Neighboring bridges can share connections. Recompute the tree on the
    # actual poles so the copper circuit contains exactly one spanning tree.
    f.wires = [(ids[a], ids[b]) for a, b, _ in _tree(sites)]
    counts = Counter(e["name"] for e in f.entities)
    buffer = _kilo(f.tech.entities["accumulator"]["energy_source"]["buffer_capacity"])
    report = dict(
        poles=len(ids),
        panels=counts["solar-panel"],
        accumulators=counts["accumulator"],
        loadKW=round(load, 2),
        peakKW=round(peak * counts["solar-panel"], 2),
        averageKW=round(0.7 * peak * counts["solar-panel"], 2),
        storageMJ=round(buffer * counts["accumulator"] / 1000, 2),
    )
    if generation:
        f.power = None
        return report
    # The 2×2 scenario-only generator needs just one covered tile. In
    # a dense module a short temporary connection can power it from outside
    # the block, without changing the copper network or the blueprint.
    for x, y in ids:
        for i in range(x - radius - 1, x + radius + 1):
            for j in range(y - radius - 1, y + radius + 1):
                if f.free(i, j, 2, 2):
                    f.power = (i + 1, j + 1)
                    return report
    for dx, dy in sorted(steps, key=lambda p: p[0] ** 2 + p[1] ** 2):
        for (x, y), index in ids.items():
            u, v = x + dx, y + dy
            if not f.free(u, v):
                continue
            for a, b in ((1, 0), (-2, 0), (0, 1), (0, -2)):
                if f.free(u + a, v + b, 2, 2):
                    f.power = (u + a + 1, v + b + 1)
                    f.test_pole = (u, v, index)
                    return report
    raise ValueError("No clear site within a temporary pole span of the factory")
