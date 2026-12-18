"""Shape search by machine contact, followed by perimeter access and repetition."""

from collections import defaultdict, deque
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations, product
from math import ceil

from ..database import Material
from ..database.geometry import bounds
from ..database.routing import DIRECTIONS
from ..problem import Rect
from .groups import Motif, Network

Tile = tuple[int, int]


def tiles(box: Rect):
    return product(range(box.x, box.x + box.width), range(box.y, box.y + box.height))


def step(tile, side, distance=1):
    dx, dy = DIRECTIONS[side]
    return tile[0] + dx * distance, tile[1] + dy * distance


def edge(box, side):
    """Tiles immediately outside a face, in a stable order."""
    if side % 2:
        x = box.x + box.width if side == 1 else box.x - 1
        return [(x, y) for y in range(box.y, box.y + box.height)]
    y = box.y + box.height if side == 2 else box.y - 1
    return [(x, y) for x in range(box.x, box.x + box.width)]


def contacts(a, b):
    """Single-tile inserter sites from a to b, with pickup facing a."""
    for side in range(4):
        common = set(edge(a, side)).intersection(edge(b, (side + 2) % 4))
        if common:
            return sorted(common), (side + 2) % 4
    return [], 0


def _neighbors(fixed, w, h, need):
    for x in (fixed.x - w - 1, fixed.x + fixed.width + 1):
        for y in range(fixed.y + need - h, fixed.y + fixed.height - need + 1):
            yield Rect(x, y, w, h)
    for y in (fixed.y - h - 1, fixed.y + fixed.height + 1):
        for x in range(fixed.x + need - w, fixed.x + fixed.width - need + 1):
            yield Rect(x, y, w, h)


def _rank(boxes):
    b = bounds(boxes.values())
    lines = len({r.x for r in boxes.values()}) + len({r.y for r in boxes.values()})
    return (b.width * b.height, lines, b.height, tuple((r.x, r.y) for r in boxes.values()))


def shapes(network: Network, motif: Motif, arm_rate: Fraction, beam: int):
    """Construct from the heaviest connected neighbor. Check every back edge."""
    graph = motif.graph.to_undirected()
    sizes = {}
    for mid in motif.members:
        proto = network.tech.entities[network.machines[mid].prototype]
        # Work in integer top-left coordinates. Account for even-size centers.
        if "collision_box" not in proto:
            return
        low, high = proto["collision_box"]
        sizes[mid] = (
            proto.get("tile_width", ceil(high[0] - low[0])),
            proto.get("tile_height", ceil(high[1] - low[1])),
        )
    start = min(graph, key=lambda v: (-graph.degree(v, weight="rate"), v))
    placed = {start}
    states = [{start: Rect(0, 0, *sizes[start])}]
    while len(placed) < len(graph):
        frontier = [(a, b) for a in placed for b in graph[a] if b not in placed]
        a, b = min(frontier, key=lambda e: (-graph.edges[e]["rate"], e))
        near = sorted(placed.intersection(graph[b]))
        need = {k: ceil(graph[b][k]["rate"] / arm_rate) for k in near}
        options = []
        for state in states:
            for box in _neighbors(state[a], *sizes[b], need[a]):
                if any(box.overlaps(prev) for prev in state.values()):
                    continue
                if any(len(contacts(state[k], box)[0]) < need[k] for k in near):
                    continue
                options.append(state | {b: box})
        if not options:
            return
        states = sorted(options, key=_rank)[:beam]
        placed.add(b)
    for state in states:
        core = bounds(state.values())
        yield {k: Rect(b.x - core.x, b.y - core.y, b.width, b.height) for k, b in state.items()}


