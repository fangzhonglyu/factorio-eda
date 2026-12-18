"""Material-aware polishing of already disjoint, directed belt paths."""

from dataclasses import replace
from functools import cache
from itertools import pairwise
from math import floor

from ...coverage import unavailable
from ...optimization import ingredients
from .path import STEPS, _existing, _Grid
from .routes import BELT, UG


def trim_cells(f):
    """Drop cell rails before their first emitter or beyond their final pickup."""
    from .audit import trace

    unused = set()
    trace(f, unused=unused)
    if not unused:
        return []
    removed = [f.entities[i] for i in sorted(unused)]
    f.entities = [e for i, e in enumerate(f.entities) if i not in unused]
    for e in removed:
        f.occupied.remove((floor(e["x"]), floor(e["y"])))
    return removed


def turns(path):
    """Count changes of heading, including those at tunnel mouths."""
    return sum(a[2] != b[2] for a, b in pairwise(path))


def _belt_cost(run, bends, neighbors, center, pipes=None):
    """Prefer fewer bends, proximity to the production core and parallel runs."""
    # Compare average distance to the core. Sharing an edge offsets six
    # tiles of distance, and eliminating a bend offsets twice that amount.
    cost = 12 * bends * len(run)
    for x, y, d, _ in run:
        if center:
            cost += abs(x - center[0]) + abs(y - center[1])
        for dx, dy in (STEPS[(d + 1) % 4], STEPS[(d - 1) % 4]):
            if neighbors.get((x + dx, y + dy)) in (-1, d % 2):
                cost -= 6
            elif pipes is not None and (x + 2 * dx, y + 2 * dy) in pipes:
                # Independent fluid lines need an empty tile between runs.
                cost -= 4
    return cost


def _align_run(path, start, stop, blocked, neighbors, center):
    """Slide surface elbows and doglegs. Keep both boundary tiles fixed."""
    x, y = path[start][:2]
    u, v, outgoing, _ = path[stop]
    incoming = path[start - 1][2]
    segment = path[start:stop]
    bends = turns(path[start - 1 : stop + 1])
    score = _belt_cost(segment, bends, neighbors, center)
    best = segment
    for order in _options(x, y, u, v, len(segment), bends):
        headings = [incoming, *(d for d, _ in order), outgoing]
        trial_bends = sum(a != b for a, b in pairwise(headings))
        if (
            sum(n for _, n in order) != len(segment)
            or any((a - b) % 4 == 2 for a, b in pairwise(headings))
            or trial_bends > bends
        ):
            continue
        a, b = x, y
        trial = []
        for d, n in order:
            dx, dy = STEPS[d]
            for _ in range(n):
                trial.append((a, b, d, None))
                a, b = a + dx, b + dy
        if any(p[:2] in blocked for p in trial):
            continue
        value = _belt_cost(trial, trial_bends, neighbors, center)
        if value < score:
            score, best = value, tuple(trial)
    return best


def production_center(f):
    # Keep distant collectors and power hardware out of the core estimate.
    machines = [e for e in f.entities if e.get("recipe") and not e.get("macro")]
    center = None
    if machines:
        center = tuple(
            (min(e[k] for e in machines) + max(e[k] for e in machines) - 1) / 2 for k in ("x", "y")
        )
    return center


