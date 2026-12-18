"""Compact Vulcanus rows, connected by the shared belt router and pole placer."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
from math import ceil, dist, floor, sqrt

from ..equipment import ASSEMBLERS, fixed_equipment
from ..nauvis.belts.path import STEPS, Net, route
from ..nauvis.belts.power import power
from ..nauvis.belts.routes import belt
from ..nauvis.blueprint import meter_circuit
from ..nauvis.plan import Factory
from ..optimization import footprint
from . import pipes
from .layout import finish


@dataclass(frozen=True)
class Row:
    step: dict
    radius: int
    count: int
    # (item, outward direction, arm length, is a source)
    arms: tuple
    level: int = 0

    @property
    def width(self):
        return self.count * (2 * self.radius + 1) + 2 * max(0, len(self.arms) - 4)

    def depth(self, side):
        reach = max((n + 1 for _, d, n, _ in self.arms if d == side), default=0)
        return self.radius + reach


def _rows(tech, steps, width, order):
    # Keep processes sharing a lava or acid header together. Put consumers
    # north of their producers so molten metal need not make a round trip.
    groups = defaultdict(list)
    for step in reversed(steps):
        inputs = [k for k in step["inputs"] if k in tech.fluids]
        groups[tuple(sorted(inputs))].append(step)
    producers = {k: s for s in steps for k in s["outputs"] if k in tech.fluids}

    def depth(fluids):
        return max((1 + depth(producers[k]["inputs"]) for k in fluids if k in producers), default=0)

    if order in (1, 3):
        groups = dict(sorted(groups.items(), key=lambda pair: -depth(pair[0])))
    elif order == 2:
        groups = dict(sorted(groups.items(), key=lambda pair: any(k in producers for k in pair[0])))
    for group in groups.values():
        for step in group:
            radius = footprint(tech, step["machine"], 0)[0] // 2
            arms = []
            items = [k for k in step["inputs"] if k in tech.items]
            products = [k for k in step["outputs"] if k in tech.items]
            if products:
                arms.append((products[0], 0, 1, True))
            slots = [(2, 1), (0, 2 if products else 1), (2, 2), (3, 1), (1, 1)]
            for k, (d, n) in zip(
                sorted(items, key=step["inputs"].get, reverse=True), slots, strict=False
            ):
                arms.append((k, d, n, False))
            capacity = 1 if len(arms) > 4 else max(1, width // (2 * radius + 1))
            count = step["count"]
            while count:
                n = min(count, capacity)
                yield Row(step, radius, n, tuple(arms), depth(step["inputs"]))
                count -= n


def _pack(tech, steps, width, gap, order=0):
    banks = []
    size = 0
    for row in _rows(tech, steps, width, order):
        if (
            not banks
            or size + gap + row.width > width
            or (order == 3 and row.level != banks[-1][-1][1].level)
        ):
            banks.append([])
            size = 0
        if size:
            size += gap
        banks[-1].append((size, row))
        size += row.width

    # Each gap carries the union of fluid outputs from the next bank and
    # inputs to this one. Cross solid conveyor belts under the ground.
    packed, levels = [], {}
    previous, south, center = None, set(), -1
    for bank in [*banks, []]:
        north = {k for _, r in bank for k in r.step["outputs"] if k in tech.fluids}
        fluids = sorted(south | north)
        y = center
        if previous is not None:
            y += max(r.depth(2) for _, r in previous)
            if south:
                y = max(y, center + max(r.radius for _, r in previous) + 2)
        channels = {k: y + 2 + i * 2 for i, k in enumerate(fluids)}
        for k in south:
            levels[center, 1, k] = channels[k]
        if not bank:
            break
        y += 2 * len(fluids) + 1
        depth = max(r.depth(0) for _, r in bank)
        if north:
            depth = max(depth, max(r.radius for _, r in bank) + 3)
        center = y + depth
        for k in north:
            levels[center, -1, k] = channels[k]
        packed.extend((x, center, r) for x, r in bank)
        south = {k for _, r in bank for k in r.step["inputs"] if k in tech.fluids}
        previous = bank
    return packed, levels


@dataclass(frozen=True)
class Segment:
    """An uninterrupted run beneath a row of inserters."""

    x: int
    y: int
    dx: int
    dy: int
    axis: int  # 0=vertical, 1=horizontal
    source: bool
    external: bool = False

    def pins(self, d):
        sign = 1 if d == self.axis else -1
        first = (self.x, self.y) if sign == 1 else (self.x + self.dx, self.y + self.dy)
        last = (self.x + self.dx, self.y + self.dy) if sign == 1 else (self.x, self.y)
        # Horizontal segments grow east, vertical segments grow south.
        if self.axis == 0:
            first, last = last, first
        a, b = STEPS[d]
        return (*first, d), (first[0] - a, first[1] - b, d), (last[0] + a, last[1] + b, d)


def _cells(f, packed, segments):
    for left, y, row in packed:
        r, step = row.radius, row.step
        f.group = step["recipe"]
        x = left + (2 if len(row.arms) > 4 else 0) + r
        width = 2 * r + 1
        name = step["machine"]
        rot = 2 if name in ("chemical-plant", *ASSEMBLERS) else 0
        for j in range(row.count):
            f.place(name, x + j * width, y, rot, recipe=f.group, **fixed_equipment(step))
        sockets = {(i, j) for _, _, i, j in pipes._contacts(f.tech, f.entities[-row.count])}
        for key, d, n, source in row.arms:
            dx, dy = STEPS[d]
            # Offset the arm if the center tile belongs to a fluid socket.
            ax, ay = x + dx * (r + 1), y + dy * (r + 1)
            for offset in (0, 1, -1, 2, -2):
                a, b = ax + offset * dy, ay + offset * dx
                if (a, b) not in sockets:
                    break
            sockets.add((a, b))
            arm = "bulk-inserter" if n == 1 else "long-handed-inserter"
            for j in range(row.count):
                f.place(arm, a + j * width, b, (d + 2) % 4 if source else d, item=key)
            segments[key].append(
                Segment(a + n * dx, b + n * dy, width * (row.count - 1), 0, 1 - d % 2, source)
            )


def _pad_site(tech, packed):
    """Use the end of a short row for the pad when there is room to unload."""
    diameter = footprint(tech, "cargo-landing-pad", 0)[0]
    ends = defaultdict(int)
    for x, y, row in packed:
        ends[y] = max(ends[y], x + row.width)
    width = max(ends.values())
    for y, end in ends.items():
        if width - end >= diameter + 5:
            return end + 5 + diameter // 2, y


def _pad(f, result, segments, site):
    if not result["imports"]:
        return
    right = max(x for x, _ in f.occupied)
    bottom = max(y for _, y in f.occupied)
    x, y = site or (max(4, right // 2), bottom + 9)
    # Like rail entities, the pad snaps to the 2×2 construction grid
    # during blueprint import. Its unloading arms must follow that grid.
    x, y = x + x % 2, y + y % 2
    f.group = "imports"
    f.place("cargo-landing-pad", x, y)
    # Filtered arms prevent one delivery from entering another item's belt.
    sites = [
        *((x + i, y - 5, 2) for i in range(-4, 4)),
        *((x + 4, y + i, 3) for i in range(-4, 4)),
        *((x - 5, y + i, 1) for i in range(-4, 4)),
        *((x + i, y + 4, 0) for i in range(-4, 4)),
    ]
    if site:
        sites = sites[16:24]
    for k in sorted(result["imports"], key=lambda k: segments[k][0].x):
        if not sites:
            raise ValueError("Not enough unloading positions on the landing pad")
        a, b, d = sites.pop(0)
        dx, dy = STEPS[d]
        f.place("bulk-inserter", a, b, d, item=k, use_filters=True, filters=[dict(index=1, name=k)])
        segments[k].insert(0, Segment(a - dx, b - dy, 0, 0, d % 2, True, True))


def _connect(f, result, segments, ports):
    """Thread each item through producers, then consumers, then any export."""
    nets = []
    supplies, outputs = [], []
    edge = max(x for x, _ in f.occupied) + 3
    occupied = set()

    def endpoint(key, y, d, ports):
        while y in occupied:
            y += 1
        occupied.add(y)
        ports.append(dict(name=key, x=edge + 0.5, y=y + 0.5))
        return edge, y, d

    for k, runs in segments.items():
        runs.sort(key=lambda r: (not r.external, not r.source, r.y, r.x))
        start = endpoint(k, runs[0].y, 3, supplies) if k in result["local"] else None
        sink = k in result["targets"] or k in result["surplus"]
        end = endpoint(k, runs[-1].y, 1, outputs) if sink else None
        # Two orientations per segment. Dynamic programming minimizes the
        # total length of the links, including the edge connections.
        options = [(0, start, [])]
        for r in runs:
            choices = []
            for d in (r.axis, r.axis + 2):
                first, entry, exit = r.pins(d)
                cost, _, dirs = min(
                    (
                        (cost + (dist(p[:2], entry[:2]) if p else 0), p, dirs)
                        for cost, p, dirs in options
                    ),
                    key=lambda opt: opt[0],
                )
                choices.append((cost, exit, [*dirs, d]))
            options = choices
        _, _, dirs = min(
            options, key=lambda opt: opt[0] + (dist(opt[1][:2], end[:2]) if end else 0)
        )
        p = start
        for r, d in zip(runs, dirs, strict=True):
            (x, y, _), entry, exit = r.pins(d)
            f.group = k
            dx, dy = STEPS[d]
            for i in range(r.dx + r.dy + 1):
                belt(f, x + i * dx, y + i * dy, d, k)
            if p:
                nets.append(
                    Net(k, p, entry, flexible_start=True, tunnel_start=p != start, tunnel_end=True)
                )
            p = exit
        if end:
            nets.append(Net(k, p, end, flexible_start=True, tunnel_start=True))
    # Keep the external connection tiles accessible. The belt router and
    # the power pass both honor these side boundaries, including relays.
    left = min((floor(p["x"]) for p in ports), default=None)
    limits = ([(left, -1)] if left is not None else []) + ([(edge, 1)] if occupied else [])
    ys = [y for _, y in f.occupied] + list(occupied)
    f.blocked.update(
        (x + sign * i, y)
        for x, sign in limits
        for i in range(1, 13)
        for y in range(min(ys) - 20, max(ys) + 21)
    )
    # Paths are emitted contiguously before the poles. Keep just their
    # lengths so refinement can lift them without touching any cell belts.
    walks = route(f, nets, margin=8, retries=8)
    result["routeLengths"] = list(map(len, walks))
    return supplies, outputs


def _limit_buffers(entities, steps, wires, exports):
    """Keep fast casters from filling a long belt ahead of slower consumers.

    A single producer can read the whole belt it drops onto. Avoid using
    this on a shared belt: items waiting at the last pickup would block a
    first pickup that still needs material.
    """
    consumers = Counter(k for s in steps for k in s["inputs"] for _ in range(s["count"]))
    limits = {
        k: max(2, ceil(rate / 3))  # twenty seconds of intermediate inventory
        for s in steps
        if s["count"] == 1 and s["utilization"] < 0.5 and len(s["outputs"]) == 1
        for k, rate in s["outputs"].items()
        if consumers[k] == 1 and k not in exports
    }
    if not limits:
        return
    positions = {(e["x"], e["y"]): i for i, e in enumerate(entities, 1)}
    producers = {s["recipe"]: s["outputs"] for s in steps}
    for i, arm in enumerate(entities, 1):
        if arm["name"] != "bulk-inserter":
            continue
        item = arm["item"]
        if item not in limits or item not in producers.get(arm["group"], {}):
            continue
        dx, dy = STEPS[arm["direction"] // 4]
        j = positions[arm["x"] - dx, arm["y"] - dy]
        arm["control_behavior"] = dict(
            circuit_enabled=True,
            circuit_condition=dict(
                first_signal=dict(name=item), constant=limits[item], comparator="<"
            ),
        )
        entities[j - 1]["control_behavior"] = dict(
            circuit_read_hand_contents=True,
            circuit_contents_read_mode=2,
        )
        wires.append([i, 1, j, 1])


def _meter_sites(f, arm, bounds):
    """Three combinators, preferably inside the existing routing envelope."""
    left, top, right, bottom = bounds
    px, py = arm["x"], arm["y"]
    for d, w, h, step in ((0, 3, 2, 1), (0, 1, 6, 2), (1, 6, 1, 2), (1, 2, 3, 1)):
        for x in range(floor(px) - 8, floor(px) + 8):
            for y in range(floor(py) - 8, floor(py) + 8):
                cells = tuple(
                    (x + (i * step if w > h else 0) + d, y + (0 if w > h else i * step) + 1 - d, d)
                    for i in range(3)
                )
                # Only the multiplier and accumulator connect to the arm.
                span = max(
                    (px - u - 0.5 * (1 - d)) ** 2 + (py - v - 0.5 * d) ** 2 for u, v, _ in cells[:2]
                )
                if span > 8**2 or not f.free(x, y, w, h):
                    continue
                growth = (
                    max(0, left - x)
                    + max(0, top - y)
                    + max(0, x + w - right)
                    + max(0, y + h - bottom)
                )
                yield growth, span, cells


def _reserve_exports(f, result, wires):
    """Limit internal pickup when full-speed consumption would starve an export.

    A belt gate at the final output still lets the whole delivery belt fill,
    including production which competes with an exported intermediate for
    common inputs. One metered ingredient per consumer regulates all its draws.
    """
    # If the producing row can serve all internal pickups even at their
    # physical maximum, throttling would only impede recovery from a stall.
    capacity, demand = Counter(), Counter(result["targets"])
    for step in result["steps"]:
        for item, rate in step["outputs"].items():
            capacity[item] += rate / step["utilization"]
        for item, rate in step["inputs"].items():
            demand[item] += rate / step["utilization"]
    at_risk = {
        item
        for item in result["targets"].keys() & f.tech.items.keys()
        if demand[item] > capacity[item] + 1e-8
    }
    rates = {}
    for step in result["steps"]:
        shared = step["inputs"].keys() & at_risk
        if not shared:
            continue
        # Limit the ingredient with the largest relative capacity deficit.
        item = max(shared, key=lambda k: (demand[k] / capacity[k], k))
        rate = Fraction(str(step["inputs"][item])) / step["count"]
        rates[step["recipe"], item] = rate.limit_denominator(1000)
    if not rates:
        return
    xs, ys = zip(*f.occupied, strict=True)
    bounds = min(xs), min(ys), max(xs) + 1, max(ys) + 1
    f.group = "meter"
    for i, arm in enumerate(f.entities.copy(), 1):
        if not arm["name"].endswith("-inserter"):
            continue
        rate = rates.get((arm["group"], arm["item"]))
        if not rate:
            continue
        site = min(_meter_sites(f, arm, bounds), default=None)
        if not site:
            raise ValueError(f"No space to reserve the {arm['item']} export")
        ids = [i]
        for j, cell in enumerate(site[-1]):
            name = "arithmetic-combinator" if j < 2 else "decider-combinator"
            ids.append(f.place(name, *cell))
        parts = [f.entities[k - 1] for k in ids]
        meter_circuit(
            parts, ids, wires, arm["item"], rate.numerator, rate.denominator, inserter=True
        )


def _attempt(tech, result, width, gap, order=0):
    blank = dict(radius=512, water=[], cliffs=[], nests=[], resources={})
    f = Factory(tech, blank, 1, targets=result["targets"], solution=({}, {}, {}, {}))
    segments = defaultdict(list)
    packed, levels = _pack(tech, result["steps"], width, gap, order)
    _cells(f, packed, segments)
    lines, ports = pipes.route(tech, f.entities, result["local"], result["targets"], levels=levels)
    for p in lines:
        f.group = p["fluid"]
        f.place(p["name"], floor(p["x"]), floor(p["y"]), p["direction"] // 4, fluid=p["fluid"])
    _pad(f, result, segments, _pad_site(tech, packed) if order == 3 else None)
    supplies, outputs = _connect(f, result, segments, ports)
    wires = []
    _reserve_exports(f, result, wires)
    result["power"] = power(f)
    wires.extend([a, 5, b, 5] for a, b in f.wires)
    _limit_buffers(f.entities, result["steps"], wires, result["targets"] | result["surplus"])
    finish(tech, result, f.occupied, f.entities, wires, ports, supplies, outputs)


def _candidates(tech, result, gap):
    """Rank unique placements by bounding area, shape and pipe trunk count."""
    steps = result["steps"]
    size = sum(s["count"] * footprint(tech, s["machine"], 0)[0] for s in steps)
    nominal = ceil(sqrt(size * 12))
    seen = set()
    scores = []
    for width in range(max(5, nominal // 2), 2 * nominal + 1):
        for order in (3, 1, 0, 2):
            packed, levels = _pack(tech, steps, width, gap, order)
            signature = tuple((x, y, row.step["recipe"], row.count) for x, y, row in packed)
            if signature in seen:
                continue
            seen.add(signature)
            headers = defaultdict(set)
            for (_, _, fluid), y in levels.items():
                headers[fluid].add(y)
            trunks = sum(len(v) > 1 for v in headers.values())
            extent = max(x + row.width for x, _, row in packed)
            height = max([*levels.values(), *(y + r.depth(2) for _, y, r in packed)]) + 1
            if result["imports"] and not (order == 3 and _pad_site(tech, packed)):
                extent = max(8, extent)
                height += 12
            span = extent + 4 + 3 * trunks
            cost = span * height + 8 * abs(span - height) + 50 * trunks
            scores.append((cost, width, order))
    for _, width, order in sorted(scores):
        yield width, gap, order


def build(tech, result):
    # Adjacent banks share headers when they can. Where the shortest
    # placements leave no legal belt path, open up the service aisles.
    for gap in (2, 1, 3, 5):
        for i, args in enumerate(_candidates(tech, result, gap)):
            if i == 6:
                break
            try:
                _attempt(tech, result, *args)
                return
            except ValueError as err:
                last = err
    raise last
