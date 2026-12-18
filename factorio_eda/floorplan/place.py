"""Seeded simulated annealing over legal macro poses with directional pin costs."""

from collections import Counter
from math import exp
from random import Random

from ..problem import Rect
from ..structures.search import step
from .model import Site
from .router import branch_groups, distance, inside


def _near(box, p):
    return box.x <= p[0] < box.x + box.width and box.y <= p[1] < box.y + box.height


def _fits(problem, m, pose, others):
    box = pose.rect(m)
    if (
        box.x < 0
        or box.y < 0
        or box.x + box.width > problem.width
        or box.y + box.height > problem.height
    ):
        return False
    if m.patch:
        a = m.patch
        if (
            box.x < a.x
            or box.y < a.y
            or box.x + box.width > a.x + a.width
            or box.y + box.height > a.y + a.height
        ):
            return False
    if any(box.overlaps(o) for o in problem.blocked):
        return False
    margin = Rect(box.x - 1, box.y - 1, box.width + 2, box.height + 2)
    if any(margin.overlaps(o) for o in others):
        return False
    if any(_near(margin, p.tile) for p in (*problem.supplies, *problem.targets)):
        return False
    if not m.patch and any(box.overlaps(p.area) for p in problem.patches):
        return False
    return True


def _centers(problem, macros, nets):
    centers = [(problem.width // 2, problem.height // 2)] * len(macros)
    for _ in range(6):
        for i, m in enumerate(macros):
            if m.patch:
                centers[i] = (m.patch.x + m.patch.width // 2, m.patch.y + m.patch.height // 2)
                continue
            neighbors = []
            for n in nets:
                if n.start.index == i or n.end.index == i:
                    other = n.end if n.start.index == i else n.start
                    neighbors.append(
                        other.pin.tile if other.index is None else centers[other.index]
                    )
            if neighbors:
                centers[i] = tuple(sum(axis) // len(axis) for axis in zip(*neighbors, strict=True))
    return centers


def _seed(problem, macros, centers, rng, trial):
    sites = [None] * len(macros)
    others = []
    order = sorted(
        range(len(macros)),
        key=lambda i: (macros[i].patch is None, -macros[i].size[0] * macros[i].size[1]),
    )
    for i in order:
        m = macros[i]
        choices = []
        for turns in range(4):
            b = Site(0, 0, turns).rect(m)
            region = m.patch or Rect(0, 0, problem.width, problem.height)
            x0, y0 = region.x, region.y
            x1 = x0 + region.width - b.width
            y1 = y0 + region.height - b.height
            if x0 > x1 or y0 > y1:
                continue
            for _ in range(70):
                s = Site(rng.randint(x0, x1), rng.randint(y0, y1), turns)
                if _fits(problem, m, s, others):
                    d = distance((s.x + b.width // 2, s.y + b.height // 2), centers[i])
                    choices.append((d + rng.random() * (1 + trial * 3), s))
        if not choices:
            return None
        site = min(choices, key=lambda z: z[0])[1]
        sites[i] = site
        others.append(site.rect(m))
    return tuple(sites)


def _intersects(a, b, r):
    return (
        min(a[0], b[0]) < r.x + r.width
        and max(a[0], b[0]) >= r.x
        and min(a[1], b[1]) < r.y + r.height
        and max(a[1], b[1]) >= r.y
    )


def score(problem, macros, sites, nets, forks):
    """Estimate both Manhattan elbows and count demand in four-tile bins."""
    boxes = [s.rect(m) for m, s in zip(macros, sites, strict=True)]
    obstacles = boxes + list(problem.blocked)
    taken = set()
    bins = Counter()
    cost = 0
    sources = {n.start for n in nets}
    for end in sources | {n.end for n in nets}:
        pin = end.at(macros, sites)
        if (
            pin.tile in taken
            or not inside(problem, pin.tile)
            or any(_near(r, pin.tile) for r in obstacles)
        ):
            return None
        taken.add(pin.tile)
        if pin.direction >= 0:
            direction = pin.direction if end in sources else (pin.direction + 2) % 4
            for i in range(1, 4 if end in forks else 2):
                p = step(pin.tile, direction, i)
                if not inside(problem, p) or any(_near(r, p) for r in obstacles):
                    cost += 35
    for n in nets:
        a = n.start.at(macros, sites).tile
        b = n.end.at(macros, sites).tile

        def via(c, a=a, b=b):
            return sum(1 for r in obstacles if _intersects(a, c, r) or _intersects(c, b, r))

        c = min(((a[0], b[1]), (b[0], a[1])), key=via)
        cost += distance(a, b) + 10 * via(c)
        for u, v in ((a, c), (c, b)):
            axis = int(u[0] == v[0])
            for k in range(min(u[axis], v[axis]) // 4, max(u[axis], v[axis]) // 4 + 1):
                bins[axis, k, u[1 - axis] // 4] += 1
    cost += sum(8 * max(0, n - 2) ** 2 for n in bins.values())
    return cost


def _move(problem, macros, sites, rng):
    i = rng.randrange(len(macros))
    m, s = macros[i], sites[i]
    move = rng.randrange(10)
    result = list(sites)
    if move < 6:
        scale = rng.choice((1, 2, 4, 8))
        result[i] = Site(
            s.x + rng.randint(-scale, scale), s.y + rng.randint(-scale, scale), s.turns
        )
    elif move < 9:
        b = s.rect(m)
        r = (s.turns + rng.randrange(1, 4)) % 4
        new = Site(0, 0, r).rect(m)
        result[i] = Site(s.x + (b.width - new.width) // 2, s.y + (b.height - new.height) // 2, r)
    else:
        j = rng.randrange(len(macros))
        result[i], result[j] = result[j], result[i]
    if tuple(result) == sites:
        return None
    boxes = [p.rect(macros[k]) for k, p in enumerate(result)]
    for k, p in enumerate(result):
        if p != sites[k] and not _fits(problem, macros[k], p, boxes[:k] + boxes[k + 1 :]):
            return None
    return tuple(result)


def anneal(problem, macros, nets, options, probe=None):
    """Keep the greedy seed for an actual-routing comparison and possible fallback."""
    rng = Random(options.seed)
    centers = _centers(problem, macros, nets)
    forks = {p for p, _, _ in branch_groups(nets)}
    for trial in range(12):
        sites = _seed(problem, macros, centers, rng, trial)
        if (
            sites is not None
            and (initial := score(problem, macros, sites, nets, forks)) is not None
        ):
            break
    else:
        return [], {}
    current = initial
    best = initial
    visited = {sites: current}
    trace = [[0, initial]]
    accepted = 0
    probed = set()
    failures = 0
    interval = max(1, options.iterations // max(1, options.placements))
    for i in range(options.iterations):
        if probe and i % interval == 0 and len(probed) < options.placements:
            sample = min((p for p in visited if p not in probed), key=visited.get, default=None)
            if sample is not None:
                probed.add(sample)
                if not probe(sample, visited[sample]):
                    # Restart from a different legal location on detailed failure.
                    failures += 1
                    fresh = _seed(problem, macros, centers, rng, failures)
                    if (
                        fresh is not None
                        and (v := score(problem, macros, fresh, nets, forks)) is not None
                    ):
                        sites, current = fresh, v
                        visited[sites] = v
                        if current < best:
                            best = current
                            trace.append([i + 1, best])
        proposal = _move(problem, macros, sites, rng)
        if proposal is None:
            continue
        cost = score(problem, macros, proposal, nets, forks)
        if cost is None:
            continue
        t = 18 * 0.02 ** (i / max(1, options.iterations - 1))
        if cost <= current or rng.random() < exp((current - cost) / t):
            sites, current = proposal, cost
            visited[sites] = current
            accepted += 1
            if current < best:
                best = current
                trace.append([i + 1, best])
    ranked = sorted(visited, key=visited.get)
    choices = [] if probed else [next(iter(visited))]
    for p in ranked:
        if (
            p not in probed
            and p not in choices
            and len(choices) + len(probed) < options.placements + 1
        ):
            choices.append(p)
    return [(s, visited[s]) for s in choices], {
        "initial": initial,
        "best": min(visited.values()),
        "accepted": accepted,
        "trace": trace,
        "restarts": failures,
    }