def align_routes(f, nets, paths):
    """Pull paths inward without adding turns, tiles or tunnels to any route."""
    center = production_center(f)
    fixed, incoming, _ = _existing(f, f.tech.entities[UG]["max_distance"])
    blocked = f.occupied | f.blocked | set(incoming)
    neighbors = {p: d % 2 for p, (d, role, _, name) in fixed.items() if name == BELT}
    neighbors.update(
        {(floor(e["x"]), floor(e["y"])): -1 for e in f.entities if e["name"] == "pipe"}
    )
    for net, path in zip(nets, paths, strict=True):
        x, y, d = net.end
        dx, dy = STEPS[d]
        blocked.add((x + dx, y + dy))
        blocked.update(p[:2] for p in path)
        neighbors.update({(x, y): d % 2 for x, y, d, role in path if not role})
    result = []
    for original in paths:
        path = tuple(original)
        for p in path:
            neighbors.pop(p[:2], None)
        # Keep the terminal headings, buried runs and their approaches fixed.
        # Every candidate has exactly the same number of steps, so the next
        # window can be visited using indices from the original walk.
        starts = (
            [1]
            + [i for i in range(2, len(path) - 2) if path[i - 1][2:] != path[i][2:]]
            + [len(path) - 2]
        )
        for j in range(len(starts) - 2):
            for span in (3, 2):
                if j + span >= len(starts):
                    continue
                lo, hi = starts[j], starts[j + span]
                if any(p[3] for p in path[lo : hi + 1]):
                    continue
                # A set difference must not release a hard keepout. Only
                # unreserve the path interior, never an inlet or outlet.
                blocked.difference_update(p[:2] for p in path[lo:hi])
                run = _align_run(path, lo, hi, blocked, neighbors, center)
                if run != path[lo:hi] and any(unavailable(f, x, y) for x, y, _, _ in run):
                    run = path[lo:hi]
                path = path[:lo] + run + path[hi:]
                blocked.update(p[:2] for p in run)
        neighbors.update({(x, y): d % 2 for x, y, d, role in path if not role})
        result.append(path)
    return result


def _buried(path):
    for (x, y, d, role), (u, v, _, _) in pairwise(path):
        if role == "input":
            dx, dy = STEPS[d]
            for i in range(abs(x - u) + abs(y - v) + 1):
                yield x + i * dx, y + i * dy, d % 2


def _line(origin, d, n, blocked, buried, reach, cost):
    """Cover n tiles with normal belts or straight, obstacle-crossing pairs."""
    x, y = origin
    dx, dy = STEPS[d]
    tiles = [(x + i * dx, y + i * dy) for i in range(n)]
    if blocked.isdisjoint(tiles):
        return tuple((*p, d, None) for p in tiles)
    # Work backwards. Each entry stores the cost and the next uncovered
    # tile. A turn at the first tile always needs an ordinary belt.
    best = {n: (0, n)}
    for i in reversed(range(n)):
        if tiles[i] in blocked:
            continue
        if i + 1 in best:
            best[i] = best[i + 1][0] + cost[0], i + 1
        if i == 0:
            continue
        crossing = False
        for j in range(i, min(i + reach + 1, n)):
            if (*tiles[j], d % 2) in buried:
                break
            if tiles[j] in blocked:
                crossing = True
            elif crossing and j + 1 in best:
                candidate = best[j + 1][0] + cost[1], j + 1
                if i not in best or candidate < best[i]:
                    best[i] = candidate
    if 0 not in best:
        return None
    devices = []
    i = 0
    while i < n:
        j = best[i][1]
        if j == i + 1:
            devices.append((*tiles[i], d, None))
        else:
            devices.append((*tiles[i], d, "input"))
            devices.append((*tiles[j - 1], d, "output"))
        i = j
    return tuple(devices)


def _metrics(path, cost):
    pairs = sum(role == "input" for _, _, _, role in path)
    items = (len(path) - 2 * pairs) * cost[0] + pairs * cost[1]
    travel = 1 + sum(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in pairwise(path))
    return items, travel, turns(path), pairs


def _options(x, y, u, v, length, turns):
    """Straight lines, either elbow, then movable middle segments."""
    legs = []
    if x != u:
        legs.append((1 if u > x else 3, abs(u - x)))
    if y != v:
        legs.append((2 if v > y else 0, abs(v - y)))
    yield legs
    if len(legs) > 1:
        yield legs[::-1]
    if turns < 2:
        return
    for step, across, east, west, d in (
        (u - x, abs(v - y), 1, 3, 2 if v > y else 0),
        (v - y, abs(u - x), 2, 0, 1 if u > x else 3),
    ):
        if not across:
            continue
        slack = (length - across - abs(step)) // 2
        for middle in range(min(0, step) - slack, max(0, step) + slack + 1):
            if middle and step != middle:
                yield (
                    (east if middle > 0 else west, abs(middle)),
                    (d, across),
                    (east if step > middle else west, abs(step - middle)),
                )


