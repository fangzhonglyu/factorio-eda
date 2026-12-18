"""Bounded search over finite patches of a periodic machine layout.

Geometry and contact choices stay provisional until the entire patch has
been routed and powered. No recipe names or pre-routed cells are inputs.
"""

from collections import defaultdict
from dataclasses import dataclass, replace
from fractions import Fraction
from itertools import islice, product
from math import ceil

from ..database.geometry import bounds
from .physical import physical
from .search import Sketch, Tap, direct_sites, disjoint, edge, instantiate, shapes, step
from .transport import assign_lanes, streams


@dataclass
class Stats:
    proposed: int = 0
    routed: int = 0
    capped_batches: int = 0


def _sites(box, fixed, port, eq):
    """Contact alternatives for one material, including parallel hands."""
    for face in range(4):
        for reach, rate in ((1, eq.arm_rate), (2, eq.long_rate)):
            if not rate:
                continue
            n = ceil(port.rate / rate)
            for p in edge(box, face):
                x, y = step(p, (face + 2) % 4, reach)
                if (
                    box.x <= x < box.x + box.width
                    and box.y <= y < box.y + box.height
                    and p not in fixed
                    and step(p, face, reach) not in fixed
                ):
                    yield (
                        Tap(
                            port.owner,
                            port.side,
                            port.material,
                            Fraction(port.rate, n),
                            face,
                            p,
                            reach,
                        ),
                        n,
                    )


def _add(taps, sites, eq):
    """Keep different reach, sharing and separation choices at a face."""
    hands = defaultdict(list)
    for t in taps:
        hands[t.arm].append(t)
    pickups = {t.belt for t in taps}
    free = defaultdict(list)
    for tap, n in sites:
        if tap.belt in hands or tap.arm in pickups:
            continue
        other = hands.get(tap.arm)
        if not other:
            free[tap.face, tap.reach, n].append(tap)
        elif eq.shared_pickups and n == 1 and len(other) == 1:
            capacity = eq.arm_rate if tap.reach == 1 else eq.long_rate
            if tap.can_share(other[0], capacity):
                yield (*taps, tap)
    for (_, _, n), choices in free.items():
        if len(choices) < n:
            continue
        # Separated sites can escape on opposite ends of the same line.
        yield (*taps, *choices[:n])
        if len(choices) > n and taps:
            yield (*taps, *choices[-n:])


def _rank_contacts(taps):
    return (len({t.lane for t in taps}), len({t.arm for t in taps}), sum(t.reach for t in taps))


def _contacts(boxes, fixed, eq, beam):
    direct, ports, used = fixed
    demands = [(p, tuple(_sites(boxes[p.owner], used, p, eq))) for p in ports]
    if not demands or any(not choices for _, choices in demands):
        return
    states = [()]
    for _, choices in sorted(demands, key=lambda d: (len(d[1]), -d[0].rate, d[0].owner, d[0].side)):
        options = {}
        for state in states:
            for ts in _add(state, choices, eq):
                lane = ts[-1].lane
                group = [t for t in ts if t.lane == lane]
                if len(streams(group)) > 1 + eq.dual_lane or not assign_lanes(group, lane[0] + 1):
                    stops = sorted({t.belt[lane[0]] for t in group})
                    if not any(y - x >= 2 for x, y in zip(stops, stops[1:], strict=False)):
                        continue
                # Keep several escape geometries without spending the entire
                # beam on permutations of equivalent adjacent sites.
                signature = tuple((t.face, t.reach) for t in ts)
                shape = (
                    signature,
                    len({t.arm for t in ts}),
                    any(abs(t.arm[lane[0]] - ts[-1].arm[lane[0]]) > 1 for t in group),
                )
                options.setdefault(shape, ts)
        states = sorted(options.values(), key=_rank_contacts)[:beam]
        if not states:
            return
    for taps in states:
        yield Sketch(boxes, direct, taps)


