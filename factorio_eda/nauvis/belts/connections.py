"""Polish the physical pipe graph without moving any sockets or changing its branches."""

from collections import deque
from itertools import pairwise
from math import floor

from ...coverage import unavailable
from ...database import Pose, fluid_ports
from .audit import pipe_graph
from .path import STEPS
from .routes import BELT
from .trim import _belt_cost, _options, production_center, turns


def report():
    return dict(
        removed=0,
        beltsRemoved=0,
        pipesRemoved=0,
        aligned=0,
        beltsAligned=0,
        pipesAligned=0,
        turnsSaved=0,
        downgraded=0,
        downgrades=[],
    )


def _tile(e):
    return floor(e["x"]), floor(e["y"])


def _network(f):
    pipes = {_tile(e): e for e in f.entities if e["name"] in ("pipe", "pipe-to-ground")}
    info = {
        p: (e["fluid"], e["direction"] // 4 if e["name"] == "pipe-to-ground" else None)
        for p, e in pipes.items()
    }
    return pipes, pipe_graph(f, info)


def _contacts(f):
    fixed = {tuple(p) for p in (*f.inlets.values(), *f.outlets.values())}
    for e in f.entities:
        if e["name"] in ("pipe", "pipe-to-ground"):
            if any(e.get(k) for k in ("inlet", "terminal", "macro", "control_behavior")):
                fixed.add(_tile(e))
            continue
        # Reserve even unused sockets, otherwise a new elbow can inadvertently
        # join another machine's fluid box.
        proto = f.tech.entities[e["name"]]
        if "fluid_boxes" in proto or any(k.endswith("fluid_box") for k in proto):
            pose = Pose(int(e["x"] * 2), int(e["y"] * 2), e["direction"] // 4)
            for port in fluid_ports(proto, pose):
                dx, dy = STEPS[port.turns]
                x, y = map(floor, port.position)
                fixed.add((x + dx, y + dy))
    return fixed


def prune_pipes(f):
    """Peel dead branches back to the nearest junction or public contact."""
    pipes, graph = _network(f)
    if not pipes:
        return []
    fixed = _contacts(f)
    # A public socket on one mouth also needs its partner, even if there
    # are no other entities at the far end (e.g. a nested module).
    for p in fixed.intersection(pipes):
        if pipes[p]["name"] == "pipe-to-ground":
            fixed.update(q for q in graph[p] if pipes[q]["name"] == "pipe-to-ground")
    queue = deque(p for p, n in graph.degree if n <= 1 and p not in fixed)
    while queue:
        p = queue.popleft()
        if p not in graph:
            continue
        queue.extend(q for q in graph[p] if graph.degree[q] <= 2 and q not in fixed)
        graph.remove_node(p)
    dead = pipes.keys() - graph.nodes
    if not dead:
        return []
    gone = [pipes[p] for p in sorted(dead)]
    f.entities = [e for e in f.entities if _tile(e) not in dead]
    f.occupied.difference_update(dead)
    return gone


def _runs(graph, pipes, fixed):
    """The interior of a movable run has degree two and no fixed contacts."""
    anchors = {p for p, n in graph.degree if n != 2 or p in fixed or pipes[p]["name"] != "pipe"}
    for start in sorted(anchors):
        if pipes[start]["name"] != "pipe":
            continue
        for p in graph[start]:
            run = [start, p]
            while p not in anchors:
                p = next(q for q in graph[p] if q != run[-2])
                run.append(p)
            if p > start and pipes[p]["name"] == "pipe" and len(run) >= 4:
                yield run


def _best_run(f, run, pipes, fixed, blocked, neighbors, center):
    """Only replace the interior. Its sole contacts must be its two ends."""
    original = [(*a, STEPS.index((b[0] - a[0], b[1] - a[1])), None) for a, b in pairwise(run)]
    bends = turns(original)
    if not bends:
        return run, 0
    parallel = pipes.keys() - set(run)
    score = _belt_cost(original, bends, neighbors, center, parallel)
    best, saved = run, 0
    old = set(run[1:-1])
    for order in _options(*run[0], *run[-1], len(original), bends):
        if len(order) > bends + 1 or sum(n for _, n in order) != len(original):
            continue
        x, y = run[0]
        trial = []
        for d, n in order:
            dx, dy = STEPS[d]
            for _ in range(n):
                trial.append((x, y, d, None))
                x, y = x + dx, y + dy
        value = _belt_cost(trial, len(order) - 1, neighbors, center, parallel)
        if value >= score:
            continue
        points = [p[:2] for p in trial] + [run[-1]]
        proposed = set(points)
        if len(proposed) != len(points):
            continue
        if any(
            (x, y) in fixed or ((x, y) not in old and ((x, y) in blocked or unavailable(f, x, y)))
            for x, y in points[1:-1]
        ):
            continue
        # A third neighbour would add a branch or mix unrelated fluids.
        if any(
            sum(
                (x + dx, y + dy) in proposed
                or ((x + dx, y + dy) in pipes and (x + dx, y + dy) not in old)
                for dx, dy in STEPS
            )
            != 2
            for x, y in points[1:-1]
        ):
            continue
        score, best, saved = value, points, bends - len(order) + 1
    return best, saved


def align_pipes(f, paths=()):
    """Move untapped elbows alongside belts without adding tiles, contact or turns."""
    pipes, graph = _network(f)
    if not pipes:
        return 0, 0
    fixed = _contacts(f)
    blocked = f.blocked | f.occupied | getattr(f, "sockets", set())
    neighbors = {_tile(e): e["direction"] // 4 % 2 for e in f.entities if e["name"] == BELT}
    for path in paths:
        blocked.update(p[:2] for p in path)
        neighbors.update({(x, y): d % 2 for x, y, d, role in path if not role})
    center = production_center(f)
    changed = saved = 0
    for run in list(_runs(graph, pipes, fixed)):
        replacement, turns_saved = _best_run(f, run, pipes, fixed, blocked, neighbors, center)
        if replacement == run:
            continue
        src, dst = run[1:-1], replacement[1:-1]
        parts = [pipes.pop(p) for p in src]
        for points in (blocked, f.occupied):
            points.difference_update(src)
            points.update(dst)
        for p, e in zip(dst, parts, strict=True):
            e.update(x=p[0] + 0.5, y=p[1] + 0.5)
            pipes[p] = e
        changed += 1
        saved += turns_saved
    return changed, saved