def _shortcuts(path, blocked, buried, reach, cost):
    # Freeze both pins and the first and last two exposed belt tiles.
    exposed = [i for i, p in enumerate(path) if p[3] is None]
    if len(exposed) < 5:
        return path
    start, stop = exposed[1] + 1, exposed[-2]
    corners = [start]
    corners.extend(i for i in range(start + 1, stop) if path[i - 1][2] != path[i][2])
    corners.append(stop)

    @cache
    def line(p, d, n):
        return _line(p, d, n, blocked, buried, reach, cost)

    # Process from the tail so accepted shortcuts do not invalidate any
    # earlier corner indices. Test straight and both Manhattan elbows.
    end = len(corners) - 1
    while end:
        j = corners[end]
        u, v, outgoing, _ = path[j]
        next_end = end - 1
        for k in range(end):
            i = corners[k]
            x, y = path[i][:2]
            incoming = path[i - 1][2]
            old = _metrics(path[i - 1 : j + 1], cost)
            best = old
            accepted = None
            for order in _options(x, y, u, v, old[1] - 2, old[2]):
                if (incoming - order[0][0]) % 4 == 2 or (outgoing - order[-1][0]) % 4 == 2:
                    continue
                p = x, y
                replacement = ()
                for d, n in order:
                    run = line(p, d, n)
                    if run is None:
                        break
                    replacement += run
                    dx, dy = STEPS[d]
                    p = p[0] + n * dx, p[1] + n * dy
                else:
                    part = path[i - 1 : i] + replacement + path[j : j + 1]
                    new = _metrics(part, cost)
                    if new >= best or any(a > b for a, b in zip(new, old, strict=True)):
                        continue
                    candidate = path[:i] + replacement + path[j:]
                    if len({p[:2] for p in candidate}) != len(candidate):
                        continue
                    spans = list(_buried(candidate))
                    if len(set(spans)) != len(spans):
                        continue
                    best, next_end, accepted = new, k, candidate
            if accepted:
                path = accepted
                break
        end = next_end
    return path


def _prices(f):
    def solids(name):
        bill = ingredients(f.tech, {name: 1})
        return sum(v for k, v in bill.items() if k not in f.tech.fluids)

    # Integer costs preserve the exact nominal ingredient ratio.
    belt = solids(BELT)
    ratio = 2 * solids(UG) / belt
    return (ratio.denominator, ratio.numerator), belt / ratio.denominator


def trim(f, nets, paths):
    """Keep all pins fixed and monotonically reduce costs before belt placement."""
    cost, _ = _prices(f)
    reach = f.tech.entities[UG]["max_distance"]
    _, incoming, buried = _existing(f, reach)
    hard = f.occupied | f.blocked | set(incoming)
    paths = [tuple(p) for p in paths]
    taken = set()
    for net, path in zip(nets, paths, strict=True):
        x, y, d = net.end
        dx, dy = STEPS[d]
        hard.add((x + dx, y + dy))
        taken.update(p[:2] for p in path)
        buried.update(_buried(path))
    for i, path in enumerate(paths):
        if len(path) < 5:
            continue
        taken.difference_update(p[:2] for p in path)
        buried.difference_update(_buried(path))
        result = _shortcuts(path, hard | taken, buried, reach, cost)
        if result != path and (
            any(unavailable(f, x, y) for x, y, _, _ in result)
            or any(unavailable(f, x, y) for x, y, _ in _buried(result))
        ):
            result = path
        paths[i] = result
        taken.update(p[:2] for p in result)
        buried.update(_buried(result))
    return paths


def _pieces(grid, path):
    """Convert physical entities to the router's indivisible straight crossings."""
    for i, (x, y, d, role) in enumerate(path):
        if role == "output":
            continue
        span = 0
        if role == "input":
            u, v = path[i + 1][:2]
            span = abs(x - u) + abs(y - v)
        yield grid.index(x, y), d, span


