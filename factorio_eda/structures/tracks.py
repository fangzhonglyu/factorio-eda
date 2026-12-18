"""Discover one-dimensional production tracks from a mapped graph.

The repeated object is a machine group with contacts to longitudinal belts.
Assign the rail cross-section before solving power or terminating the belts.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from fractions import Fraction
from math import ceil

from ..database.geometry import bounds
from .physical import Physical, physical
from .search import Sketch, Tap, direct_sites, disjoint, edge, repeat, shapes, step, tiles
from .transport import assign_lanes, streams


@dataclass
class Run:
    plan: Physical
    units: tuple[tuple[str, ...], ...]
    columns: int
    banks: int
    pitch: tuple[int, int | None]
    period_bound: int
    sizes: tuple[int, ...]

    def describe(self, eq):
        """Record planned flows at the west edge, each seam and the east edge."""
        rails = []
        for path, taps, turns in self.plan.lines:
            lanes = {}
            for lane in ("left", "right"):
                group = [t for t in taps if self.plan.assignments[t] == lane]
                if not group:
                    continue
                first = group[0]
                changes = Counter()
                for t in group:
                    column = (t.belt[0] - self.plan.area.x) // self.pitch[0]
                    changes[column] += t.rate
                load = sum(changes.values()) if first.side == "in" else 0
                cuts = [str(load)]
                for col in range(self.columns):
                    load += changes[col] * (-1 if first.side == "in" else 1)
                    cuts.append(str(load))
                lanes[lane] = {
                    "side": first.side,
                    "material": first.material.name,
                    "quality": first.material.quality,
                    "seams_per_minute": cuts,
                }
            rails.append({"y": path[0][1] - self.plan.area.y, "direction": turns, "lanes": lanes})
        height = self.plan.area.height // len(self.sizes)
        return {
            "axis": "x",
            "period": self.pitch[0],
            "height": height,
            "parallel": len(self.sizes),
            "units_per_track": list(self.sizes),
            "banks": self.banks,
            "periods": self.columns,
            "empty_slots": self.columns * self.banks * len(self.sizes) - len(self.units),
            "tiles_per_period": height * self.pitch[0],
            "lane_capacity_per_minute": str(eq.lane_rate),
            "full_period_capacity_bound": self.period_bound,
            "rails": rails,
        }


def _contacts(boxes, ports, fixed, eq, beam):
    """Pack taps on the outside faces. Keep the choice of near and far rail open."""
    core = bounds(boxes.values())
    states = [()]
    for port in sorted(ports, key=lambda p: (-p.rate, p.owner, p.side)):
        box = boxes[port.owner]
        body = set(tiles(box))
        options = []
        for face in (2, 0):
            if (face == 2 and box.y + box.height != core.height) or (face == 0 and box.y):
                continue
            for reach, capacity in ((1, eq.arm_rate), (2, eq.long_rate)):
                if not capacity:
                    continue
                count = ceil(port.rate / capacity)
                sites = [
                    p
                    for p in edge(box, face)
                    if p not in fixed and step(p, (face + 2) % 4, reach) in body
                ]
                if len(sites) < count:
                    continue
                tap = Tap(
                    port.owner,
                    port.side,
                    port.material,
                    Fraction(port.rate, count),
                    face,
                    sites[0],
                    reach,
                )
                for taps in states:
                    same = [t for t in taps if t.face == face and t.reach == reach]
                    trial = [*same, tap]
                    if len(streams(trial)) > 1 + eq.dual_lane or not assign_lanes(trial, 1):
                        continue
                    used = Counter(t.arm for t in taps)
                    if eq.shared_pickups and count == 1 and port.side == "in":
                        for t in same:
                            shared = replace(tap, arm=t.arm)
                            if used[t.arm] == 1 and t.can_share(shared, capacity):
                                options.append((*taps, shared))
                                break
                    available = [p for p in sites if p not in used]
                    if len(available) >= count:
                        options.append((*taps, *(replace(tap, arm=p) for p in available[:count])))

        def score(ts):
            return (len({t.lane for t in ts}), len({t.arm for t in ts}), sum(t.reach for t in ts))

        states = sorted(options, key=score)[:beam]
        if not states:
            return
    yield from states


def _make(net, motif, unit, copies, banks, aisle):
    cols = ceil(len(copies) / banks)
    sk, pitch = repeat(net, motif, unit, copies, cols, banks, (0, banks - 1), aisle=aisle)
    if banks == 2:
        # The near rail for the first bank is the far rail for the second.
        opposite = {mid for group in copies[cols:] for mid in group}
        sk.taps = tuple(
            replace(t, reach=aisle + 1 - t.reach) if t.owner in opposite else t for t in sk.taps
        )
        if any(t.reach > sk.boxes[t.owner].height for t in sk.taps):
            return None, pitch
    return sk, pitch


def _bound(period, eq):
    """Necessary belt limit for full repeats, before discrete machine assignment."""
    by_rail = defaultdict(list)
    for t in period.taps:
        by_rail[t.lane].append(t)
    limits = []
    for group in by_rail.values():
        assigned = assign_lanes(group, 1)
        if not assigned:
            return 0
        loads = Counter()
        for t in group:
            loads[assigned[t]] += t.rate
        if not eq.dual_lane:
            limits.append(eq.lane_rate // sum(loads.values()))
        elif len(streams(group)) == 1 and group[0].side == "in":
            limits.append(2 * eq.lane_rate // sum(loads.values()))
        else:
            limits.append(eq.lane_rate // max(loads.values()))
    return min(limits, default=0)


def _parallel(net, motif, unit, copies, banks, aisle, limit, eq):
    """Balance over-capacity demand across parallel tracks and repack power globally."""
    n = ceil(len(copies) / (limit * banks))
    count, remainder = divmod(len(copies), n)
    if count < banks:
        return
    sizes = tuple(count + (i < remainder) for i in range(n))
    boxes, direct, taps = {}, {}, []
    start = 0
    for i, size in enumerate(sizes):
        sk, pitch = _make(net, motif, unit, copies[start : start + size], banks, aisle)
        if sk is None:
            return
        if not i:
            ys = [y for box in sk.boxes.values() for y in (box.y, box.y + box.height - 1)]
            ys.extend(t.belt[1] for t in sk.taps)
            height = max(ys) - min(ys) + 1
        dy = i * height
        for mid, b in sk.boxes.items():
            boxes[mid] = replace(b, y=b.y + dy)
        for net_id, sites in sk.direct.items():
            direct[net_id] = tuple(((x, y + dy), turn) for (x, y), turn in sites)
        taps.extend(replace(t, arm=(t.arm[0], t.arm[1] + dy)) for t in sk.taps)
        start += size
    plan = physical(Sketch(boxes, direct, tuple(taps)), eq, net.tech, through=True)
    if plan:
        stride = (pitch[0], height if banks == 1 else None)
        yield Run(plan, copies, ceil(max(sizes) / banks), banks, stride, limit, sizes)


def runs(net, motif, eq, opts):
    """Search whole tracks, retaining a legal shorter run at a capacity cut."""
    copies = tuple(disjoint(motif))[: opts.max_copies]
    if not copies:
        return
    inside, _ = net.partition(mid for ids in copies for mid in ids)
    single, _ = net.partition(motif.members)
    if len(inside) != len(single) * len(copies):
        copies = copies[:1]
    for boxes in shapes(net, motif, eq.arm_rate, opts.beam):
        fixed = direct_sites(net, boxes, eq.arm_rate)
        if fixed is None:
            continue
        direct, ports, used = fixed
        for taps in _contacts(boxes, ports, used, eq, opts.beam):
            unit = Sketch(boxes, direct, taps)
            for banks in (1, 2):
                aisle = None
                if banks == 2:
                    if len(copies) < 2 or any(t.face != 2 for t in taps):
                        continue
                    aisle = max(t.reach for t in taps)
                period, _ = _make(net, motif, unit, copies[:banks], banks, aisle)
                if period is None or not (limit := _bound(period, eq)):
                    continue
                size = min(len(copies), limit * banks)
                for count in sorted({banks, size}, reverse=True):
                    subset = copies[:count]
                    sk, pitch = _make(net, motif, unit, subset, banks, aisle)
                    if sk is not None and (plan := physical(sk, eq, net.tech, through=True)):
                        yield Run(plan, subset, ceil(count / banks), banks, pitch, limit, (count,))
                if size < len(copies):
                    yield from _parallel(net, motif, unit, copies, banks, aisle, limit, eq)