@dataclass(frozen=True)
class Tap:
    owner: str
    side: str
    material: Material
    rate: Fraction
    face: int
    arm: Tile
    reach: int = 1

    @property
    def belt(self):
        return step(self.arm, self.face, self.reach)

    @property
    def lane(self):
        belt = self.belt
        axis = self.face % 2
        return axis, belt[1 - axis]

    def can_share(self, other, capacity):
        """Two independent inputs from opposite lanes to one machine and arm."""
        return (
            self.owner == other.owner
            and self.side == other.side == "in"
            and self.arm == other.arm
            and self.face == other.face
            and self.reach == other.reach
            and self.material != other.material
            and self.rate + other.rate <= capacity
        )


@dataclass
class Sketch:
    boxes: dict[str, Rect]
    direct: dict[str, tuple[tuple[Tile, int], ...]]
    taps: tuple[Tap, ...]

    @property
    def shared_pickups(self):
        return len(self.taps) - len({t.arm for t in self.taps})


def _centered(sites, n):
    start = (len(sites) - n) // 2
    return sites[start : start + n]


def direct_sites(network, boxes, arm_rate):
    """Reserve producer-to-consumer contacts before allocating belt access."""
    used = {t for b in boxes.values() for t in tiles(b)}
    internal, ports = network.partition(boxes)
    direct = {}
    for e in sorted(internal, key=lambda x: (-x.per_minute, x.id)):
        sites, turns = contacts(boxes[e.source], boxes[e.destination])
        sites = [p for p in sites if p not in used]
        n = ceil(e.per_minute / arm_rate)
        if len(sites) < n:
            return
        direct[e.id] = tuple((p, turns) for p in _centered(sites, n))
        used.update(p for p, _ in direct[e.id])
    return direct, ports, used


def access(network, boxes, arm_rate, lane_rate, limit, *, equipment=None):
    """Assign dedicated straight lanes to compatible ports. Reject crossed escape paths."""
    core = bounds(boxes.values())
    fixed = direct_sites(network, boxes, arm_rate)
    if fixed is None:
        return
    direct, ports, used = fixed

    if equipment and (equipment.dual_lane or equipment.long_rate or equipment.underground):
        yield from _expanded_access(boxes, direct, ports, used, equipment, limit)
        return

    def choices(port):
        count = ceil(port.rate / arm_rate)
        for face in range(4):
            sites = [p for p in edge(boxes[port.owner], face) if p not in used]
            if len(sites) < count or port.rate > lane_rate:
                continue
            taps = tuple(
                Tap(port.owner, port.side, port.material, Fraction(port.rate, count), face, p)
                for p in _centered(sites, count)
            )
            lane = taps[0].lane
            line = set(track(core, lane))
            if not (line & used):
                yield taps, lane, line

    demands = sorted(
        ((p, list(choices(p))) for p in ports), key=lambda x: (len(x[1]), -x[0].rate, x[0].owner)
    )
    if any(not opts for _, opts in demands):
        return
    # Most constrained demand first, reusing an existing lane when possible.
    count = 0

    def assign(i, taps, blocked, lanes):
        nonlocal count
        if count >= limit:
            return
        if i == len(demands):
            count += 1
            yield Sketch(boxes, direct, taps)
            return
        p, opts = demands[i]
        for add, lane, line in sorted(opts, key=lambda o: o[1] not in lanes):
            kind = (p.side, p.material)
            old, load = lanes.get(lane, (kind, 0))
            if old != kind or load + p.rate > lane_rate:
                continue
            arms = {t.arm for t in add}
            if arms & blocked or (lane not in lanes and line & blocked):
                continue
            yield from assign(
                i + 1, taps + add, blocked | arms | line, lanes | {lane: (kind, load + p.rate)}
            )

    yield from assign(0, (), used, {})