def _repack(grid, net, pieces, price):
    """Minimize the bill on a fixed walk, including the runs right up to its pins.

    A state is the next tile to cover. Use a surface belt or jump across a
    straight interval, consuming both mouths and the intervening buried layer.
    No mouth may turn. A crossing may grow into a neighbouring straight run
    or replace several shorter pairs, but never tunnels under an empty field.
    """
    walk = []
    for p, d, span in pieces:
        walk.extend((p + i * grid.step[d], d, i < span) for i in range(span + 1))
    n = len(walk)
    # The two pins are reserved by this net. Every other hard or in-use
    # tile must be crossed underground, including another route's terminals.
    free = [not grid.hard[p] and not grid.usage[p] for p, _, _ in walk]
    free[0] = free[-1] = True
    start = (
        net.tunnel_start
        and walk[0][1] == net.start[2]
        and all(source[0] == net.start[2] for source in grid.incoming[net.start[:2]])
    )
    best = {n: (0, 0, n)}
    for i in reversed(range(n)):
        if not free[i]:
            continue
        p, d, was_buried = walk[i]
        if i + 1 in best:
            cost, pairs, _ = best[i + 1]
            best[i] = cost + price[0], pairs, i + 1
        if (i == 0 and not start) or (i > 0 and walk[i - 1][1] != d):
            continue
        crossing = was_buried
        layer = grid.size * (1 + d % 2)
        for j in range(i, min(n, i + grid.reach + 1)):
            t, direction, tunnel = walk[j]
            if direction != d or grid.hard[layer + t] or grid.usage[layer + t]:
                break
            if crossing and j >= i + 2 and free[j] and j + 1 in best:
                if j == n - 1 and not net.tunnel_end:
                    break
                cost, pairs, _ = best[j + 1]
                option = cost + price[1], pairs + 1, j + 1
                if i not in best or option < best[i]:
                    best[i] = option
            crossing |= tunnel or not free[j]
    if 0 not in best:
        return pieces
    result = []
    i = 0
    while i < n:
        j = best[i][2]
        result.append((*walk[i][:2], j - i - 1))
        i = j
    # A walk can cross itself on different layers. Repacking may not
    # merge those layers into a self-intersection.
    used = grid.resources(result)
    return result if len(set(used)) == len(used) else pieces


def _elbow(grid, run, price):
    """Price all monotone paths through a window around a costly crossing.

    Arrival heading is part of each state. An ordinary belt may turn, an
    underground pair must enter and exit straight. The two boundary tiles
    remain ordinary belts pointing in their original directions.
    """
    start, first, _ = run[0]
    target, last, _ = run[-1]
    x, y = grid.xy(start)
    u, v = grid.xy(target)
    if x == u or y == v:
        return run
    horizontal = 1 if x < u else 3
    vertical = 2 if y < v else 0
    w, h = abs(x - u), abs(y - v)
    if first not in (horizontal, vertical):
        return run
    step = grid.step
    hard, used = grid.hard, grid.usage
    # Row-major traversal in the direction of travel is topological.
    # Optimize construction first, then pair count and bends.
    states = {start: {first: (0, 0, 0)}}
    parent = {}
    for j in range(h + 1):
        p = start + j * step[vertical]
        for i in range(w + 1):
            if p in states and p != target:
                for d, room in ((horizontal, w - i), (vertical, h - j)):
                    if not room or (p == start and d != first):
                        continue
                    delta = step[d]
                    q = p + delta
                    if q == target or not (hard[q] or used[q]):
                        before = min(states[p], key=lambda a: (states[p][a], a != d))
                        cost, pairs, turns = states[p][before]
                        trial = cost + price[0], pairs, turns + (before != d)
                        dest = states.setdefault(q, {})
                        if d not in dest or trial < dest[d]:
                            dest[d] = trial
                            parent[q, d] = p, before, 0
                    if p == start or room < 3 or d not in states[p]:
                        continue
                    layer = grid.size * (1 + d % 2)
                    crossing = False
                    cost, pairs, turns = states[p][d]
                    trial = cost + price[1], pairs + 1, turns
                    for span in range(min(room, grid.reach + 1)):
                        mouth = p + span * delta
                        if hard[layer + mouth] or used[layer + mouth]:
                            break
                        if hard[mouth] or used[mouth]:
                            crossing = True
                        elif crossing:
                            q = mouth + delta
                            if q != target and (hard[q] or used[q]):
                                continue
                            dest = states.setdefault(q, {})
                            if d not in dest or trial < dest[d]:
                                dest[d] = trial
                                parent[q, d] = p, d, span
            p += step[horizontal]
    if target not in states:
        return run
    best = None
    for incoming, (cost, pairs, turns) in states[target].items():
        if (incoming - last) % 4 != 2:
            option = cost + price[0], pairs, turns + (incoming != last), incoming
            if best is None or option < best:
                best = option
    if best is None:
        return run
    p, d = target, best[-1]
    result = [run[-1]]
    while p != start:
        p, before, span = parent[p, d]
        result.append((p, d, span))
        d = before
    result.reverse()
    return result


