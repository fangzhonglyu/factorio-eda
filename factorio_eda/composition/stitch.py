"""Enumerate relative placements by aligning reachable contact lines."""

from collections import Counter, defaultdict
from dataclasses import replace
from fractions import Fraction
from itertools import product
from math import ceil

from ..database.geometry import bounds
from ..structures.seams import Link
from ..structures.search import Sketch, Tap, contacts, edge
from .interface import Part


def _open(part, edges, side):
    """Consume the whole material cut at each participating machine."""
    need = Counter()
    for e in edges:
        mid = e.source if side == "out" else e.destination
        need[mid, side, e.material] += e.per_minute
    actual = Counter()
    free = []
    for t in part.sketch.taps:
        k = t.owner, t.side, t.material
        if k in need:
            actual[k] += t.rate
        else:
            free.append(t)
    if actual != need:
        return None
    return replace(part, sketch=replace(part.sketch, taps=tuple(free)))


def _contacts(part, demands, side, eq):
    """All common belt lines reachable from the given machine ports."""
    blocked = part.fixed()
    blocked.update(t.arm for t in part.sketch.taps)
    pickups = {t.belt for t in part.sketch.taps}
    unavailable = blocked | pickups
    rows = {}
    for (mid, material), rate in demands.items():
        b = part.boxes[mid]
        lines = defaultdict(list)
        for face in range(4):
            for reach, capacity in ((1, eq.arm_rate), (2, eq.long_rate)):
                if not capacity or reach > (b.height if face % 2 == 0 else b.width):
                    continue
                n = ceil(rate / capacity)
                for p in edge(b, face):
                    t = Tap(mid, side, material, Fraction(rate, n), face, p, reach)
                    if p not in unavailable and t.belt not in unavailable:
                        lines[t.lane, n].append(t)
        rows[mid] = {lane: tuple(ts) for (lane, n), ts in lines.items() if len(ts) >= n}
    common = set.intersection(*(set(lines) for lines in rows.values()))
    for lane in sorted(common):
        seen = set()
        for alignment in (0, -1, 1):
            selected = {}
            for mid, options in rows.items():
                ts = options[lane]
                n = int(demands[mid, ts[0].material] / ts[0].rate)
                space = len(ts) - n
                j = space // 2 if alignment == 0 else (space if alignment == 1 else 0)
                selected[mid] = ts[j : j + n]
            key = tuple(selected.values())
            if key not in seen:
                seen.add(key)
                yield lane, selected


def _combine(a, b, direct, links, kind, edges):
    by_material = defaultdict(list)
    for e in edges:
        by_material[e.material].append(e)
    detail = tuple(
        {
            "method": kind,
            "material": material.name,
            "quality": material.quality,
            "transfers": [e.id for e in group],
            "per_minute": str(sum(e.per_minute for e in group)),
        }
        for material, group in by_material.items()
    )
    sk = Sketch(
        a.boxes | b.boxes, a.sketch.direct | b.sketch.direct | direct, a.sketch.taps + b.sketch.taps
    )
    return Part(
        sk, a.links + b.links + tuple(links), a.members + b.members, a.joins + b.joins + detail
    )


def _overlap(a, b, dx, dy):
    return any(
        x.x < y.x + dx + y.width
        and y.x + dx < x.x + x.width
        and x.y < y.y + dy + y.height
        and y.y + dy < x.y + x.height
        for x in a.boxes.values()
        for y in b.boxes.values()
    )


def _direct(src, dst, edges, eq):
    first = edges[0]
    a, b = src.boxes[first.source], dst.boxes[first.destination]
    offsets = set()
    for face in range(4):
        for p, q in product(edge(a, face), edge(b, (face + 2) % 4)):
            offsets.add((p[0] - q[0], p[1] - q[1]))
    for dx, dy in sorted(offsets, key=lambda p: (abs(p[0]) + abs(p[1]), p)):
        if _overlap(src, dst, dx, dy):
            continue
        other = dst.transform(dx, dy)
        blocked = src.fixed() | other.fixed()
        blocked.update(p for t in (*src.sketch.taps, *other.sketch.taps) for p in (t.arm, t.belt))
        direct = {}
        for e in edges:
            sites, turns = contacts(src.boxes[e.source], other.boxes[e.destination])
            free = [p for p in sites if p not in blocked]
            n = ceil(e.per_minute / eq.arm_rate)
            if len(free) < n:
                break
            direct[e.id] = tuple((p, turns) for p in free[:n])
            blocked.update(free[:n])
        else:
            yield _combine(src, other, direct, (), "direct", edges)


def _belts(src, dst, edges, eq):
    send, receive = Counter(), Counter()
    for e in edges:
        send[e.source, e.material] += e.per_minute
        receive[e.destination, e.material] += e.per_minute
    a = bounds(src.boxes.values())
    b = bounds(dst.boxes.values())
    outs = _contacts(src, send, "out", eq)
    ins = _contacts(dst, receive, "in", eq)
    translations = {}
    for ((axis, pos), source), ((other, target), sink) in product(outs, ins):
        if axis != other:
            continue
        pairs = [
            (e, s, t) for e in edges for s, t in product(source[e.source], sink[e.destination])
        ]
        distances = [s.belt[axis] - t.belt[axis] for _, s, t in pairs]
        for sign in (1, -1):
            # For every producer-to-pickup route the signed distance must
            # be nonnegative. Try tight overlaps and end-to-end placement.
            start = max(sign * d for d in distances)
            ends = (
                (a.x + a.width - b.x, b.x + b.width - a.x)
                if axis == 0
                else (a.y + a.height - b.y, b.y + b.height - a.y)
            )
            end = max(start, ends[0 if sign == 1 else 1]) + 2
            legal = 0
            for k in range(start, end + 1):
                dx, dy = (sign * k, pos - target) if axis == 0 else (pos - target, sign * k)
                if (dx, dy) not in translations:
                    translations[dx, dy] = (
                        None if _overlap(src, dst, dx, dy) else dst.transform(dx, dy)
                    )
                shifted = translations[dx, dy]
                if shifted is None:
                    continue
                links = []
                for e, s, t in pairs:
                    moved = replace(t, arm=(t.arm[0] + dx, t.arm[1] + dy))
                    turns = (axis + 1 + (2 if sign < 0 else 0)) % 4
                    rate = Fraction(e.per_minute, len(source[e.source]) * len(sink[e.destination]))
                    links.append(Link(e.id, s, moved, turns, rate))
                yield _combine(src, shifted, {}, links, "belt", edges)
                legal += 1
                if legal >= 2:
                    break


def proposals(a, b, edges, eq):
    """Rotate and reflect the sink. Internal seams stay fixed in its local frame."""
    if not edges or a.boxes.keys() & b.boxes.keys():
        return
    if edges[0].source in b.boxes:
        a, b = b, a
    if any(e.source not in a.boxes or e.destination not in b.boxes for e in edges):
        return
    src, dst = _open(a, edges, "out"), _open(b, edges, "in")
    if src is None or dst is None:
        return
    single = len({e.material for e in edges}) == 1
    for turns, mirror in product(range(4), (False, True)):
        if turns % 2 and any(b.width != b.height for b in dst.boxes.values()):
            continue
        other = dst.transform(turns=turns, mirror=mirror)
        yield from _direct(src, other, edges, eq)
        if single:
            yield from _belts(src, other, edges, eq)