@dataclass(frozen=True)
class Axis:
    """Alternating distances between origins along one axis."""

    first: int
    second: int
    reflect: bool
    changes: tuple[tuple[int, int], ...] = ()

    def offset(self, index):
        return (index // 2) * (self.first + self.second) + (index % 2) * self.first

    @property
    def pitch(self):
        return self.first if self.first == self.second else None


def _axis(taps, length, axis, eq):
    """Derive repeat gaps by aligning or separating neighboring contact planes."""
    plus, minus = (1, 3) if axis == 0 else (2, 0)
    depths = {
        i: t.belt[axis] - length + 1 if t.face == plus else -t.belt[axis]
        for i, t in enumerate(taps)
        if t.face in (plus, minus)
    }
    depths = {i: depth for i, depth in depths.items() if depth > 0}
    edges = []
    for face in (plus, minus):
        values = [d for i, d in depths.items() if taps[i].face == face]
        edges.append((min(values, default=0), max(values, default=0)))
    front, back = (b for _, b in edges)
    spacing = length + front + back
    yield Axis(spacing, spacing, False)
    if front and back:
        yield Axis(spacing - 1, spacing - 1, False)

    # Across a reflected seam, a belt a tiles beyond one machine and b
    # beyond the other is shared exactly when the gap is a + b - 1.
    gaps = [sorted({a + b - 1, 2 * b - 1, 2 * b}) if b else [0] for a, b in edges]
    for f, b in product(*gaps):
        if not depths:
            yield Axis(length, length, True)
            continue
        yield Axis(length + f, length + b, True)
        changes = []
        for i, depth in depths.items():
            t = taps[i]
            gap = f if t.face == plus else b
            reach = t.reach + gap + 1 - 2 * depth
            if reach == t.reach:
                continue
            if reach not in (1, 2) or t.rate > (eq.arm_rate if reach == 1 else eq.long_rate):
                break
            changes.append((i, reach))
        else:
            if changes:
                yield Axis(length + f, length + b, True, tuple(changes))


@dataclass(frozen=True)
class Lattice:
    x: Axis
    y: Axis
    lengths: tuple[int, ...]
    stagger: int

    @property
    def mirror(self):
        return int(self.x.reflect), int(self.y.reflect)

    def describe(self, taps):
        """Machine origins repeat by translation after the indicated basis."""
        nx = 2 if self.x.reflect else 1
        ny = 2 if self.y.reflect or self.stagger else 1
        return {
            "vectors": [[self.x.offset(nx), 0], [0, self.y.offset(ny)]],
            "basis": [
                [self.x.offset(x) + y * self.stagger, self.y.offset(y)]
                for y in range(ny)
                for x in range(nx)
            ],
            "row_lengths": list(self.lengths),
            "stagger": self.stagger,
            "reach_changes": [
                {
                    "axis": axis,
                    "owner": taps[i].owner,
                    "material": taps[i].material.name,
                    "side": taps[i].side,
                    "from": taps[i].reach,
                    "to": reach,
                }
                for axis, spec in (("x", self.x), ("y", self.y))
                for i, reach in spec.changes
            ],
        }

    def poses(self, unit):
        phases = {}
        for row, n in enumerate(self.lengths):
            for col in range(n):
                fx = self.x.reflect and col % 2
                fy = self.y.reflect and row % 2
                if (fx, fy) not in phases:
                    ts = list(unit.taps)
                    for i, reach in (self.x.changes if fx else ()) + (self.y.changes if fy else ()):
                        t = ts[i]
                        b = unit.boxes[t.owner]
                        if reach > (b.width if t.face % 2 else b.height):
                            return
                        ts[i] = replace(t, reach=reach)
                    phases[fx, fy] = tuple(ts)
                yield (
                    self.x.offset(col) + row % 2 * self.stagger,
                    self.y.offset(row),
                    fx,
                    fy,
                    phases[fx, fy],
                )


def _layouts(unit, count, eq):
    """Generate finite, balanced cuts through the periodic array, including tails."""
    b = bounds(unit.boxes.values())
    xs = tuple(_axis(unit.taps, b.width, 0, eq))
    ys = tuple(_axis(unit.taps, b.height, 1, eq))
    for rows in range(1, count + 1):
        q, r = divmod(count, rows)
        lengths = tuple(q + int(j < r) for j in range(rows))
        for x, y in product(xs if lengths[0] > 1 else xs[:1], ys if rows > 1 else ys[:1]):
            if len(lengths) < 2 or lengths[0] < 2:
                yield Lattice(x, y, lengths, 0)
            else:
                for shift in (0, 1, -1):
                    yield Lattice(x, y, lengths, shift)


def _projection(unit, axis, length, stride, count, along, eq):
    """Cheap transverse extent and terminal estimate, accounting for shared seams."""
    taps = [(i, t) for i, t in enumerate(unit.taps) if t.lane[0] != axis]
    if not taps:
        return length + stride.offset(count - 1), 0, 0, 0
    changes = dict(stride.changes)
    lines = defaultdict(set)
    for j in range(count):
        mirror = stride.reflect and j % 2
        offset = stride.offset(j)
        for i, t in taps:
            p = t.belt[axis]
            if mirror:
                sign = 1 if t.face in (1, 2) else -1
                p = length - 1 - p - sign * (changes.get(i, t.reach) - t.reach)
            # Output drops on opposite faces occupy different lanes. Repeated
            # pickups of one ingredient can all use the same lane.
            drop = (t.face + 2 * mirror) % 4 if t.side == "out" else None
            lines[offset + p].add((t.side, t.material, drop))
    size = max(length + stride.offset(count - 1), max(lines) + 1) - min(0, min(lines))
    terminals = sum(len({side for side, _, _ in uses}) for uses in lines.values())
    # A single column might still escape left and right on disjoint runs.
    conflict = int(along > 1 and any(len(uses) > 1 + eq.dual_lane for uses in lines.values()))
    return size, terminals, len(lines), conflict


def _proposals(seeds, count, eq):
    """Stratify the routing budget by patch shape and contact topology."""
    buckets = defaultdict(dict)
    for seed in seeds:
        core = bounds(seed.boxes.values())
        cache = {}
        longs = len({t.arm for t in seed.taps if t.reach == 2})
        for grid in _layouts(seed, count, eq):
            rows, cols = len(grid.lengths), grid.lengths[0]
            for axis, stride, n, length in (
                (0, grid.x, cols, core.width),
                (1, grid.y, rows, core.height),
            ):
                key = axis, stride, n
                if key not in cache:
                    cache[key] = _projection(seed, axis, length, stride, n, ceil(count / n), eq)
            w, vertical, vx, cross_x = cache[0, grid.x, cols]
            h, horizontal, hy, cross_y = cache[1, grid.y, rows]
            area = (w + abs(grid.stagger)) * h
            ports = horizontal + vertical
            cost = (
                cross_x + cross_y,
                area,
                ports,
                vx + hy,
                len(seed.taps) - seed.shared_pickups,
                longs,
                w + h,
            )
            # Preserve asymmetric reach assignments, partial rows and skewed
            # lattices even if a smaller straight array has a similar estimate.
            changed = bool(grid.x.changes or grid.y.changes)
            bucket = buckets[rows, int(bool(grid.stagger)), changed]
            topology = (
                w,
                h,
                vertical,
                horizontal,
                grid.mirror,
                grid.stagger,
                tuple((t.face, t.reach) for t in seed.taps),
            )
            if topology not in bucket or cost < bucket[topology][0]:
                bucket[topology] = (cost, seed, grid)
    # Within a bucket try both the smallest area and fewest connections first.
    ordered = []
    for key, group in buckets.items():
        candidates = sorted(group.values(), key=lambda p: p[0])
        low = min(range(len(candidates)), key=lambda j: (candidates[j][0][0], candidates[j][0][2]))
        candidates.insert(0, candidates.pop(low))
        ordered.append((key, candidates))
    ordered.sort(key=lambda kv: (kv[0][1], kv[1][0][0], kv[0][0]))
    for index in range(max((len(group) for _, group in ordered), default=0)):
        for _, group in ordered:
            if index < len(group):
                yield group[index][1:]


def _seeds(net, motif, eq, opts):
    """Share the beam across alternative contacts and direct-transfer shapes."""
    groups = []
    seen = set()
    for boxes in shapes(net, motif, eq.arm_rate, opts.beam):
        geometry = tuple((k, v) for k, v in sorted(boxes.items()))
        if geometry in seen:
            continue
        seen.add(geometry)
        fixed = direct_sites(net, boxes, eq.arm_rate)
        if fixed is None:
            continue
        options = list(_contacts(boxes, fixed, eq, opts.beam))
        if options:
            groups.append(options)
    for i in range(max((len(g) for g in groups), default=0)):
        for group in groups:
            if i < len(group):
                yield group[i]


def search(net, motif, eq, opts, stats):
    copies = tuple(islice(disjoint(motif), opts.max_copies))
    if not copies:
        return
    inside, _ = net.partition(mid for ids in copies for mid in ids)
    single, _ = net.partition(motif.members)
    if len(inside) != len(single) * len(copies):
        copies = copies[:1]
    seeds = list(islice(_seeds(net, motif, eq, opts), opts.beam))
    for n in dict.fromkeys((len(copies), 1)):
        subset = copies[:n]
        for index, (unit, grid) in enumerate(_proposals(seeds, n, eq)):
            if index >= opts.periodic_budget:
                stats.capped_batches += 1
                break
            stats.proposed += 1
            poses = list(grid.poses(unit))
            if len(poses) != n:
                continue
            sketch = instantiate(net, motif, unit, subset, poses)
            plan = physical(sketch, eq, net.tech, balance_ends=True)
            if plan:
                stats.routed += 1
                yield plan, subset, grid, unit
