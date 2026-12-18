"""Direction-aware grid search for isolated runs and balanced branches."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from heapq import heappop, heappush
from itertools import count

from ..structures.search import Tile, step, tiles
from .model import Pin


@dataclass(frozen=True)
class Segment:
    tile: Tile
    turns: int
    role: str | None = None


@dataclass(frozen=True)
class Fork:
    first: Tile
    second: Tile
    turns: int


@dataclass
class Routes:
    runs: list
    cost: int
    retries: int


def distance(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def inside(problem, p):
    return 0 <= p[0] < problem.width and 0 <= p[1] < problem.height


def outward(problem, p):
    x, y = p
    if y == 0:
        return 0
    if y == problem.height - 1:
        return 2
    if x == 0:
        return 3
    if x == problem.width - 1:
        return 1
    return -1


def astar(problem, start, end, occupied, keepouts, buried, reach):
    """State includes entry direction. Jump edges consume two straight tunnel mouths."""
    origin = (start.tile, start.direction)
    if start.tile in occupied or end.tile in occupied:
        return None
    finish = end.direction if end.direction >= 0 else outward(problem, end.tile)
    serial = count()
    todo = [(0, 0, next(serial), origin)]
    costs = {origin: 0}
    previous = {}
    while todo:
        _, cost, _, state = heappop(todo)
        if cost != costs[state]:
            continue
        p, heading = state
        if p == end.tile:
            facing = finish if finish >= 0 else heading
            if facing == -1:
                facing = 0
            if heading != -1 and (heading - facing) % 4 == 2:
                continue
            if end.direction < 0 and step(p, facing) in occupied:
                continue
            path = [Segment(p, facing)]
            while state != origin:
                state, pieces = previous[state]
                path.extend(reversed(pieces))
            if len({s.tile for s in path}) == len(path):
                return tuple(reversed(path)), cost + 10
            continue

        def push(q, d, weight, pieces, base=cost, parent=state):
            key = q, d
            total = base + weight
            if total < costs.get(key, 10**12):
                costs[key] = total
                previous[key] = parent, pieces
                heappush(todo, (total + 10 * distance(q, end.tile), total, next(serial), key))

        for d in range(4):
            if heading != -1 and (heading - d) % 4 == 2:
                continue
            q = step(p, d)
            if inside(problem, q) and q not in occupied:
                push(q, d, 10 + 5 * int(heading not in (-1, d)), (Segment(p, d),))
        if not reach or heading < 0 or p == start.tile or (p, heading % 2) in buried:
            continue
        crossed = False
        for span in range(1, reach + 1):
            other = step(p, heading, span)
            if not inside(problem, other) or other in keepouts or (other, heading % 2) in buried:
                break
            if other in occupied:
                crossed = True
                continue
            if not crossed or other == end.tile:
                continue
            q = step(other, heading)
            if inside(problem, q) and q not in occupied:
                push(
                    q,
                    heading,
                    10 * (span + 1) + 23,
                    (Segment(p, heading, "input"), Segment(other, heading, "output")),
                )
    return None


def branch_groups(nets):
    outgoing = defaultdict(list)
    incoming = defaultdict(list)
    for i, n in enumerate(nets):
        outgoing[n.start].append(i)
        incoming[n.end].append(i)
    result = []
    for pin, group in outgoing.items():
        if len(group) == 1:
            continue
        if len(group) != 2:
            raise ValueError("Fanout requires more than one splitter")
        lanes = []
        for i in group:
            totals = Counter()
            for f in nets[i].flows:
                totals[f.lane] += f.rate
            lanes.append(totals)
        if lanes[0] != lanes[1]:
            raise ValueError("Splitter branches require equal per-lane rates")
        result.append((pin, tuple(group), False))
    for pin, group in incoming.items():
        if len(group) > 2:
            raise ValueError("Fan-in requires more than one merger")
        if len(group) == 2:
            result.append((pin, tuple(group), True))
    return result


def _fork(problem, pin, targets, occupied, terminals, attempt, merge):
    """Reserve splitters from the common end. A merger uses the reverse geometry."""
    choices = []
    directions = range(4) if pin.direction < 0 else ((pin.direction + 2 * merge) % 4,)
    for d in directions:
        for offset in (1, -1):
            for length in range(1, 5):
                turns = (d + 2 * merge) % 4
                prefix = tuple(Segment(step(pin.tile, d, i), turns) for i in range(length))
                a = step(pin.tile, d, length)
                b = step(a, (d + offset) % 4)
                ahead = (step(a, d), step(b, d))
                reserve = {p.tile for p in prefix} | {a, b, *ahead}
                if merge:
                    # Keep a belt off the unused output, even on a later route.
                    reserve.add(step(b, turns))
                if any(not inside(problem, p) or p in occupied for p in reserve):
                    continue
                if (reserve - {pin.tile}) & terminals:
                    continue
                for order in (ahead, ahead[::-1]):
                    score = (
                        sum(distance(p, t.tile) for p, t in zip(order, targets, strict=True))
                        + length * 2
                    )
                    stem = prefix + (Fork(a, b, turns),)
                    choices.append(
                        (
                            score,
                            stem[::-1] if merge else stem,
                            [Pin(p, turns) for p in order],
                            reserve,
                        )
                    )
    if choices:
        choices.sort(key=lambda c: c[0])
        return choices[attempt % len(choices)][1:]


def route(problem, macros, sites, nets, reach, retries=6):
    """Rip up the layout's external wiring on failure, routing blocked nets first."""
    keepouts = {p for b in problem.blocked for p in tiles(b)}
    body = {p for m, s in zip(macros, sites, strict=True) for p in tiles(s.rect(m))}
    # The global router never tunnels through user keepouts or internal cell belts.
    forbidden = body | keepouts
    starts = [n.start.at(macros, sites) for n in nets]
    ends = [n.end.at(macros, sites) for n in nets]
    terminals = {p.tile for p in starts + ends}
    forks = branch_groups(nets)
    if (
        len(terminals) != 2 * len(nets) - len(forks)
        or terminals & forbidden
        or any(not inside(problem, p) for p in terminals)
    ):
        return None
    order = sorted(range(len(nets)), key=lambda i: distance(starts[i].tile, ends[i].tile))
    for attempt in range(retries):
        initial = starts.copy()
        final = ends.copy()
        occupied = set(forbidden)
        reserved = set(terminals)
        prefixes, suffixes = {}, {}
        cost = 0
        for _, group, merge in forks:
            pins, toward = (ends, starts) if merge else (starts, ends)
            choice = _fork(
                problem,
                pins[group[0]],
                [toward[i] for i in group],
                occupied,
                reserved,
                attempt,
                merge,
            )
            if choice is None:
                break
            prefix, entries, area = choice
            occupied.update(area - {p.tile for p in entries})
            reserved.update(area)
            cost += 10 * len(prefix) + 30
            for i, entry in zip(group, entries, strict=True):
                if merge:
                    final[i] = entry
                    suffixes[i] = prefix
                else:
                    initial[i] = entry
                    prefixes[i] = prefix
        else:
            buried = set()
            paths = [None] * len(nets)
            for i in order:
                src, sink = initial[i], final[i]
                blocked = occupied | (reserved - {src.tile, sink.tile})
                result = astar(problem, src, sink, blocked, forbidden, buried, reach)
                if result is None:
                    order = [i] + [k for k in reversed(order) if k != i]
                    break
                pieces, weight = result
                for j, p in enumerate(pieces):
                    occupied.add(p.tile)
                    if p.role == "input":
                        n = distance(p.tile, pieces[j + 1].tile)
                        # Opposite-facing mouths of the same tier can also
                        # auto-pair on revival. Reserve the undirected span.
                        buried.update((step(p.tile, p.turns, d), p.turns % 2) for d in range(n + 1))
                if sink.direction < 0:
                    occupied.add(step(sink.tile, pieces[-1].turns))
                paths[i] = prefixes.get(i, ()) + pieces + suffixes.get(i, ())
                cost += weight
            else:
                return Routes(paths, cost, attempt)
    return None
