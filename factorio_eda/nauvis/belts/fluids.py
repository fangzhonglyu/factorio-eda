"""Shared headers for adjacent belt-fed chemical rows on surveyed terrain."""

from collections import defaultdict
from heapq import heappop, heappush
from itertools import permutations
from math import ceil, floor

import networkx as nx

from ..policy import speed_bonus, speed_module
from .plan import MARGIN, items, speed
from .sites import STEPS

# Materials crossing the boundary between the facing process banks and consumers.
# Heavy oil instead runs directly from the refineries to the opposing intakes.
TRUNKS = ("light-oil", "water", "petroleum-gas", "lubricant", "sulfuric-acid")
TRUNK_OFFSETS = {name: 2 * (len(TRUNKS) - i) for i, name in enumerate(TRUNKS)}


def header_clearance(f):
    """West of the rows, reserve active pipes and a gap against foreign inlets."""
    if "advanced-oil-processing" in f.cycles:
        # The crude intake crosses the full spine, with room for its approach.
        return max(TRUNK_OFFSETS.values()) + 3
    # A battery or electric engine row still needs its header when the factory
    # imports all its fluids. Only reserve columns that plumb() will actually use.
    return max(
        (
            TRUNK_OFFSETS[p["name"]] + 1
            for recipe in f.cycles
            for field in ("ingredients", "results")
            for p in f.tech.recipes[recipe][field]
            if p["type"] == "fluid" and p["name"] in TRUNK_OFFSETS
        ),
        default=0,
    )


def _ports(f, recipe, machine_name=None):
    machine = f.tech.entities[machine_name or f.types[recipe]]
    r = f.tech.recipes[recipe]
    for role, field in (("input", "ingredients"), ("output", "results")):
        ports = [p for p in machine["fluid_boxes"] if p["production_type"] == role]
        fluids = [p["name"] for p in r[field] if p["type"] == "fluid"]
        for i, material in enumerate(fluids):
            p = ports[i]["pipe_connections"][0]
            x, y = p["position"]
            yield material, x, y + (-1 if p["direction"] == 0 else 1), i


def _pipe(f, x, y, fluid, turn=None):
    f.place("pipe" if turn is None else "pipe-to-ground", x, y, turn or 0, fluid=fluid)


def _drop(f, x, start, end, fluid):
    """Connect a port tile to a shared header, tunneling beneath intervening lanes."""
    if start == end:
        return
    step = 1 if end > start else -1
    if abs(end - start) < 3:
        for y in range(start, end, step):
            _pipe(f, x, y, fluid)
    else:
        _pipe(f, x, start, fluid, 0 if step > 0 else 2)
        _pipe(f, x, end - step, fluid, 2 if step > 0 else 0)


def _mixed(f, solid_rows):
    taps = defaultdict(list)
    for key, cy, centers in solid_rows:
        f.group = key
        for material, dx, dy, i in _ports(f, key):
            if dy > 0:
                depth = 2
            elif items(f, key):
                # Drop through one or two inbound item belts.
                depth = -5 if items(f, key, "results") else -6
            else:
                depth = -(3 + 2 * i)
            for x in centers:
                _drop(f, x + dx, cy + dy, cy + depth, material)
                taps[cy + depth, material].append(x + dx)
    return taps


def process_load(f, key):
    """Size the two-module refinery/cracking row for the selected speed tier."""
    slots = 2 if key not in f.loadouts and speed_module(f) else 0
    return ceil(MARGIN * f.cycles[key] / speed(f, key, slots)), slots


