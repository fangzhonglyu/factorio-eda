"""Patch-scale drill packing and demand-limited activation for surveyed Nauvis."""

import argparse
import json
from collections import Counter
from dataclasses import dataclass, replace
from fractions import Fraction
from itertools import product
from math import ceil, floor, isfinite, lcm
from pathlib import Path

import numpy as np
from scipy import ndimage
from scipy.optimize import linear_sum_assignment

from ...optimization import module_bill
from ...technology.library import Technology
from ..plan import RAW, terrain_keepouts
from ..policy import available, speed_module, speed_options
from .economy import SPEED, loadouts, raw_cost
from .rates import lane_rate
from .raw import raw_bill
from .routes import BELT, SPLIT, UG
from .sites import STEPS, Row, Survey, area, integral

BIG = "big-mining-drill"
ELECTRIC = "electric-mining-drill"
MIXED = "mixed"
TYPES = {"big": BIG, "electric": ELECTRIC}
SIZES = {BIG: 5, ELECTRIC: 3}


@dataclass(frozen=True)
class Drill:
    name: str
    size: int
    radius: int
    slots: int
    base: float
    rate: float
    max_pairs: int

    @classmethod
    def read(cls, tech, name, key, speed=SPEED[-1]):
        proto = tech.entities[name]
        slots = proto["module_slots"]
        base = 60 * proto["mining_speed"] / tech.resources[key]["minable"]["mining_time"]
        bonus = tech.items[speed]["effect"]["speed"] if speed else 0
        rate = round(base * (1 + slots * bonus), 6)
        box = proto["collision_box"]
        size = ceil(box[1][0] - box[0][0])
        return cls(
            name,
            size,
            floor(proto["resource_searching_radius"]),
            slots,
            base,
            rate,
            floor(lane_rate(tech) / rate),
        )


@dataclass
class _Runs:
    """Possible outlets on every parallel centerline for one drill type."""

    drill: Drill
    pair: np.ndarray
    scores: np.ndarray
    signs: np.ndarray

    @property
    def width(self):
        return self.drill.size * 2 + 1


