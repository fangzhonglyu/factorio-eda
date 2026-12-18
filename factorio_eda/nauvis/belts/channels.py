"""Boundary between row placement and northbound track assignment.

The router sees fixed taps, demands and available tracks. It cannot change
row coordinates, move mine collectors or edit the machine mapping.
"""

from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations

from .plan import RAW, intervals


@dataclass(frozen=True)
class Tap:
    bank: str
    x: int
    y: int
    rate: Fraction


@dataclass(frozen=True)
class Net:
    source: Tap
    sinks: tuple[Tap, ...]
    fixed: bool = False

    @property
    def lo(self):
        return min(pin.y for pin in self.sinks)

    @property
    def hi(self):
        return self.source.y

    def distance(self, column):
        """Horizontal approach to all pins. Count the common trunk separately."""
        return abs(column - self.source.x) + sum(abs(column - p.x) for p in self.sinks)


# Trunks on a shared column need two clear tiles between their ends.
CLEARANCE = 2


def peak(spans):
    """Maximum concurrent tracks, including clearance, at any tile."""
    changes = Counter()
    for lo, hi in spans:
        changes[lo - CLEARANCE] += 1
        changes[hi + 1] -= 1
    active = maximum = 0
    for y in sorted(changes):
        active += changes[y]
        maximum = max(maximum, active)
    return maximum


def conflict(a, b):
    return a.hi + CLEARANCE >= b.lo and b.hi + CLEARANCE >= a.lo


def netlist(f, banks):
    """Freeze actual access coordinates before assigning any intermediate trunk."""
    nets = []
    for key in intervals(banks):
        producer = banks[key]
        fixed = producer.key in RAW
        x = producer.col if fixed else producer.front(f)
        sinks = tuple(
            Tap(dst, banks[dst].front(f), banks[dst].y(producer.key), rate)
            for dst, rate in producer.consumers.items()
        )
        nets.append(Net(Tap(key, x, producer.out, producer.rate), sinks, fixed))
    return tuple(nets)


def validate(nets, columns, assignment):
    if set(assignment) != {n.source.bank for n in nets}:
        raise ValueError("Incomplete or unexpected track assignment")
    for n in nets:
        col = assignment[n.source.bank]
        if col not in columns or (n.fixed and col != n.source.x):
            raise ValueError(f"Invalid track for {n.source.bank}")
    for a, b in combinations(nets, 2):
        if assignment[a.source.bank] == assignment[b.source.bank] and conflict(a, b):
            raise ValueError(f"Track conflict between {a.source.bank} and {b.source.bank}")


def greedy(nets, columns):
    """Baseline: nearest currently available track, in decreasing start order."""
    taken = {x: [] for x in columns}
    result = {}
    for n in sorted(nets, key=lambda n: (not n.fixed, -n.hi)):
        choices = (n.source.x,) if n.fixed else columns
        legal = [x for x in choices if x in taken and not any(conflict(n, t) for t in taken[x])]
        if not legal:
            return None
        x = min(legal, key=n.distance)
        taken[x].append(n)
        result[n.source.bank] = x
    return result


def shorten(nets, columns):
    """Locally reduce lateral distance by legal moves or two-net exchanges."""
    assignment = greedy(nets, columns)
    if assignment is None:
        return None
    mobile = [n for n in nets if not n.fixed]
    adjacent = {n.source.bank: [m for m in nets if n != m and conflict(n, m)] for n in mobile}
    while True:
        best_delta = 0
        move = {}
        for n in mobile:
            key = n.source.bank
            old = assignment[key]
            for col in columns:
                if col == old:
                    continue
                delta = n.distance(col) - n.distance(old)
                blockers = [m for m in adjacent[key] if assignment[m.source.bank] == col]
                if len(blockers) > 1 or (blockers and blockers[0].fixed):
                    continue
                changes = {key: col}
                if blockers:
                    other = blockers[0]
                    src = other.source.bank
                    if any(m != n and assignment[m.source.bank] == old for m in adjacent[src]):
                        continue
                    delta += other.distance(old) - other.distance(col)
                    changes[src] = old
                if delta < best_delta:
                    best_delta, move = delta, changes
        if not move:
            return assignment
        assignment.update(move)