def _face(f, edge, inset=False):
    """Fit a continuous bank of cracking plants to the opposing refinery ports.

    The four shared headers from north to south are gas, heavy, light, water.
    The heavy-oil return can conflict with a refinery light-oil drop at the
    same x. Shift or permute the recipe runs until their endpoints are disjoint.
    """
    pure = [k for k in f.count if f.fluid(k) and not items(f, k) and not items(f, k, "results")]
    for k in pure:
        f.count[k], _ = process_load(f, k)
    (ref,) = [k for k in pure if f.types[k] == "oil-refinery"]
    crack = [k for k in pure if k != ref]
    step = 1 if inset else -1
    # Break long refinery walls with through passages. Header pipes cross
    # under each opening and the cracking plants use the same gaps.
    count = f.count[ref]
    spaced = inset and count > 7
    f.passages = [edge + 29 * i + 25 for i in range((count - 1) // 5)] if spaced else []
    refs = [
        (ref, edge + step * (2 + 5 * i + (4 * (i // 5) if spaced else 0))) for i in range(count)
    ]
    blocked = {
        x - dx for _, x in refs for material, dx, dy, _ in _ports(f, ref) if material == "light-oil"
    }
    # Favor short return headers for small runs, while leaving full plant rows intact.
    for shift in range(0 if spaced else 5):
        for order in permutations(sorted(crack, key=lambda k: f.count[k])):
            recipes = [k for k in order for _ in range(f.count[k])]
            plants = [(k, edge + step * (1 + shift + 3 * i)) for i, k in enumerate(recipes)]
            if not any(
                x + dx in blocked
                for k, x in plants
                for m, dx, _, _ in _ports(f, k)
                if m == "heavy-oil"
            ):
                return refs, plants
    # Long cracking rows inevitably hit a refinery port at the 3:5 pitch.
    # Shift only the affected plant and the following suffix by one tile.
    plants = []
    x = edge + step
    for k in sorted(crack):
        for _ in range(f.count[k]):
            while any(gap - 1 <= x <= gap + 4 for gap in f.passages) or any(
                x + dx in blocked for m, dx, _, _ in _ports(f, k) if m == "heavy-oil"
            ):
                x += step
            plants.append((k, x))
            x += 3 * step
    return refs, plants


def refinery_width(f):
    refs, plants = _face(f, 0, True)
    return max([x + 3 for _, x in refs] + [x + 2 for _, x in plants])


def _process(f, edge, refinery_y, mixed, water_y, inset):
    refs, plants = _face(f, edge, inset)
    # Refineries turn south. Their products and the cracking inputs tap either side
    # of the same pipe. Returning products rejoin the common trunks.
    north = {"crude-oil": -6, "water": -4, "petroleum-gas": 4, "heavy-oil": 6, "light-oil": 8}
    south = {"water": 10, "heavy-oil": 6, "light-oil": 8}
    returns = {"petroleum-gas": 16, "light-oil": 18, "lubricant": 20}
    levels = set(north.values()) | set(south.values()) | set(returns.values())
    taken = {y for y, _ in mixed}
    choices = (
        (refinery_y,)
        if inset
        else sorted(range(-180, water_y - 21), key=lambda y: abs(y - refinery_y))
    )
    cy = next(
        (y for y in choices if not taken.intersection(y + h for h in levels)),
        None,
    )
    if cy is None:
        raise ValueError("No refinery placement clear of mixed headers")
    taps = defaultdict(list)
    # A pipe header adjacent to a different header joins the two fluids.
    # Keep one empty tile at the external refinery seam if a mixed row
    # ends there, staying within the reserved refinery band.
    if f.external_refinery and cy - 7 in taken:
        cy += 1
    for bank, y, d in ((refs, cy, 2), (plants, cy + 13, 0)):
        for k, x in bank:
            f.group = k
            f.place(f.types[k], x, y, d, recipe=k, modules=process_load(f, k)[1])
            for material, dx, dy, _ in _ports(f, k):
                if d == 2:
                    dx, dy = -dx, -dy
                    line = north[material]
                else:
                    line = (south if dy < 0 else returns)[material]
                _drop(f, x + dx, y + dy, cy + line, material)
                taps[cy + line, material].append(x + dx)
    return taps


def _header_line(f, xs, y, fluid):
    mouths = {}
    for x in f.passages:
        if x in xs and x + 3 in xs:
            mouths.update({x: 3, x + 1: None, x + 2: None, x + 3: 1})
    for x in xs:
        if mouths.get(x, 0) is not None:
            _pipe(f, x, y, fluid, mouths.get(x))


def _headers(f, columns, mixed, pure, inset):
    joins = defaultdict(list)
    for entries, step in ((mixed, -1), (pure, -1 if inset else 1)):
        for (y, m), xs in entries.items():
            f.group = m
            start = min(xs) if step == 1 else max(xs)
            if m not in columns:
                _header_line(f, range(min(xs), max(xs) + 1), y, m)
                continue
            stop = columns[m]
            joins[m].append(y)
            edge = min(columns.values()) if step == 1 else max(columns.values())
            if stop == edge:
                _header_line(f, range(start, stop, step), y, m)
            else:
                _header_line(f, range(start, edge - step, step), y, m)
                _pipe(f, edge - step, y, m, 3 if step == 1 else 1)
                _pipe(f, stop - step, y, m, 1 if step == 1 else 3)
    return joins


def _pipe_path(f, start, goal, keepout, forbidden):
    """Find a land route to a header, avoiding machines, pins and foreign fluids."""
    r = f.terrain["radius"]
    tx, ty = goal
    if getattr(f, "coverage", None) and not f.coverage.connected(start, goal):
        return
    if goal in forbidden or goal in keepout or not f.free(*goal):
        return
    if start in keepout or start in forbidden or not f.free(*start):
        return
    costs = {start: 0}
    queue = [(0, 0, start, None)]
    parent = {start: None}
    while queue:
        _, cost, p, heading = heappop(queue)
        if cost != costs[p]:
            continue
        if p == goal:
            result = []
            while p is not None:
                result.append(p)
                p = parent[p]
            return result
        x, y = p
        for d, (dx, dy) in enumerate(STEPS):
            u, v = x + dx, y + dy
            q = u, v
            if not (-r <= u < r and -r <= v < r):
                continue
            alt = cost + 10 + 4 * (heading is not None and d != heading)
            if costs.get(q, alt + 1) <= alt or q in forbidden or q in keepout or not f.free(u, v):
                continue
            parent[q] = p
            costs[q] = alt
            heappush(queue, (alt + 11 * (abs(u - tx) + abs(v - ty)), alt, q, d))


def _keepout(f, fluid):
    return {
        (floor(e["x"]) + dx, floor(e["y"]) + dy)
        for e in f.entities
        if "fluid" in e and e["fluid"] != fluid
        for dx, dy in STEPS
    }


# Leave clearance for the fluid boxes at both ends of a 320-tile segment.
MAX_EXTENT = 310


def _span(points):
    xs, ys = zip(*points, strict=True)
    return max(max(xs) - min(xs), max(ys) - min(ys))


def _relays(network, root, header, sources, *, reserve=None):
    """Split long gathering lines at straight, unbranched pairs, pumping toward the header."""
    if _span(network | header) <= MAX_EXTENT:
        return []
    graph = nx.Graph()
    graph.add_nodes_from(network)
    for x, y in sorted(network):
        for adjacent in ((x + 1, y), (x, y + 1)):
            if adjacent in network:
                graph.add_edge((x, y), adjacent)
    pending = [(graph, root, header)]
    pumps = []
    while pending:
        g, end, extra = pending.pop()
        if _span(set(g) | extra) <= MAX_EXTENT:
            continue
        # A bridge ensures the two segments cannot bypass the pump.
        distance = nx.single_source_shortest_path_length(g, end)
        longest = max(distance.values())
        candidates = []
        for a, b in nx.bridges(g):
            if distance[a] > distance[b]:
                a, b = b, a
            if a == end or a in sources or b in sources or g.degree[a] != 2 or g.degree[b] != 2:
                continue
            dx, dy = a[0] - b[0], a[1] - b[1]
            if (a[0] + dx, a[1] + dy) not in g[a] or (b[0] - dx, b[1] - dy) not in g[b]:
                continue
            candidates.append((abs(2 * distance[a] - longest), a, b))
        for _, a, b in sorted(candidates):
            if reserve is None or reserve(a, b):
                break
        else:
            raise ValueError("No clear straight span fits the required parallel relay pumps")
        dx, dy = a[0] - b[0], a[1] - b[1]
        g.remove_nodes_from([a, b])
        downstream = nx.node_connected_component(g, end)
        inlet = b[0] - dx, b[1] - dy
        upstream = nx.node_connected_component(g, inlet)
        pending.append((g.subgraph(downstream).copy(), end, extra))
        pending.append((g.subgraph(upstream).copy(), inlet, set()))
        pumps.append((a, b, STEPS.index((dx, dy))))
    return pumps


def _relay_bank(f, network, root, header, sources, keepout, required):
    """Expand each pressure break into adjacent parallel pumps with shared manifolds."""
    per_pump = 3600 * f.tech.entities["pump"]["pumping_speed"]
    count = ceil(required / per_pump)
    extra = set()
    stations = []
    unavailable = network | header | keepout
    radius = f.terrain["radius"]

    def reserve(a, b):
        dx, dy = a[0] - b[0], a[1] - b[1]
        d = STEPS.index((dx, dy))
        # Each lane consists of the downstream port, two pump tiles and
        # the upstream port. Keep the side rails off unrelated pipe runs.
        for left in sorted(range(count), key=lambda k: abs(2 * k - count + 1)):
            lanes = []
            ports = set()
            footprint = set()
            for i in range(-left, count - left):
                u, v = a[0] - dy * i, a[1] + dx * i
                lanes.append(((u, v), (u - dx, v - dy), d))
                if not i:
                    continue
                footprint.update(((u, v), (u - dx, v - dy)))
                ports.update(((u + dx, v + dy), (u - 2 * dx, v - 2 * dy)))
            if any(
                p in unavailable or not f.free(*p) or not all(-radius <= c < radius for c in p)
                for p in footprint | ports
            ):
                continue
            allowed = {(a[0] + dx, a[1] + dy), (b[0] - dx, b[1] - dy)}
            if any(
                (x + i, y + j) in unavailable and (x + i, y + j) not in allowed
                for x, y in ports
                for i, j in STEPS
            ):
                continue
            extra.update(ports)
            unavailable.update(ports | footprint)
            stations.extend(lanes)
            return True
        return False

    _relays(network, root=root, header=header, sources=sources, reserve=reserve)
    return stations, extra


def _gather(f, root, rates, forbidden, required, first):
    """Try a field without leaving rejected wells or pipe routes on the map."""
    network = {root}
    reserved = set()
    capacity = 0
    wells = []
    # An unreachable or blocked well cannot be counted toward extraction.
    remaining = dict(rates)
    while capacity < required and remaining:
        options = []
        for (x, y), rate in remaining.items():
            if not wells and (x, y) != first:
                continue
            port = (x + 1, y - 2)
            nearest = min(network, key=lambda p: abs(p[0] - port[0]) + abs(p[1] - port[1]))
            distance = abs(nearest[0] - port[0]) + abs(nearest[1] - port[1])
            options.append(
                (distance + 12 * (1 - min(1, rate / (required - capacity))), x, y, nearest)
            )
        for _, x, y, junction in sorted(options):
            rate = remaining.pop((x, y))
            footprint = {(x + i, y + j) for i in range(-1, 2) for j in range(-1, 2)}
            if not network.isdisjoint(footprint) or not reserved.isdisjoint(footprint):
                continue
            path = _pipe_path(f, (x + 1, y - 2), junction, footprint | reserved, forbidden)
            if not path:
                continue
            network.update(path)
            reserved.update(footprint)
            capacity += rate
            wells.append([rate, x, y, 0])
            break
        else:
            break
    effect = float(speed_bonus(f))
    slots = f.tech.entities["pumpjack"]["module_slots"]
    for well in sorted(wells, key=lambda w: -w[0]):
        if not effect or capacity >= required:
            break
        n = min(slots, ceil((required - capacity) / (effect * well[0])))
        well[3] = n
        capacity += n * effect * well[0]
        well[0] *= 1 + n * effect
    return capacity, wells, network


def discover_oil(f):
    """Find clear pumpjack footprints before committing to a refinery or pipe route."""
    proto = f.tech.resources["crude-oil"]
    pumpjack = f.tech.entities["pumpjack"]
    yield_row = proto["minable"]["results"][0]
    base = (
        60
        * pumpjack["mining_speed"]
        * yield_row.get("amount", yield_row.get("amount_min"))
        / proto["minable"]["mining_time"]
    )
    radius = f.terrain["radius"]
    wells = [
        [x, y, base * amount / proto["normal"]]
        for (x, y), amount in f.resources.get("crude-oil", {}).items()
        if -radius + 1 <= x < radius - 1
        and -radius + 2 <= y < radius - 1
        and f.free(x - 1, y - 2, 3, 4)
    ]
    boost = 1 + pumpjack["module_slots"] * float(speed_bonus(f))
    return dict(
        wells=wells,
        required=float(f.raw["crude-oil"]) * 1.18,
        capacity=sum(rate for _, _, rate in wells) * boost,
    )


def _oil(f, target):
    """Price both refinery ends against whole fields, including boosted well capacity."""
    f.group = "crude-oil"
    survey = getattr(f, "extraction", {}).get("oil") or discover_oil(f)
    required = float(f.raw["crude-oil"]) * 1.18
    tx, ty = target
    header = {
        (floor(e["x"]), floor(e["y"]))
        for e in f.entities
        if e.get("fluid") == "crude-oil" and not e.get("terminal")
    }
    roots = [(tx - 1, ty), (max(x for x, y in header if y == ty) + 1, ty)]
    if "crude-oil" in f.fluid_outputs:
        # The output's pump inlet belongs to the refinery-side segment.
        x, y = f.outlets["crude-oil"]
        header.add((x - 3, y))
    forbidden = _keepout(f, "crude-oil")
    radius = f.terrain["radius"]
    available = f.resources.get("crude-oil", {})
    rates = {
        (x, y): rate
        for x, y, rate in survey["wells"]
        if (x, y) in available and f.free(x - 1, y - 2, 3, 4)
    }
    boost = 1 + f.tech.entities["pumpjack"]["module_slots"] * float(speed_bonus(f))
    total = sum(rates.values()) * boost
    if total < required:
        raise ValueError(
            f"Clear wells in the {radius}-tile map provide at most {total:,.0f} of {required:,.0f} crude/min including reserve"
        )
    options = []
    for root in roots:
        if root in forbidden or not f.free(*root):
            continue
        for (x, y), rate in rates.items():
            # Prefer a field that can cover the load without a second long trunk.
            nearby = {p: v for p, v in rates.items() if max(abs(p[0] - x), abs(p[1] - y)) <= 64}
            price = abs(root[0] - x - 1) + abs(root[1] - y + 2) + 12 * (1 - min(1, rate / required))
            if sum(nearby.values()) * boost >= required:
                options.append((0, price, root, (x, y), nearby))
            if len(nearby) < len(rates):
                options.append((1, price, root, (x, y), rates))
    best = 0
    failure = ""
    for _, _, root, first, field in sorted(options):
        capacity, wells, network = _gather(f, root, field, forbidden, required, first)
        best = max(best, capacity)
        if capacity < required:
            continue
        try:
            reserved = {
                (x + i, y + j) for _, x, y, _ in wells for i in range(-1, 2) for j in range(-1, 2)
            }
            relays, ports = _relay_bank(
                f,
                network,
                root,
                header,
                {(x + 1, y - 2) for _, x, y, _ in wells},
                forbidden | reserved,
                required,
            )
        except ValueError as err:
            failure = str(err)
            continue
        network.update(ports)
        for rate, x, y, n in wells:
            f.place("pumpjack", x, y, **({"modules": n} if n else {}))
            f.discovery.append(dict(key="crude-oil", x=x, y=y, capacity=rate))
        for a, b, direction in relays:
            network.difference_update((a, b))
            f.place("pump", max(a[0], b[0]), max(a[1], b[1]), direction, fluid="crude-oil")
        for x, y in sorted(network):
            _pipe(f, x, y, "crude-oil")
        return
    raise ValueError(
        failure
        or f"Connected {best:,.0f} of {required:,.0f} crude/min including reserve. Clear wells have {total:,.0f}/min before routing."
    )


def _water(f, target):
    """Test all shoreline normals with the intake on water and discharge on land."""
    f.group = "water"
    tx, ty = target
    water = set(map(tuple, f.terrain["water"]))
    options = []
    for x, y in water:
        if getattr(f, "coverage", None) and f.coverage.blocked(x, y):
            continue
        for d, (dx, dy) in enumerate(STEPS):
            sx, sy = x - dx, y - dy
            if (sx, sy) in water or not f.free(sx, sy) or not f.free(sx - dx, sy - dy):
                continue
            distance = abs(sx - dx - tx) + abs(sy - dy - ty)
            if max(abs(sx - tx), abs(sy - ty)) <= 300:
                options.append((distance, sx, sy, d))
    forbidden = _keepout(f, "water")
    capacity = 3600 * f.tech.entities["offshore-pump"]["pumping_speed"]
    needed = ceil(f.raw["water"] / capacity)
    network = {target}
    intakes = []
    for _, x, y, d in sorted(options):
        # Offshore pumps extend sideways beyond their land tile.
        if any(max(abs(x - u), abs(y - v)) < 2 for u, v in intakes):
            continue
        if (x, y) in network or not f.free(x, y):
            continue
        dx, dy = STEPS[d]
        junction = min(network, key=lambda p: (abs(x - dx - p[0]) + abs(y - dy - p[1]), p))
        path = _pipe_path(f, (x - dx, y - dy), junction, {(x, y)}, forbidden)
        if path:
            f.place("offshore-pump", x, y, d)
            intakes.append((x, y))
            network.update(path)
            f.discovery.append(dict(key="water", x=x, y=y, direction=d, capacity=capacity))
            needed -= 1
            if not needed:
                for a, b in sorted(network):
                    _pipe(f, a, b, "water")
                return
    raise ValueError(f"Need {needed} more reachable shoreline intakes")


def plumb(f, solid_rows, *, west=-134, refinery_y=-58, water_y=-6, inset=False):
    """Connect eastward wet rows to a common spine ending at west-2.

    At 60 SPM the inset refinery and cracking bank shares the east face
    with the mixed rows. It occupies 35×27 at (west, refinery_y-6).
    """
    columns = {m: west - offset for m, offset in TRUNK_OFFSETS.items()}
    mixed = _mixed(f, solid_rows)
    edge = west if inset else min(columns.values()) - 2
    f.passages = []
    refinery = "advanced-oil-processing" in f.cycles
    pure = _process(f, edge, refinery_y, mixed, water_y, inset) if refinery else {}
    joins = _headers(f, columns, mixed, pure, inset)
    if refinery:
        (crude,) = [(min(xs), y) for (y, m), xs in pure.items() if m == "crude-oil"]
    if refinery and inset:
        # Cross the entire spine in one underground pair. Keep the surface
        # connection to the first refinery clear of all vertical trunks.
        f.group = "crude-oil"
        tx, ty = crude
        left, right = min(columns.values()) - 1, max(columns.values()) + 1
        _pipe(f, left, ty, "crude-oil", 3)
        _pipe(f, right, ty, "crude-oil", 1)
        for x in range(right + 1, tx):
            _pipe(f, x, ty, "crude-oil")
        crude = left, ty
    if "water" in f.raw:
        joins["water"].append(water_y)
    for m, ys in joins.items():
        f.group = m
        for y in range(min(ys), max(ys) + 1):
            _pipe(f, columns[m], y, m)
    intake = (columns["water"], water_y + 1)
    if "water" in f.raw and f.external_refinery:
        _water(f, intake)
    if refinery and "crude-oil" in f.raw:
        _oil(f, crude)
    if "water" in f.raw and not f.external_refinery:
        _water(f, intake)

    connect_inputs(f)


def connect_inputs(f):
    # A pipe input is part of the real header. It never triggers a second
    # survey, a pumpjack or an implicit pump on the source side.
    from .outlets import _join, _taps

    contacts = defaultdict(list)
    for m in f.macros:
        for key, (x, y) in m["inlets"].items():
            if key in f.tech.fluids:
                contacts[key].append((x - 1, y))
    # Fixed pipe networks may not substitute for a source on the parent.
    # Connect each exposed inlet to the same parent distribution network.
    internal = {
        (floor(e["x"]), floor(e["y"])) for e in f.entities if e.get("macro") and e.get("fluid")
    }
    # Stamp standalone fluid supplies before growing any routes. Otherwise a
    # run to the first fixed module can consume the next fluid's only inlet.
    for key in contacts:
        if key in f.inlets and not (_taps(f, key)[0] - internal):
            f.group = "fluid-input"
            _pipe(f, *f.inlets[key], key)
    for key in dict.fromkeys([*(k for k in f.inlets if k in f.tech.fluids), *contacts]):
        f.group = "fluid-input"
        if key in f.inlets:
            x, y = f.inlets[key]
            sources, forbidden, buried, reach = _taps(f, key)
            sources -= internal
            if sources:
                _join(f, key, (x, y), sources, forbidden, buried, reach)
            else:
                raise ValueError(f"No consuming header for {key}")
            terminal = next(
                e for e in reversed(f.entities) if e["x"] == x + 0.5 and e["y"] == y + 0.5
            )
            terminal["inlet"] = True
        for point in contacts[key]:
            sources, forbidden, buried, reach = _taps(f, key)
            sources -= internal
            if not sources:
                raise ValueError(f"Supply {key} as an input for this module")
            _join(f, key, point, sources, forbidden, buried, reach)