def _expanded_access(boxes, direct, ports, fixed, eq, limit):
    """Search tap bases first. Leave physical tracks flexible for the global lane check."""

    def choices(port):
        box = boxes[port.owner]
        body = set(tiles(box))
        for reach, capacity in ((1, eq.arm_rate), (2, eq.long_rate)):
            if not capacity or port.rate > eq.lane_rate:
                continue
            count = ceil(port.rate / capacity)
            for face in range(4):
                sites = [
                    p
                    for p in edge(box, face)
                    if p not in fixed
                    and step(p, (face + 2) % 4, reach) in body
                    and step(p, face, reach) not in fixed
                ]
                if len(sites) < count:
                    continue
                middle = _centered(sites, count)
                for group in sorted(combinations(sites, count), key=lambda g: list(g) != middle):
                    taps = tuple(
                        Tap(
                            port.owner,
                            port.side,
                            port.material,
                            Fraction(port.rate, count),
                            face,
                            p,
                            reach,
                        )
                        for p in group
                    )
                    yield taps, frozenset(group), frozenset(t.belt for t in taps)

    demands = sorted(
        ((p, list(choices(p))) for p in ports),
        key=lambda pair: (len(pair[1]), -pair[0].rate, pair[0].owner),
    )
    if any(not opts for _, opts in demands):
        return
    # Bound partial states as well as leaves. Mixed belts share lanes only
    # after the router determines which lane each output arm can physically hit.
    states = [((), frozenset(fixed), frozenset(), {})]
    core = bounds(boxes.values())
    for port, opts in demands:
        best = {}
        for taps, bases, pickups, lanes in states:
            for add, arms, stops in opts:
                if arms & pickups or stops & bases:
                    continue
                if arms & bases:
                    if not eq.shared_pickups or len(add) != 1 or add[0].reach != 1:
                        continue
                    peers = [t for t in taps if t.arm in arms]
                    if len(peers) != 1 or not add[0].can_share(peers[0], eq.arm_rate):
                        continue
                lane = add[0].lane
                streams = lanes.get(lane, {})
                key = port.side, port.material
                if key not in streams and len(streams) >= 1 + eq.dual_lane:
                    # Two disjoint runs may escape in opposite directions along
                    # the same axis. The track router checks both runs in full.
                    if not eq.shared_pickups or len(streams) >= 4:
                        continue
                    coords = sorted({t.belt[lane[0]] for t in (*taps, *add) if t.lane == lane})
                    if not any(b - a >= 2 for a, b in zip(coords, coords[1:], strict=False)):
                        continue
                load = streams.get(key, 0) + port.rate
                balanced = eq.dual_lane and port.side == "in" and not streams.keys() - {key}
                if load > eq.lane_rate * (2 if balanced else 1):
                    continue
                new_lanes = lanes | {lane: streams | {key: load}}
                points = pickups | stops
                xs, ys = zip(*points, strict=True)
                width = max(core.width, max(xs) + 1) - min(0, min(xs))
                height = max(core.height, max(ys) + 1) - min(0, min(ys))
                result = (*taps, *add)
                score = (width * height, len(new_lanes), len(bases | arms), width + height)
                # Collapse equivalent choices of adjacent pickup slots, preserving
                # both machine faces and near/far track assignments.
                signature = tuple((t.face, t.reach) for t in result)
                if eq.shared_pickups:
                    # The exact slots determine whether another tap can reuse
                    # this arm or leave a separating tile between two runs.
                    signature = tuple((t.face, t.reach, t.arm) for t in result)
                if signature not in best:
                    best[signature] = (score, (result, bases | arms, points, new_lanes))
        states = [state for _, state in sorted(best.values(), key=lambda x: x[0])[: limit * 2]]
        if not states:
            return
    for taps, _, _, _ in states[:limit]:
        sketch = Sketch(boxes, direct, taps)
        if not eq.shared_pickups or sketch.shared_pickups:
            yield sketch


def track(core, lane):
    """Enumerate positions along a line. The router can reverse their order."""
    axis, k = lane
    if axis == 0:
        return [(x, k) for x in range(core.x, core.x + core.width)]
    return [(k, y) for y in range(core.y, core.y + core.height)]


def disjoint(motif):
    taken = set()
    for occurrence in motif.occurrences:
        if not taken.intersection(occurrence):
            yield occurrence
            taken.update(occurrence)


