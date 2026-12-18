"""Straight, lane-preserving belts between two machine groups."""

from collections import Counter
from dataclasses import dataclass
from fractions import Fraction

from ..database import Channel, Placement, Pose, Route
from .search import Tap, step


@dataclass(frozen=True)
class Link:
    transfer: str
    source: Tap
    sink: Tap
    turns: int
    rate: Fraction

    @property
    def lane(self):
        # Perpendicular output inserters always drop on the far lane.
        return "left" if (self.turns - self.source.face) % 4 == 1 else "right"

    def path(self):
        start, end = self.source.belt, self.sink.belt
        length = abs(start[0] - end[0]) + abs(start[1] - end[1])
        if step(start, self.turns, length) != end:
            raise ValueError("Seam does not run from producer to consumer")
        return tuple(step(start, self.turns, i) for i in range(length + 1))


def reserve(links, eq):
    """Reserve each tile once and count flows on each segment independently."""
    belts, loads, hands = {}, Counter(), Counter()
    for link in links:
        if (
            link.source.material != link.sink.material
            or link.source.side != "out"
            or link.sink.side != "in"
            or link.turns % 2 in (link.source.face % 2, link.sink.face % 2)
        ):
            return None
        for hand in (link.source, link.sink):
            hands[hand] += link.rate
        for tile in link.path():
            use = link.turns, link.source.material
            if belts.setdefault(tile, use) != use:
                return None
            key = tile, link.lane
            loads[key] += link.rate
            if loads[key] > eq.lane_rate:
                return None
    if any(rate != tap.rate for tap, rate in hands.items()):
        return None
    guards = set()
    for tile, (turns, material) in belts.items():
        ahead = step(tile, turns)
        if ahead not in belts:
            guards.add(ahead)
        elif belts[ahead] != (turns, material):
            return None
    return set(belts), guards, tuple(hands)


def realize(links, eq, allocate, local, hand, placements, channels, routes):
    """Multiple transfer paths may share one inserter, lane or belt."""
    belts, lanes = {}, {}
    for link in links:
        path = [hand(link.source)]
        for p in link.path():
            if p not in belts:
                bid = allocate(f"seam-{len(belts) + 1}")
                belts[p] = bid
                placements.append(
                    Placement(bid, Pose.tile(*local(p), turns=link.turns), prototype=eq.belt)
                )
            key = p, link.lane
            if key not in lanes:
                name = allocate(f"{belts[p]}-{link.lane}")
                lanes[key] = name
                channels.append(Channel(name, belts[p], link.lane, eq.lane_rate))
            path.append(lanes[key])
        routes.append(Route(link.transfer, link.rate, (*path, hand(link.sink))))