def _windows(grid, run, price, radius):
    """Revisit expensive short tunnels while preserving the rest of the path."""
    i = len(run) - 1
    while i > 0:
        span = run[i][2]
        if not span or span == grid.reach:
            i -= 1
            continue
        lo, hi = max(0, i - radius), min(len(run) - 1, i + radius)
        while lo < i and run[lo][2]:
            lo += 1
        while hi > i and run[hi][2]:
            hi -= 1
        if lo < i < hi:
            window = run[lo : hi + 1]
            candidate = _elbow(grid, window, price)
            if candidate is not window:
                old = _metrics(tuple(grid.tiles(window)), price)
                new = _metrics(tuple(grid.tiles(candidate)), price)
                if new[0] < old[0] and new[3] <= old[3] and new[2] <= old[2] + 2:
                    changed = run[:lo] + candidate + run[hi + 1 :]
                    used = grid.resources(changed)
                    if len(set(used)) == len(used):
                        run = changed
                        i = lo
        i -= 1
    return run


def clean_routes(f, nets, paths):
    """Remove detours and consolidate crossings against the other finished routes."""
    price, scale = _prices(f)
    paths = [tuple(path) for path in paths]
    f.cleanup = dict(beltsRemoved=0, pairsRemoved=0, tilesSaved=0, costSaved=0)
    if not paths:
        return paths
    # Include excursions outside the bounding box of the terminal set.
    xs, ys = zip(*(p[:2] for net in nets for p in (net.start, net.end)), strict=True)
    left, right, top, bottom = min(xs), max(xs), min(ys), max(ys)
    margin = max(
        max(8, left - x, x - right, top - y, y - bottom) for path in paths for x, y, *_ in path
    )
    grid = _Grid(f, nets, margin)
    runs = [list(_pieces(grid, path)) for path in paths]
    for run in runs:
        for p in grid.resources(run):
            grid.usage[p] += 1
    saved = 0
    for i, (net, path, run) in enumerate(zip(nets, paths, runs, strict=True)):
        old = best = _metrics(path, price)
        x, y, _ = net.start
        u, v, _ = net.end
        detour = old[1] - abs(x - u) - abs(y - v) - 1
        if not detour and not old[3]:
            continue
        for p in grid.resources(run):
            grid.usage[p] -= 1
        candidates = [run]
        if detour:
            # Keep the *actual* start heading, including a negotiated flexible turn.
            fixed = replace(
                net,
                start=tuple(path[0][:3]),
                flexible_start=False,
                tunnel_start=net.tunnel_start and path[0][2] == net.start[2],
            )
            route = grid.find(fixed, 10**6, min(8, detour // 2), budget=[2048])
            if route and not any(grid.usage[p] for p in grid.resources(route)):
                candidates.append(route)
        for candidate in candidates:
            if any(span for _, _, span in candidate):
                candidate = _repack(grid, net, candidate, price)
                # Repair the local elbow first, then allow its neighbouring
                # bends to move as a group without a whole-net search.
                for radius in (10, 20):
                    candidate = _windows(grid, candidate, price, radius)
            result = tuple(grid.tiles(candidate))
            score = _metrics(result, price)
            if score < best and score[1] <= old[1] and score[3] <= old[3]:
                best, paths[i], runs[i] = score, result, candidate
        for p in grid.resources(runs[i]):
            grid.usage[p] += 1
        saved += old[0] - best[0]
        f.cleanup["tilesSaved"] += old[1] - best[1]
        f.cleanup["pairsRemoved"] += old[3] - best[3]
        f.cleanup["beltsRemoved"] += len(path) - len(paths[i])
    f.cleanup["costSaved"] = round(float(scale * saved), 3)
    return paths