def patterns(count, limit):
    """Try rows, columns and grids, including partially used repetition opportunities."""
    n = min(count, limit)
    if n < 2:
        return
    sizes = {2, n}
    while n > 2:
        n = (n + 1) // 2
        sizes.add(n)
    for size in sorted(sizes, reverse=True):
        for rows in range(1, size + 1):
            if size % rows == 0:
                cols = size // rows
                for mirrors in product(range(1 + (cols > 1)), range(1 + (rows > 1))):
                    yield cols, rows, mirrors


def repeat(network, motif, unit, occurrences, cols, rows, mirror, extra_gap=0, *, aisle=None):
    """Transform the solved local geometry, including arm orientation and identity."""
    core = bounds(unit.boxes.values())

    def gap(axis):
        if axis == 1 and aisle is not None:
            return 2 + aisle
        faces = {t.face for t in unit.taps}
        pair = (1, 3) if axis == 0 else (0, 2)
        if not faces.intersection(pair):
            return 0
        reach = max(t.reach for t in unit.taps if t.face in pair)
        if mirror[axis] or set(pair) <= faces:
            return 2 * reach + 1
        return reach + 1

    def positions(axis, count, length):
        # A mirrored pair can alternate a serviced face with a bare back.
        # Reserve the channel only at seams that actually have taps.
        front, back = (1, 3) if axis == 0 else (2, 0)
        faces = {t.face for t in unit.taps}
        spacing = gap(axis)
        offsets = [0]
        for i in range(count - 1):
            bare = mirror[axis] and (back if i % 2 else front) not in faces
            offsets.append(offsets[-1] + length + (0 if bare else spacing + extra_gap))
        steps = {x - y for x, y in zip(offsets[1:], offsets, strict=False)}
        return offsets, next(iter(steps), length + spacing) if len(steps) <= 1 else None

    xs, sx = positions(0, cols, core.width)
    ys, sy = positions(1, rows, core.height)
    poses = [
        (xs[x], ys[y], bool(mirror[0] and x % 2), bool(mirror[1] and y % 2), unit.taps)
        for y in range(rows)
        for x in range(cols)
    ]
    return instantiate(network, motif, unit, occurrences, poses[: len(occurrences)]), (sx, sy)


def instantiate(network, motif, unit, occurrences, poses):
    """Bind geometric copies to actual machine IDs and internal transfers."""
    core = bounds(unit.boxes.values())
    boxes, direct, taps = {}, {}, []
    original, _ = network.partition(motif.members)
    for ids, (dx, dy, flipx, flipy, phase) in zip(occurrences, poses, strict=True):
        names = dict(zip(motif.members, ids, strict=True))

        def transform(p, w=1, h=1, dx=dx, dy=dy, flipx=flipx, flipy=flipy):
            return (
                dx + (core.width - w - p[0] if flipx else p[0]),
                dy + (core.height - h - p[1] if flipy else p[1]),
            )

        def turn(d, flipx=flipx, flipy=flipy):
            return ((-d if flipx else d) if not flipy else (2 + d if flipx else 2 - d)) % 4

        for mid, b in unit.boxes.items():
            boxes[names[mid]] = Rect(*transform((b.x, b.y), b.width, b.height), b.width, b.height)
        local, _ = network.partition(ids)
        lookup = defaultdict(deque)
        for e in local:
            lookup[e.source, e.destination, e.material, e.per_minute].append(e.id)
        for e in original:
            key = names[e.source], names[e.destination], e.material, e.per_minute
            direct[lookup[key].popleft()] = tuple(
                (transform(p), turn(t)) for p, t in unit.direct[e.id]
            )
        for t in phase:
            taps.append(
                Tap(
                    names[t.owner],
                    t.side,
                    t.material,
                    t.rate,
                    turn(t.face),
                    transform(t.arm),
                    t.reach,
                )
            )
    return Sketch(boxes, direct, tuple(taps))
