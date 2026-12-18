"""Forecast and measure competing claims on the router's physical grid."""

from collections import Counter
from copy import copy
from heapq import heappop, heappush

import numpy as np

from .path import STEPS, _Grid
from .trim import _buried


def _bin(x, y, pitch):
    return x // pitch * pitch, y // pitch * pitch


def _capacity(nets, pitch, blocked, buried, reach, coverage=None):
    """Budget open surface slots and bridgeable obstacles on each tunnel axis."""
    pins = [p for n in nets for p in (n.start, n.end)]
    xs, ys, _ = zip(*pins, strict=True)
    x0, y0 = _bin(min(xs) - 42 - reach, min(ys) - 42 - reach, pitch)
    x1, y1 = _bin(max(xs) + 42 + reach, max(ys) + 42 + reach, pitch)
    shape = (y1 - y0 + pitch, x1 - x0 + pitch)
    usable = coverage.window(x0, y0, shape[1], shape[0]) if coverage else np.ones(shape, dtype=bool)
    surface = usable.copy()
    for x, y in blocked:
        if x0 <= x < x1 + pitch and y0 <= y < y1 + pitch:
            surface[y - y0, x - x0] = False
    capacity = surface.astype(np.uint8)
    for axis in (0, 1):
        free = usable.copy()
        for x, y, d in buried:
            if d == axis and x0 <= x < x1 + pitch and y0 <= y < y1 + pitch:
                free[y - y0, x - x0] = False
        # At a blocked site, how far to the nearest free surface in each
        # direction without crossing a same-axis reserved underground span?
        index = np.arange(shape[axis], dtype=np.int32).reshape((-1, 1) if axis == 0 else (1, -1))
        a = np.maximum.accumulate(
            np.where(~free, index + reach + 1, np.where(surface, index, -reach - 1)), axis=axis
        )
        b = np.flip(
            np.minimum.accumulate(
                np.flip(
                    np.where(
                        ~free, index - reach - 1, np.where(surface, index, shape[axis] + reach)
                    ),
                    axis,
                ),
                axis=axis,
            ),
            axis,
        )
        capacity += (~surface) & free & (a < index) & (index < b) & (b - a <= reach)
    totals = capacity.reshape(shape[0] // pitch, pitch, shape[1] // pitch, pitch).sum(axis=(1, 3))
    return {
        (x0 + i * pitch, y0 + j * pitch): float(value) / pitch
        for j, row in enumerate(totals)
        for i, value in enumerate(row)
    }


def _coarse(net, pitch, capacity, load):
    """For long or difficult connections, negotiate a multi-turn path in the bin graph."""
    start = _bin(*net.start[:2], pitch)
    goal = _bin(*net.end[:2], pitch)
    cost = {start: 0}
    parents = {start: None}
    todo = [(0, 0, start)]
    while todo:
        _, paid, p = heappop(todo)
        if cost[p] != paid:
            continue
        if p == goal:
            while p is not None:
                yield p
                p = parents[p]
            return
        for dx, dy in STEPS:
            q = p[0] + dx * pitch, p[1] + dy * pitch
            if q not in capacity:
                continue
            pressure = (load[q] + 1) / max(0.25, capacity[q])
            alt = paid + 1 + pressure**2
            if alt < cost.get(q, float("inf")):
                parents[q] = p
                cost[q] = alt
                dist = (abs(q[0] - goal[0]) + abs(q[1] - goal[1])) / pitch
                heappush(todo, (alt + dist, alt, q))


def _usage(path, pitch):
    for x, y, *_ in path:
        yield _bin(x, y, pitch)
    for x, y, _ in _buried(path):
        yield _bin(x, y, pitch)


def _metrics(load, capacity, contention, pitch):
    tiles = [
        [x, y, round(load[x, y], 3), capacity.get((x, y), pitch), contention[x, y]]
        for x, y in sorted(load.keys() | contention.keys())
    ]
    return dict(
        pitch=pitch,
        tiles=tiles,
        peak=round(max((d / max(c, 0.25) for _, _, d, c, _ in tiles), default=0), 3),
        congested=sum(d > c for _, _, d, c, _ in tiles),
        contested=sum(contention.values()),
    )


def hotspots(estimate, limit=12):
    """Return the most contested tracks as weighted keep-clear regions for placement."""
    regions = []
    for x, y, demand, capacity, conflicts in estimate["tiles"]:
        if conflicts or demand > capacity:
            weight = min(6.0, conflicts**0.5 + 2 * max(0, demand - capacity))
            regions.append((x, y, estimate["pitch"], weight))
    return sorted(regions, key=lambda r: -r[3])[:limit]


def forecast(f, nets, pitch, blocked, buried, reach, guard):
    """A bounded first pass uses the same pins, tunnels and direction rules as routing."""
    capacity = (
        _capacity(nets, pitch, blocked, buried, reach, getattr(f, "coverage", None)) if nets else {}
    )
    shadow = copy(f)
    shadow.blocked = f.blocked | guard
    try:
        grid = _Grid(shadow, nets, 42) if nets else None
    except ValueError:  # Bad contacts are reported by the caller, still show estimated demand.
        grid = None
    load = Counter()
    contention = Counter()
    detailed = length = 0
    for net in nets:
        x, y, _ = net.start
        u, v, _ = net.end
        travel = abs(x - u) + abs(y - v) + 1
        length += travel
        # A long search may otherwise take as long as the detailed router.
        # Budget expansions independently, so short connections stay exact.
        pieces = None
        if grid:
            budget = [min(8000, 1800 + travel * 40)]
            for margin in (12, 24, 42):
                pieces = grid.find(net, 18, margin, budget=budget)
                if pieces or not budget[0]:
                    break
        if pieces:
            detailed += 1
            for k in grid.resources(pieces):
                cell = _bin(*grid.xy(k % grid.size), pitch)
                load[cell] += 1 / pitch
                grid.usage[k] += 1
                if grid.usage[k] == 2:
                    contention[cell] += 1
        else:
            cells = list(_coarse(net, pitch, capacity, load))
            contribution = min(1, travel / pitch / max(1, len(cells)))
            for cell in cells:
                load[cell] += contribution
    return dict(
        **_metrics(load, capacity, contention, pitch),
        model="directed-v1",
        manhattan=length,
        probed=detailed,
        coarse=len(nets) - detailed,
        capacity=[[x, y, v] for (x, y), v in capacity.items()],
    )


def measured(connections, events, estimate):
    """Count final paths once, separately retaining every contested cell per round."""
    pitch = estimate["pitch"]
    capacity = {(x, y): c for x, y, c in estimate.get("capacity", [])}
    if not capacity:
        capacity = {(x, y): c for x, y, _, c, *_ in estimate["tiles"]}
    load = Counter()
    for _, path in connections:
        for pos in _usage(path, pitch):
            load[pos] += 1 / pitch
    history = Counter(
        _bin(x, y, pitch) for e in events if e["kind"] == "conflicts" for x, y, _ in e["conflicts"]
    )
    return _metrics(load, capacity, history, pitch)