def _runs(ore, prefix, drill, target_along, scale):
    step = drill.size
    half = step // 2
    width = 2 * step + 1
    span, length = ore.shape
    across = span - width + 1
    maximum = min(drill.max_pairs, (length - 3) // step)
    if maximum <= 0 or across <= 0:
        return None
    # Opposite drills face one another across one collector belt.
    pair = np.minimum(ore[half : half + across], ore[half + step + 1 : half + step + 1 + across])
    if not np.any(pair):
        return None
    ends = length + 1
    scores = np.full((ends, maximum, across), -np.inf)
    signs = np.empty((ends, maximum, across), dtype=np.int8)
    run = pair.copy()
    strips = np.arange(across)[:, None]
    for p in range(1, maximum + 1):
        if p > 1:
            np.minimum(run[:, :-step], pair[:, (p - 1) * step :], out=run[:, :-step])
            run = run[:, :-step]
        size = p * step + 3
        n = ends - size
        minus = run[:, half + 3 : half + 3 + n]
        plus = run[:, half : half + n]
        start = np.arange(n)[None, :]
        clear = area(prefix, start, strips, size, width) == 0
        prefer_plus = (plus > minus) | ((plus == minus) & (start + size / 2 < target_along))
        strongest = np.maximum(plus, minus)
        weight = p * scale - 1 + 0.01 * np.log1p(strongest)
        scores[size:, p - 1] = np.where(clear & (strongest > 0), weight, -np.inf).T
        signs[size:, p - 1] = np.where(prefer_plus, 1, -1).T
    return _Runs(drill, pair, scores, signs)


@dataclass
class _Band:
    width: int
    scores: np.ndarray
    choice: np.ndarray
    options: list


def _band(runs, width, span, length):
    """Optimal sequences of runs for each possible center of a strip of this width."""
    across = span - width + 1
    # A wide strip can contain independent electric runs between big runs.
    # Align their centerlines, but check only each run's actual footprint.
    scores, options = [], []
    for run in runs:
        if run.width > width:
            continue
        offset = (width - run.width) // 2
        scores.append(run.scores[:, :, offset : offset + across])
        options.extend((run, p, offset) for p in range(1, run.scores.shape[1] + 1))
    scores = np.concatenate(scores, axis=1) if len(scores) > 1 else scores[0]
    lengths = np.array([run.drill.size * p + 3 for run, p, _ in options])
    best = np.zeros((length + 1, across))
    choice = np.zeros_like(best, dtype=np.int16)
    columns = np.arange(across)
    # Either leave the last tile free or finish one run here and reserve a
    # one-tile power gap between it and the preceding optimal prefix.
    for end in range(int(lengths.min()), length + 1):
        values = scores[end] + best[np.maximum(end - lengths - 1, 0)]
        index = np.argmax(values, axis=0)
        win = values[index, columns]
        choice[end] = np.where(win > best[end - 1], index + 1, 0)
        best[end] = np.maximum(win, best[end - 1])
    return _Band(width, best[-1].copy(), choice, options)


def _parallel(centers, blocked, vertical, origin, target):
    """Optimize both strip widths and all runs on a fixed axis by interval DP."""
    if vertical:
        blocked = blocked.T
    span, length = blocked.shape
    target_along = target[vertical] - origin[vertical]
    prefix = integral(blocked)
    # Scale rates to integral units. A tie-break (one terminal minus a
    # bounded richness bonus) costs less than one unit over the entire patch.
    units = lcm(*(Fraction(str(d.rate)).denominator for d in centers))
    runs = []
    for drill, ore in centers.items():
        scale = round(drill.rate * units) * (length + 1) * (span + 1)
        menu = _runs(ore.T if vertical else ore, prefix, drill, target_along, scale)
        if menu is not None:
            runs.append(menu)
    bands = [_band(runs, w, span, length) for w in sorted({r.width for r in runs})]
    optimum = [0.0] * (span + 1)
    take = [None] * (span + 1)
    for end in range(1, span + 1):
        optimum[end] = optimum[end - 1]
        for band in bands:
            start = end - band.width
            if start < 0:
                continue
            score = optimum[max(0, start - 1)] + band.scores[start]
            if score > optimum[end]:
                optimum[end] = score
                take[end] = band
    selected = []
    c = span
    while c > 0:
        band = take[c]
        if band is None:
            c -= 1
            continue
        strip = c - band.width
        end = length
        while end > 0:
            choice = int(band.choice[end, strip])
            if not choice:
                end -= 1
                continue
            menu, count, offset = band.options[choice - 1]
            lane = strip + offset
            step = menu.drill.size
            start = end - count * step - 3
            sign = int(menu.signs[end, count - 1, lane])
            lead = start + step // 2 + (step * (count - 1) if sign == 1 else 3)
            weakest = min(int(menu.pair[lane, lead - i * step * sign]) for i in range(count))
            across_coord = lane + step
            dx, dy = origin
            if vertical:
                x, y, d = dx + across_coord, dy + lead, 2 if sign == 1 else 0
                bounds = (dx + lane, dy + start, dx + lane + menu.width, dy + end)
            else:
                x, y, d = dx + lead, dy + across_coord, 1 if sign == 1 else 3
                bounds = (dx + start, dy + lane, dx + end, dy + lane + menu.width)
            selected.append(Row(x, y, d, count, weakest, bounds, menu.drill.name))
            end = start - 1
        c = strip - 1
    return selected


def _strips(ore, blocked, drill, vertical, origin, target):
    return _parallel({drill: ore}, blocked, vertical, origin, target)


def geometry(rows, drill):
    """Emit integer centers and quarter turns for an uncommitted extraction layout."""
    miners, belts = [], []
    step = drill.size
    for row in rows:
        x, y, d = row.x, row.y, row.direction
        dx, dy = STEPS[d]
        for i in range(row.pairs):
            for side in (-1, 1):
                ax, ay = side * abs(dy), side * abs(dx)
                miners.append(
                    [
                        x - i * step * dx + (step // 2 + 1) * ax,
                        y - i * step * dy + (step // 2 + 1) * ay,
                        STEPS.index((-ax, -ay)),
                    ]
                )
        for i in range(-step * (row.pairs - 1), step // 2 + 1):
            belts.append([x + i * dx, y + i * dy, d])
    return miners, belts


def _centers(survey, profiles, cells):
    """Determine legal drill centers once across the three layout comparisons."""
    x, y, q = cells
    r = survey.radius
    pad = max((drill.radius + 2 * drill.size + 3 for drill in profiles.values()), default=0)
    left, right = max(0, int(x.min()) - pad), min(2 * r, int(x.max()) + pad + 1)
    top, bottom = max(0, int(y.min()) - pad), min(2 * r, int(y.max()) + pad + 1)
    crop = np.s_[top:bottom, left:right]
    amounts = np.zeros((bottom - top, right - left), np.int64)
    amounts[y - top, x - left] = q
    ore = survey.ore[crop]
    foreign = integral((ore != 0) & (ore != ore[y[0] - top, x[0] - left]))
    stock = integral(amounts)
    centers = {}
    for drill in profiles.values():
        radius, half = drill.radius, drill.size // 2
        # Require material under every footprint and reject foreign ore
        # everywhere in reach, even across the patch boundary.
        if min(amounts.shape) <= 2 * radius:
            continue
        v, u = np.ogrid[radius : amounts.shape[0] - radius, radius : amounts.shape[1] - radius]
        n = 2 * radius + 1
        valid = (area(stock, u - half, v - half, drill.size, drill.size) > 0) & (
            area(foreign, u - radius, v - radius, n, n) == 0
        )
        centers[drill] = np.zeros_like(amounts)
        centers[drill][v, u] = np.where(valid, area(stock, u - radius, v - radius, n, n), 0)
    return crop, (left - r, top - r), centers


def _pack(centers, profiles, blocked, origin, target):
    if not centers:
        return []
    directions = [
        _parallel(centers, blocked, vertical, origin, target) for vertical in (False, True)
    ]
    return max(
        directions,
        key=lambda rows: (
            sum(row.pairs * profiles[row.drill].rate for row in rows),
            -len(rows),
            sum(row.weakest for row in rows),
        ),
    )


def _patches(survey, key):
    """Label eight-connected seams independently for each mineral."""
    if key not in survey.solid:
        return []
    tag, x, y, q = survey.solid[key]
    labels, _ = ndimage.label(survey.ore == tag, structure=np.ones((3, 3)))
    ids = labels[y, x]
    groups = sorted(Counter(ids).items(), key=lambda pair: (-pair[1], pair[0]))
    return [(x[ids == label], y[ids == label], q[ids == label]) for label, _ in groups]


def floorplan_settings(values, targets, radius):
    """Validate before searching. All pin positions are integer world tiles."""
    if not isinstance(values, dict):
        raise ValueError("Expected floorplan settings")
    density = values.get("density")
    if density is None:
        density = 0.8
    if type(density) not in (float, int) or not isfinite(density) or not 0.2 <= density <= 0.95:
        raise ValueError("Floorplan density must be 20–95%")
    objective = values.get("objective", "efficiency")
    if objective not in ("capacity", "efficiency"):
        raise ValueError("Select capacity or efficiency for extraction")
    drill = values.get("drill", MIXED)
    if drill not in (*TYPES, MIXED, "auto"):
        raise ValueError("Select mixed, big, electric or automatic drill assignment")
    for key in ("width", "height"):
        n = values.get(key)
        if n is not None and (type(n) is not int or not 1 <= n < 2 * radius):
            raise ValueError(f"Floorplan {key} must be a positive tile count within the survey")
    center = values.get("center")
    if center is not None:
        if (
            not isinstance(center, (tuple, list))
            or len(center) != 2
            or any(type(v) is not int or not -radius <= v < radius for v in center)
        ):
            raise ValueError("Choose a center tile inside the surveyed area")
        center = tuple(center)
    pins = values.get("pins", {})
    if not isinstance(pins, dict):
        raise ValueError("Output pins must map product names to tile coordinates")
    fixed = {}
    for key, xy in pins.items():
        if key not in targets:
            raise ValueError(f"Unknown output pin {key}")
        if not isinstance(xy, (list, tuple)) or len(xy) != 2 or any(type(x) is not int for x in xy):
            raise ValueError(f"Use integer x and y for the {key} output pin")
        x, y = xy
        if not -radius + 2 <= x < radius - 2 or not -radius <= y < radius:
            raise ValueError(
                f"The {key} pin requires an approach and an eastward exit within the surveyed bounds"
            )
        if any(y == v and abs(x - u) < 2 for u, v in fixed.values()):
            raise ValueError("The requested output pins overlap")
        fixed[key] = (x, y)
    inputs = values.get("inputPins", {})
    if not isinstance(inputs, dict):
        raise ValueError("Input pins must map material names to tile coordinates")
    inlets = {}
    for key, xy in inputs.items():
        if not isinstance(xy, (list, tuple)) or len(xy) != 2 or any(type(x) is not int for x in xy):
            raise ValueError(f"Use integer x and y for the {key} input pin")
        x, y = xy
        if not (-radius + 1 <= x < radius - 3 and -radius + 1 <= y < radius - 1):
            raise ValueError(
                f"The {key} input needs room for its eastward approach within the survey"
            )
        if any(abs(x - u) < 5 and abs(y - v) < 3 for u, v in inlets.values()):
            raise ValueError("The requested input pins overlap")
        inlets[key] = (x, y)
    return dict(
        inputPins=inlets,
        density=density,
        center=center,
        objective=objective,
        drill=drill,
        pins=fixed,
        width=values.get("width"),
        height=values.get("height"),
    )


def _drill_costs(tech, profile, prices, allowed=SPEED):
    """Pareto frontiers indexed by active drill count, including collector belts."""
    options = {}
    for price, gain, combo in loadouts(tech, prices, profile.slots, allowed=allowed):
        speed = round(profile.base * (1 + gain), 6)
        options.setdefault(speed, (price, combo))
    states = {0: (0, ())}
    result = {}
    for count in range(1, 2 * profile.max_pairs + 1):
        nxt = {}
        for rate, (cost, bill) in states.items():
            for speed, (price, combo) in options.items():
                total = round(rate + speed, 6)
                extra = cost + price + prices[profile.name]
                if total not in nxt or nxt[total][0] > extra:
                    nxt[total] = extra, (*bill, combo)
        states = {}
        result[count] = []
        belt_length = profile.size * ((count - 1) // 2) + profile.size // 2 + 1
        best = float("inf")
        for rate, (cost, bill) in sorted(nxt.items(), reverse=True):
            if cost < best:
                best = cost
                states[rate] = cost, bill
                result[count].append((cost + belt_length * prices[BELT], rate, bill))
    return result


def _activation(frontier, bank, profile, prices, objective):
    """Return the least expensive sufficient load at each active length."""
    needed = float(bank.rate) * 1.18
    n = ceil(needed / profile.rate)
    if n > 2 * profile.max_pairs:
        return {}
    limit = n if objective == "capacity" else 2 * profile.max_pairs
    choices = {}
    for count in range(n, limit + 1):
        best = next((q for q in reversed(frontier[count]) if q[1] + 1e-8 >= needed), None)
        if not best:
            continue
        cost, capacity, loads = best
        if len(bank.consumers) == 2:
            cost += prices[SPLIT]
        pairs = (count + 1) // 2
        if pairs not in choices or choices[pairs][0] > cost:
            choices[pairs] = cost, loads, capacity
    return choices


def _mark(mask, r, rect):
    left, top, right, bottom = rect
    mask[max(0, top + r - 1) : bottom + r + 1, max(0, left + r - 1) : right + r + 1] = True


def _details(rows, profiles, prices, cells, r, speed, mixed=False):
    drills, belts, tracks = [], [], []
    cost = capacity = 0
    x, y, q = cells
    occupied = np.zeros(len(x), dtype=bool)
    counts = Counter()
    for row in rows:
        drill = profiles[row.drill]
        miners, belt = geometry([row], drill)
        counts[row.drill] += len(miners)
        cost += (prices[row.drill] + (drill.slots * prices[speed] if speed else 0)) * len(miners)
        capacity += drill.rate * len(miners)
        for u, v, _ in miners:
            occupied |= (abs(x - r - u) <= drill.radius) & (abs(y - r - v) <= drill.radius)
        extra = [drill.size] if mixed else []
        drills.extend([*m, *extra] for m in miners)
        belts.extend(belt)
        tracks.append([row.x, row.y, row.direction, row.pairs, row.weakest, *extra])
    result = dict(
        drills=drills,
        belts=belts,
        tracks=tracks,
        cost=round(cost + prices[BELT] * len(belts), 2),
        capacity=capacity,
        coverage=float(q[occupied].sum() / q.sum()),
    )
    if mixed:
        result.update(bigDrills=counts[BIG], electricDrills=counts[ELECTRIC])
    return result


def _peak_rows(
    survey,
    blocked,
    target,
    prices,
    progress,
    *,
    resources=RAW,
    names=(BIG, ELECTRIC),
    speed=SPEED[-1],
):
    """Compute three independent full-patch designs, subject to unlocked technology."""
    r = survey.radius
    plans = []
    owner = {mode: {} for mode in (*TYPES, MIXED)}
    used = {mode: blocked.copy() for mode in owner}
    for key in resources:
        profiles = {name: Drill.read(survey.tech, name, key, speed) for name in names}
        for i, cells in enumerate(_patches(survey, key)):
            x, y, q = cells
            pid = f"{key}/{i}"
            layouts, packed = {}, {}
            crop, origin, centers = _centers(survey, profiles, cells)
            for mode in owner:
                candidates = {
                    d: ore for d, ore in centers.items() if mode == MIXED or d.name == TYPES[mode]
                }
                if mode == MIXED and len(profiles) == 1:
                    # The pure and mixed searches coincide when only one type is unlocked.
                    single = next(k for k, name in TYPES.items() if name in profiles)
                    rows = packed[single]
                else:
                    rows = _pack(candidates, profiles, used[mode][crop], origin, target)
                packed[mode] = rows
                for row in rows:
                    _mark(used[mode], r, row.rect)
                    owner[mode][row] = pid
                layouts[mode] = _details(rows, profiles, prices, cells, r, speed, mode == MIXED)
            data = layouts["big"]
            data.update(
                id=pid,
                key=key,
                bounds=dict(
                    x=int(x.min()) - r,
                    y=int(y.min()) - r,
                    width=int(np.ptp(x)) + 1,
                    height=int(np.ptp(y)) + 1,
                ),
                tiles=len(x),
                amount=int(q.sum()),
            )
            for mode in ("electric", MIXED):
                alt = layouts[mode]
                data[mode + "Capacity"] = alt["capacity"]
                data[mode + "Drills"] = len(alt["drills"])
                data[mode + "Cost"] = alt["cost"]
                data[mode + "Coverage"] = alt["coverage"]
                data[mode + "Layout"] = alt
            if progress:
                progress("patch", data)
            plans.append(data)
    return plans, owner


def _counts(layout):
    result = {
        k: v for k, v in layout.items() if k not in ("electricLayout", "mixedLayout", "tracks")
    }
    result.update(
        drills=len(layout["drills"]),
        belts=len(layout["belts"]),
        selectedCapacity=0,
        selectedDrills=0,
        selectedCost=0,
        demand=0,
    )
    return result


def _segments(track, profile, box, ports, target, obstacles=None):
    """Accessible contiguous subsets of each length in a peak track.

    Miners and the outgoing belt retain the exact slots and orientation of
    the full design. A shorter segment can start inside a partially blocked
    track, so reserving a factory doesn't discard an entire mineral patch.
    """
    west, north, east, south = box or (*target, *target)
    tx, ty = target
    dx, dy = STEPS[track.direction]
    step = profile.size
    segments = {}
    for offset in range(track.pairs):
        x, y = track.x - offset * step * dx, track.y - offset * step * dy
        for count in range(1, track.pairs - offset + 1):
            width = step * count + 3 if dx else 2 * step + 1
            height = step * count + 3 if dy else 2 * step + 1
            left = (
                min(x, x - step * (count - 1) * dx) - (step // 2 if dx else step) + min(0, dx * 3)
            )
            top = min(y, y - step * (count - 1) * dy) - (step // 2 if dy else step) + min(0, dy * 3)
            right, bottom = left + width, top + height
            if obstacles is not None:
                grid, r = obstacles
                if area(grid, left + r, top + r, width, height) > 0:
                    break
            elif left < east and right > west and top < south and bottom > north:
                break
            if any(
                left < x2 and right > x1 and top < y2 and bottom > y1 for x1, y1, x2, y2 in ports
            ):
                break
            u = x + (step // 2 + 1) * dx
            v = y + (step // 2 + 1) * dy
            distance = max(0, west - u, u - east) + max(0, north - v, v - south)
            # Prefer a departure toward the production area and its center.
            score = (
                distance
                + 8 * ((tx - u) * dx + (ty - v) * dy < 0)
                + 0.2 * (abs(tx - u) + abs(ty - v))
            )
            row = Row(
                x, y, track.direction, count, track.weakest, (left, top, right, bottom), track.drill
            )
            segments.setdefault(count, []).append((score, row))
    return segments


def _groups(banks):
    """Retain a two-way splitter or feed its two consumers independently."""
    groups = []
    for bank in banks:
        variants = [[bank]]
        if len(bank.consumers) == 2:
            variants.append(
                [
                    replace(bank, id=bank.id + f".{i}", rate=rate, consumers={dst: rate})
                    for i, (dst, rate) in enumerate(bank.consumers.items())
                ]
            )
        groups.append(variants)
    return groups


def _assignment(
    sources,
    owner,
    profiles,
    frontiers,
    box,
    ports,
    target,
    prices,
    objective,
    *,
    obstacles=None,
    travel=None,
):
    """Match all consumers to disjoint tracks. Enumerate up to 256 fanout variants."""
    chosen = []
    score = 0
    bounded = False
    for key, options_by_type in profiles.items():
        banks = [b for b in sources if b.key == key]
        groups = _groups(banks) if travel is None else [[[b]] for b in banks]
        tracks = [r for r, pid in owner.items() if pid.split("/")[0] == key]
        if len(tracks) < len(banks):
            return None
        segments = [
            _segments(r, options_by_type[r.drill], box, ports, target, obstacles) for r in tracks
        ]
        variants = [b for group in groups for variant in group for b in variant]
        ids = {b.id: i for i, b in enumerate(variants)}
        matrix = np.full((len(variants), len(tracks)), np.inf)
        assignments = {}
        for i, b in enumerate(variants):
            choices = {
                name: _activation(frontiers[profile], b, profile, prices, objective)
                for name, profile in options_by_type.items()
            }
            for j, options in enumerate(segments):
                offers = choices[tracks[j].drill]
                for pairs in offers.keys() & options.keys():
                    cost, loads, capacity = offers[pairs]
                    # Equal-length segments have the same bill. Re-price
                    # every eligible exit against the actual pickup after placement.
                    if travel is None:
                        distance, row = min(options[pairs], key=lambda pair: pair[0])
                        tiles = distance * len(b.consumers)
                    else:
                        tiles, row = min(
                            ((travel(b, r), r) for _, r in options[pairs]), key=lambda pair: pair[0]
                        )
                    price = cost + tiles * prices[BELT]
                    if objective == "capacity":
                        price += len(loads) * 1e9
                    if price < matrix[i, j]:
                        matrix[i, j] = price
                        assignments[i, j] = (b, row, loads, capacity, owner[tracks[j]], cost)
        best = None
        # Bound exponential work on unusual high-fanout synthetic orders.
        if sum(len(g) == 2 for g in groups) > 8:
            bounded = True
            combinations = [tuple(g[0] for g in groups), tuple(g[-1] for g in groups)]
            for i, group in enumerate(groups):
                if len(group) == 2:
                    combinations.append(
                        tuple(g[-1] if j == i else g[0] for j, g in enumerate(groups))
                    )
        else:
            combinations = product(*groups)
        for arrangement in combinations:
            indices = [ids[b.id] for group in arrangement for b in group]
            if len(indices) > len(tracks):
                continue
            try:
                _, columns = linear_sum_assignment(matrix[indices])
            except ValueError:
                continue
            price = matrix[indices, columns].sum()
            if best is None or price < best[0]:
                best = price, [assignments[i, j] for i, j in zip(indices, columns, strict=True)]
        if not best:
            return None
        score += best[0]
        chosen.extend(best[1])
    return chosen, bounded, score


def _prices(tech):
    return {k: raw_cost(raw_bill(tech, {k: 1})) for k in (*SPEED, BIG, ELECTRIC, BELT, UG, SPLIT)}


def _scope(objective):
    return (
        "Per-patch optimum for parallel strips on either axis, respecting earlier patch placements. "
        "Drill type may change between runs. Uses maximum allowed speed and per-lane limits, "
        "before depletion, power and downstream routing. "
        + (
            "Efficiency prices drill slots, collector belts and speed module loads."
            if objective == "efficiency"
            else "Capacity assigns demand to a subset of the packed tracks."
        )
    )


def _profiles(f, sources, names, prices):
    """Use the same drill speeds and module options during preview and final placement."""
    profiles = {}
    frontiers = {}
    allowed = speed_options(f)
    for key in dict.fromkeys(b.key for b in sources):
        profiles[key] = {}
        for name in names:
            drill = Drill.read(f.tech, name, key, speed_module(f))
            profiles[key][name] = drill
            if drill not in frontiers:
                frontiers[drill] = _drill_costs(f.tech, drill, prices, allowed)
    return profiles, frontiers


def _validate_pins(f, fixed, inputs):
    taken = set()
    for key, (x, y) in fixed.items():
        approach = 4 if key in f.tech.fluids else 2
        port = {(i, y) for i in range(x - approach, x + 2)}
        if taken.intersection(port):
            raise ValueError(f"The {key} output overlaps another pinned approach")
        taken.update(port)
        if x - approach < -f.survey.radius or not f.free(x - approach, y, approach + 2, 1):
            raise ValueError(f"The {key} output or eastward exit is obstructed at {(x, y)}")
    for key, (x, y) in inputs.items():
        if key not in getattr(f, "inputs", {}):
            raise ValueError(f"Unknown external input pin {key}")
        if any(x - 1 <= i <= x + 3 and y - 1 <= j <= y + 1 for i, j in taken):
            raise ValueError(f"The {key} input overlaps a pinned output approach")
        if not f.free(x - 1, y - 1, 5, 3):
            raise ValueError(f"The {key} input or eastward approach is obstructed at {(x, y)}")


def _pin_rects(tech, outlets, inlets):
    """Half-open approach keepouts, shared by the preview and final binding."""
    for key, (x, y) in outlets.items():
        yield x - (4 if key in tech.fluids else 2), y, x + 2, y + 1
    for x, y in inlets.values():
        yield x - 1, y - 1, x + 4, y + 2


def extract(f, banks, west, bottom, width, height, wet, settings, progress=None):
    """Reserve a production window, optimize drill templates, and emit the needed subset."""
    survey = f.survey
    fixed = settings["pins"]
    inputs = settings.get("inputPins", {})
    _validate_pins(f, fixed, inputs)
    sources = [b for b in banks.values() if b.key in RAW]
    names = tuple(name for name in TYPES.values() if available(f, name))
    mode = settings["drill"]
    if sources and (not names or mode in TYPES and TYPES[mode] not in names):
        raise ValueError("Unlock a compatible mining drill or change the floorplan drill selection")
    prices = _prices(f.tech)
    blocked = np.diff(np.diff(survey.land, axis=0), axis=1).astype(bool)
    templates, owners = _peak_rows(
        survey,
        blocked,
        settings.get("center") or (0, 0),
        prices,
        progress,
        names=names,
        speed=speed_module(f),
    )
    profiles, frontiers = _profiles(
        f, sources, names if mode not in TYPES else (TYPES[mode],), prices
    )
    # A mixed optimum may split runs where a particular demand needs a
    # single long feed. Try the single-type layouts if no mixed subset fits.
    modes = [mode] if mode in TYPES else [MIXED] + [k for k, n in TYPES.items() if n in names]
    # Use the actual rail pitch on a small module. Large map-derived outlet
    # offsets would dominate the footprint of a single row or cell.
    compact = bool(f.inputs) and not wet and not any(f.fluid(b.key) for b in banks.values() if b.n)
    offsets = {}
    inputs_y = {}
    if compact:
        offsets = {key: -(height // 2) + 3 * i for i, key in enumerate(f.outlets)}
        rows = [b for b in banks.values() if b.n]
        if len(rows) == 1 and not rows[0].pair:
            b = rows[0]
            inputs_y = {k: b.rails[k] - b.high for k in b.needs}
            if b.key in offsets:
                offsets[b.key] = b.rails[b.key] - b.high
    for u, v, box, out in survey.floors(
        west,
        bottom,
        width,
        height,
        wet,
        f.outlets,
        fixed=fixed,
        center=settings.get("center"),
        input_pins=inputs,
        outlet_offsets=offsets,
    ):
        inlets = survey.inlet_sites(
            getattr(f, "inputs", {}), inputs, box, out, tight=compact, offsets=inputs_y
        )
        if inlets is None:
            continue
        target = (u + width // 2, v - (height - 1) // 2)
        approaches = tuple(_pin_rects(f.tech, out, inlets))
        options = []
        for design in modes:
            solution = _assignment(
                sources,
                owners[design],
                profiles,
                frontiers,
                box,
                approaches,
                target,
                prices,
                settings["objective"],
            )
            if solution is not None:
                chosen, bounded, score = solution
                options.append((score, design, chosen, bounded))
                if mode == MIXED and design == MIXED:
                    break
        if options:
            _, design, chosen, bounded = min(options, key=lambda item: item[0])
            break
    else:
        raise ValueError(
            "No disjoint drill tracks can supply every belt within these floorplan constraints"
        )
    f.outlets = out
    f.inlets = inlets
    f.origin = u, v
    f.extraction = dict(
        width=width,
        height=height,
        drill=design,
        requestedDrill=mode,
        drillSize=0 if design == MIXED else SIZES[TYPES[design]],
        allowedDrills=list(names),
        speedModule=speed_module(f),
        alternatives={k: round(sum(c[-1] for c in rows), 2) for _, k, rows, _ in options},
        origin=[u, v],
        center=list(target),
        bounds=dict(x=u, y=v - height + 1, width=width, height=height),
        fixedHeight=settings["height"] is not None,
        pins={k: list(p) for k, p in out.items()},
        inputPins={k: list(p) for k, p in inlets.items()},
        density=settings["density"],
        objective=settings["objective"],
        boundedAssignment=bounded,
        capacityScope=_scope(settings["objective"]),
        provisional=True,
        fullPatches=templates,
    )
    pins = _emit_collectors(f, banks, sources, chosen, templates, prices)
    f.mine_pins = pins
    if progress:
        progress("extraction", f.extraction)
    return pins


def _emit_collectors(f, banks, sources, chosen, templates, prices):
    f.discovery = []
    plans = [_counts(t) for t in templates]
    entries = {p["id"]: p for p in plans}
    pins = {}
    initial = len(f.entities)
    for bank in sources:
        del banks[bank.id]
    for bank, row, loads, capacity, patch_id, _ in chosen:
        banks[bank.id] = bank
        for dst in bank.consumers:
            if dst != "sink" and dst not in getattr(f, "receivers", {}):
                banks[dst].sources[bank.key] = bank.id
        patch = entries[patch_id]
        start = len(f.entities)
        pins[bank.id] = row.emit(f, bank, loads=loads)
        placed = f.entities[start:]
        bill = Counter(e["name"] for e in placed) + module_bill(placed)
        cost = round(sum(prices[k] * count for k, count in bill.items()), 2)
        patch["selectedCost"] = round(patch["selectedCost"] + cost, 2)
        patch["selectedCapacity"] += capacity
        patch["selectedDrills"] += len(loads)
        patch["demand"] += float(bank.rate)
        f.discovery.append(
            dict(
                key=bank.key,
                bank=bank.id,
                x=row.x,
                y=row.y,
                direction=row.direction,
                drills=len(loads),
                prototype=row.drill,
                demand=float(bank.rate),
                weakest=row.weakest,
                capacity=capacity,
                patch=patch["id"],
                modules=sum(map(sum, loads)),
                cost=cost,
            )
        )
    entities = f.entities[initial:]
    drills = [
        [floor(e["x"]), floor(e["y"]), e["direction"] // 4]
        + ([SIZES[e["name"]]] if f.extraction["drill"] == MIXED else [])
        for e in entities
        if e["name"] in SIZES
    ]
    belts = [
        [floor(e["x"]), floor(e["y"]), e["direction"] // 4]
        for e in entities
        if e["name"] not in SIZES
    ]
    f.extraction.update(
        patches=plans,
        selectedCost=round(sum(p["selectedCost"] for p in plans), 2),
        selectedCapacity={
            k: sum(p["selectedCapacity"] for p in plans if p["key"] == k) for k in RAW
        },
        sites=list(f.discovery),
        drills=drills,
        belts=belts,
    )
    return pins


def _cached_rows(templates, mode):
    """Decode only data from the floorplan, without repeating the patch search."""
    result = {}
    for patch in templates:
        layout = patch if mode == "big" else patch[mode + "Layout"]
        for x, y, d, pairs, weakest, *size in layout["tracks"]:
            name = TYPES[mode] if mode != MIXED else (BIG if size[0] == 5 else ELECTRIC)
            result[Row(x, y, d, pairs, weakest, (), name)] = patch["id"]
    return result


def _keepouts(f, banks, sites):
    """Check both possible pin faces, splitter openings, and reserved fluid headers."""
    from .mosaic import bank_width, bounds

    r = f.terrain["radius"]
    mask = np.zeros((2 * r, 2 * r), dtype=bool)

    def block(left, top, right, bottom):
        mask[max(0, top + r) : max(0, bottom + r), max(0, left + r) : max(0, right + r)] = True

    for x, y in f.blocked:
        if -r <= x < r and -r <= y < r:
            mask[y + r, x + r] = True
    for rect in _pin_rects(f.tech, f.outlets, getattr(f, "inlets", {})):
        block(*rect)
    west, bottom = f.origin
    top = bottom
    wet = False
    for key, s in sites.items():
        bank = banks[key]
        lo, hi = bounds(bank)
        y = s.center + (lo if s.flip == 1 else -hi)
        top = min(y, top)
        extra = 3 if bank.pair else 0
        block(s.left - extra - 2, y, s.left + bank_width(bank) + extra + 2, y + hi - lo + 1)
        wet |= f.fluid(bank.key)
    if wet or f.external_refinery:
        end = bottom + (32 if f.external_refinery else 5)
        block(west - 13, top, west, end)
        if f.external_refinery:
            block(west, bottom + 1, west + f.window_width, end)
        else:
            block(west, top, west + 35, top + 27)
    return mask


def _travel(f, banks, sites, bank, row, size):
    """Estimate the path to actual placed pickup pins instead of the core centroid."""
    from .mosaic import bank_width

    dx, dy = STEPS[row.direction]
    x, y = row.x + (size // 2 + 1) * dx, row.y + (size // 2 + 1) * dy
    total = 0
    for dst in bank.consumers:
        if dst == "sink":
            tx, ty = f.outlets[bank.key]
        elif dst in getattr(f, "receivers", {}):
            pin = f.receivers[dst]
            tx, ty = pin["x"], pin["y"]
        else:
            target = banks[dst]
            s = sites[dst]
            w = bank_width(target)
            tx = s.left - 1 if not f.fluid(target.key) and x < s.left + w / 2 else s.left + w
            ty = s.center + s.flip * target.rails[bank.key]
        total += abs(tx - x) + abs(ty - y) + 8 * ((tx - x) * dx + (ty - y) * dy < 0)
    return total


def bind_mines(f, banks, sites):
    """Commit collector sites only once production coordinates are known."""
    report = f.extraction
    if not report.get("provisional"):
        return f.mine_pins
    templates = report["fullPatches"]
    mode = report["drill"]
    old = {entry["bank"]: entry for entry in report["sites"]}
    sources = [banks[k] for k in old]
    report["movedCollectors"] = []
    if not sources:
        report["provisional"] = False
        f.mine_pins = {}
        return f.mine_pins
    mask = _keepouts(f, banks, sites)
    r = f.terrain["radius"]
    occupied = integral(mask)
    conflict = any(mask[y + r, x + r] for x, y in f.occupied)
    conflict |= any(mask[y + r, x + r] for starts in f.mine_pins.values() for x, y, _ in starts)
    prices = _prices(f.tech)
    # Keep the annealed graph and terminal ids. Re-match physical sites to
    # actual consumer coordinates, including each collector's drill size.
    modes = [mode]
    if conflict and report.get("requestedDrill") in (MIXED, "auto"):
        # A provisional mixed run can be blocked while a narrower electric
        # alternative remains legal. Reuse all allowed cached layouts before failing.
        modes.extend(other for other in (MIXED, *TYPES) if other != mode)
    owners = {key: _cached_rows(templates, key) for key in modes}
    names = tuple(dict.fromkeys(row.drill for rows in owners.values() for row in rows))
    profiles, frontiers = _profiles(f, sources, names, prices)

    def travel(bank, row):
        return _travel(f, banks, sites, bank, row, SIZES[row.drill])

    options = []
    for candidate, owner in owners.items():
        solution = _assignment(
            sources,
            owner,
            profiles,
            frontiers,
            None,
            (),
            tuple(report["center"]),
            prices,
            report["objective"],
            obstacles=(occupied, r),
            travel=travel,
        )
        if solution:
            chosen, _, score = solution
            options.append((score, candidate, chosen))
            if candidate == mode:
                break
    if not options:
        if conflict:
            raise ValueError(
                "The placed production rows leave no feasible disjoint drill assignment. Move the factory center or try another placement."
            )
        report["provisional"] = False
        return f.mine_pins
    _, design, chosen = min(options, key=lambda item: item[0])

    def old_row(s):
        return Row(
            s["x"],
            s["y"],
            s["direction"],
            ceil(s["drills"] / 2),
            s["weakest"],
            (),
            s.get("prototype", TYPES.get(mode, BIG)),
        )

    initial = sum(travel(b, old_row(old[b.id])) for b in sources)
    final = sum(travel(b, row) for b, row, *_ in chosen)
    costs = sum(item[-1] for item in chosen)
    savings = initial - final + (report["selectedCost"] - costs) / prices[BELT]
    # Preserve a useful placement when the model predicts only a small gain.
    if not conflict and savings < max(12, initial * 0.25):
        report["provisional"] = False
        return f.mine_pins
    if any(e["name"] not in (BIG, ELECTRIC, BELT, UG, SPLIT) for e in f.entities):
        raise ValueError("Bind mining rows before emitting production entities")
    f.entities.clear()
    f.occupied.clear()
    report["drill"] = design
    report["drillSize"] = 0 if design == MIXED else SIZES[TYPES[design]]
    f.mine_pins = _emit_collectors(f, banks, sources, chosen, templates, prices)
    report["provisional"] = False
    report["movedCollectors"] = [s["bank"] for s in report["sites"] if s != old[s["bank"]]]
    report["bindingReason"] = "collision" if conflict else "feeder length"
    report["travelBefore"] = initial
    report["travelAfter"] = final
    return f.mine_pins


def analyze_patches(tech, terrain, *, resources=RAW, target=(0, 0), progress=None):
    """Explore a survey without synthesizing products or reserving a factory."""
    survey = Survey(tech, terrain, terrain_keepouts(terrain))
    blocked = np.diff(np.diff(survey.land, axis=0), axis=1).astype(bool)
    records, _ = _peak_rows(
        survey,
        blocked,
        target,
        _prices(tech),
        progress,
        resources=tuple(dict.fromkeys(resources)),
    )
    return dict(
        seed=terrain.get("seed"),
        radius=survey.radius,
        capacityScope=_scope("capacity"),
        units="items per minute",
        geometry="integer tile x, y and quarter turns from north. Mixed drill coordinates append footprint size",
        costScope="Nominal raw inputs for drills, speed modules and collector belts, excluding water",
        patches=records,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("terrain", type=Path, help="Nauvis terrain.json survey")
    parser.add_argument(
        "--library", type=Path, default=Path("build/technology/space-age/library.json")
    )
    parser.add_argument("--output", type=Path, default=Path("build/extraction.json"))
    parser.add_argument(
        "--resource", action="append", choices=RAW, help="Only pack these minerals (repeatable)"
    )
    parser.add_argument(
        "--target",
        type=int,
        nargs=2,
        default=(0, 0),
        metavar=("X", "Y"),
        help="Prefer these delivery coordinates for ties",
    )
    args = parser.parse_args()
    if args.output.resolve() in (args.terrain.resolve(), args.library.resolve()):
        parser.error("Choose an output file distinct from the survey and technology files")
    report = analyze_patches(
        Technology.load(args.library),
        json.loads(args.terrain.read_text()),
        resources=args.resource or RAW,
        target=args.target,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    for key in dict.fromkeys(args.resource or RAW):
        patches = [p for p in report["patches"] if p["key"] == key]
        print(
            key,
            len(patches),
            "patches",
            sum(p["mixedCapacity"] for p in patches),
            "mixed items/min,",
            sum(p["capacity"] for p in patches),
            "big drill items/min,",
            sum(p["electricCapacity"] for p in patches),
            "electric drill items/min",
        )
    print(args.output)


if __name__ == "__main__":
    main()
