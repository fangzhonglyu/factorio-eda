"""Synthesize a symmetric production cell with interleaved handoffs and beacons."""

from collections import defaultdict
from dataclasses import dataclass
from functools import cache

from ortools.sat.python import cp_model

from .sizing import CAPACITY, WIDTH


@dataclass(frozen=True)
class Cell:
    height: int
    machines: tuple
    supports: tuple


def fill_cells(f, sites, recipes, heights):
    keys = iter(k for k in recipes for _ in range(f.count[k]))
    for left, top in sites:
        height = heights[top]
        cell = synthesize_cell(height, height >= 12)
        key = next(keys, None)
        if key is None:
            return
        f.group = key
        for name, x, y in cell.supports:
            params = f.tuning.modules(f.tuning.beacon) if name == "beacon" else {}
            f.place(name, left + x, top + y, **params)
        for i, (x, y, access) in enumerate(cell.machines):
            if i:
                key = next(keys, None)
                if key is None:
                    return
            f.group = key
            f.machine(key, left + x, top + y, access)
    if next(keys, None) is not None:
        raise ValueError("Insufficient synthesized cells")


@cache
def synthesize_cell(height, port):
    """All packing choices are local to this repeat, including both arms per machine."""
    m = cp_model.CpModel()
    occupants = defaultdict(list)
    machines, beacons, stations, ports, access = {}, {}, {}, {}, {}

    def square(x, y, size):
        chosen = m.new_bool_var("")
        for u in range(x, x + size):
            for v in range(y, y + size):
                occupants[u, v].append(chosen)
        return chosen

    for x in range(1, WIDTH - 1):
        for y in range(1, height - 1):
            # Explore the central rows of the two halves of the repeat.
            if min(x, WIDTH - 1 - x) >= WIDTH // 4 - 2 and abs(y - (height - 1) / 2) <= 2.5:
                beacons[x, y] = square(x - 1, y - 1, 3)
    for x in range(1, WIDTH - 1):
        for y in range(1, height - 1):
            machines[x, y] = chosen = square(x - 1, y - 1, 3)
            m.add(
                sum(b for (u, v), b in beacons.items() if max(abs(u - x), abs(v - y)) <= 5)
                >= chosen
            )
            hands = []
            for dx, dy in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                for shift in (-1, 0, 1):
                    u, v = x + 3 * dx + shift * dy, y + 3 * dy + shift * dx
                    if 0 <= u < WIDTH and 0 <= v < height:
                        hand = m.new_bool_var("")
                        occupants[u, v].append(hand)
                        occupants[u - dx, v - dy].append(hand)
                        hands.append(hand)
                        access[x, y, u, v] = hand
            m.add(sum(hands) == 2 * chosen)
    # The single substation must cover the full repeat. Limit candidate
    # positions to keep consecutive repeats within copper-wire reach.
    for y in range(max(height - 9, 1), min(10, height)):
        stations[WIDTH // 2, y] = square(WIDTH // 2 - 1, y - 1, 2)
    if port:
        for x in range(2, WIDTH - 1):
            for y in range(2, height - 1):
                ports[x, y] = square(x - 2, y - 2, 4)
        m.add(sum(ports.values()) == 1)
    m.add(sum(stations.values()) == 1)
    m.add(sum(machines.values()) == CAPACITY)
    m.add(sum(beacons.values()) == 2)
    for group in occupants.values():
        m.add_at_most_one(group)
    for group in (machines, beacons):
        for (x, y), var in group.items():
            m.add(var == group[WIDTH - 1 - x, y])
    for (x, y, u, v), var in access.items():
        m.add(var == access[WIDTH - 1 - x, y, WIDTH - 1 - u, v])
    m.add(sum(b for (_, y), b in machines.items() if y == 1) >= CAPACITY // 4)
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    if solver.solve(m) not in (cp_model.FEASIBLE, cp_model.OPTIMAL):
        raise ValueError(f"No feasible {WIDTH} by {height} cell")
    offsets = defaultdict(list)
    for (x, y, u, v), var in access.items():
        if solver.value(var):
            offsets[x, y].append((u - x, v - y))
    slots = tuple(
        (x, y, tuple(offsets[x, y])) for x, y in sorted(offsets, key=lambda xy: (xy[1], -xy[0]))
    )
    supports = tuple(
        (name, x, y)
        for name, group in (("substation", stations), ("roboport", ports), ("beacon", beacons))
        for (x, y), var in group.items()
        if solver.value(var)
    )
    return Cell(height, slots, supports)
