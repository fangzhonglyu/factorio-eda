"""Map an acyclic production graph to capacity-limited banks and transport intervals."""

from collections import defaultdict
from dataclasses import dataclass, field
from fractions import Fraction
from itertools import permutations
from math import ceil

import networkx as nx

from ..database import Machine, Material, Mining, production_ports
from ..problem import Rect


@dataclass(frozen=True)
class Rail:
    face: int
    reach: int

    @property
    def offset(self):
        return (2 + self.reach) * (1 if self.face == 2 else -1)


@dataclass
class Bank:
    key: str
    output: Material
    rate: Fraction
    demands: dict
    needs: dict
    machines: list
    rails: dict
    patch: Rect | None
    side: int = 0
    center: int = 0
    front: int = 0
    bounds: Rect | None = None
    trunk: int = 0
    consumers: dict = field(default_factory=dict)

    def y(self, item):
        return self.center + (0 if self.patch else self.rails[item].offset)


def _bins(demands, limit, *, fanout=None):
    """Pack whole consumer rows so each ingredient comes from just one belt."""
    bins = []
    for name, rate in sorted(demands.items(), key=lambda pair: (-pair[1], pair[0])):
        if rate > limit:
            raise ValueError(f"{name} needs {rate}/min on a belt limited to {limit}/min")
        group = next(
            (
                b
                for b in bins
                if (fanout is None or len(b) < fanout) and sum(b.values()) + rate <= limit
            ),
            None,
        )
        if group is None:
            group = {}
            bins.append(group)
        group[name] = rate
    return bins


def _contacts(flows, minimum):
    """Choose the least number of machines that meets all individual arm budgets."""
    slots = [Rail(face, r) for r in (1, 2) for face in (0, 2)]
    if len(flows) > len(slots):
        raise ValueError("Bank needs more than four independent contacts")
    best = None
    for perm in permutations(slots, len(flows)):
        count = max(
            [minimum]
            + [
                ceil(q / (78 if s.reach == 1 else 42))
                for q, s in zip(flows.values(), perm, strict=True)
            ]
        )
        extent = [s.offset for s in perm] + [-1, 1]
        rank = (count, max(extent) - min(extent), sum(s.reach for s in perm))
        if best is None or rank < best[0]:
            best = rank, dict(zip(flows, perm, strict=True))
    return best[0][0], best[1]


def banks(source, tech, equipment, margin):
    """Work backwards from all sinks, sharing upstream recipes across science lines."""
    p = source.problem
    ops, _ = production_ports(tech, p, source.production)
    graph = nx.DiGraph()
    owner = {}
    types = {m.operation: (m.prototype, m.quality) for m in source.implementation.machines}
    if any(types[m.operation] != (m.prototype, m.quality) for m in source.implementation.machines):
        raise ValueError("One prototype and equipment grade required per operation")
    rows = {r.id: r for r in (*source.production.mining, *source.production.processes)}
    patches = {r.id: r.area for r in p.patches}
    for key, op in ops.items():
        if len(op.outputs) != 1 or any(m.kind != "item" for m, _ in (*op.outputs, *op.inputs)):
            raise ValueError("Bus planning requires single-output solid processes")
        item = op.outputs[0][0]
        if item in owner:
            raise ValueError(f"Multiple production sources for {item.name}")
        owner[item] = key
        graph.add_node(key)
    for key, op in ops.items():
        for m, _ in op.inputs:
            if m not in owner:
                raise ValueError(f"No internal producer for {m.name}")
            graph.add_edge(owner[m], key)
    if not nx.is_directed_acyclic_graph(graph) or p.supplies:
        raise ValueError("Bus planning requires an acyclic graph from mining to outputs")
    needs = defaultdict(dict)
    for t in p.targets:
        needs[Material(t.name, t.kind, t.quality)][t.id] = Fraction(t.per_minute)
    result = {}
    serial = defaultdict(int)
    for key in reversed(list(nx.topological_sort(graph))):
        op = ops[key]
        item, amount = op.outputs[0]
        row = rows[key]
        mine = isinstance(row, Mining)
        prototype, grade = types[key]
        if prototype not in {
            "assembling-machine-1",
            "assembling-machine-2",
            "assembling-machine-3",
            "electric-furnace",
            "electric-mining-drill",
        }:
            raise ValueError(f"Unsupported equipment {prototype}")
        cap = op.capacity(tech, prototype, grade)
        limit = equipment.lane_rate * Fraction(9, 10) * (2 if mine else 1)
        if mine:
            limit = min(limit, 2 * (patches[row.patch].width // 3) * cap * amount / margin)
        for i, group in enumerate(_bins(needs[item], limit), 1):
            rate = sum(group.values())
            cycles = rate / amount
            name = f"bank/{key}/{i}"
            inputs = {m: q * cycles for m, q in op.inputs}
            target = any(k not in result for k in group)
            if target and len(group) != 1:
                raise ValueError("A final belt needs an exclusive target")
            minimum = ceil(cycles * (1 if target else margin) / cap)
            if mine:
                count, rails = minimum, {}
            else:
                count, rails = _contacts({item: rate, **inputs}, minimum)
            machines = []
            for _ in range(count):
                serial[key] += 1
                machines.append(
                    Machine(f"{key}/{serial[key]}", key, prototype, cycles / count, grade)
                )
            result[name] = Bank(
                name,
                item,
                rate,
                group,
                inputs,
                machines,
                rails,
                patches[row.patch] if mine else None,
            )
            for m, q in inputs.items():
                needs[m][name] = q
    return result


def channel_plan(problem, rows, pitch=5):
    """Pack rows on either side of a southbound bus. Reuse non-overlapping tracks."""
    targets = {t.id: t.tile for t in problem.targets}
    if any(y != problem.height - 1 for x, y in targets.values()):
        raise ValueError("Bus targets must be on the south boundary")
    mid = problem.width // 2
    start = mid - 6 * pitch
    stop = mid + 6 * pitch
    slots = set(range(start, stop + 1, pitch))
    if not {x for x, _ in targets.values()} <= slots:
        raise ValueError("Targets must align with bus columns")
    front = {-1: start - 4, 1: stop + 4}
    boxes = list(problem.blocked)
    used = set()
    sources = defaultdict(list)
    for row in rows.values():
        for k in row.demands:
            sources[k].append(row)
    # Anchor the collectors first. The order of the ore patches is a map input.
    for b in rows.values():
        if not b.patch:
            continue
        p = b.patch
        w = 3 * ceil(len(b.machines) / 2)
        side = -1 if p.x + p.width <= start else 1
        x = p.x + p.width - w if side < 0 else p.x
        if w > p.width or (x + w > front[-1] if side < 0 else x < front[1]):
            raise ValueError(f"{b.key} needs {w} tiles across on its deposit")
        for y in range(p.y, p.y + p.height - 8):
            box = Rect(x, y, w, 9)
            if not any(box.overlaps(other) for other in boxes) and y + 4 not in used:
                break
        else:
            raise ValueError(f"Cannot place mining bank on {p}")
        b.side, b.front, b.center, b.bounds = side, x + w - 1 if side < 0 else x, y + 4, box
        used.add(y + 4)
        boxes.append(box)
        # The collector also owns the escape between the deposit and the bus.
        boxes.append(Rect(min(front[side], b.front), b.center, abs(front[side] - b.front) + 1, 1))
    remaining = {k for k, b in rows.items() if not b.patch}
    takeoffs = defaultdict(list)
    while remaining:
        choices = []
        for key in sorted(remaining):
            if any(s.key in remaining for s in sources[key]):
                continue
            b = rows[key]
            w = 3 * len(b.machines)
            for invert in (1, -1):
                offsets = {m: r.offset * invert for m, r in b.rails.items()}
                low = min(-1, *offsets.values())
                high = max(1, *offsets.values())
                first = max(
                    [1 - low] + [s.y(s.output) + 3 - offsets[s.output] for s in sources[key]]
                )
                for side in (-1, 1):
                    x = front[side] if side > 0 else front[side] - w + 1
                    if x < 0 or x + w > problem.width:
                        continue
                    for y in range(first, problem.height - high - 2):
                        box = Rect(x, y + low, w, high - low + 1)
                        if any(y + v in used for v in offsets.values()):
                            continue
                        if any(
                            abs(y + offsets[s.output] - prev) < 2
                            for s in sources[key]
                            for prev in takeoffs[s.key]
                        ):
                            continue
                        if any(box.overlaps(other) for other in boxes):
                            continue
                        if any(box.overlaps(p.area) for p in problem.patches):
                            continue
                        # Earliest available row. Wider rows break ties.
                        choices.append(((y + high, -w, key), side, invert, y, box, key))
                        break
        if not choices:
            raise ValueError(f"No legal row for {sorted(remaining)}")
        _, side, invert, y, box, key = min(choices, key=lambda t: t[0])
        b = rows[key]
        b.side, b.front, b.center, b.bounds = side, front[side], y, box
        if invert < 0:
            b.rails = {m: Rail((r.face + 2) % 4, r.reach) for m, r in b.rails.items()}
        for s in sources[key]:
            takeoffs[s.key].append(b.y(s.output))
        used.update(b.y(m) for m in b.rails)
        boxes.append(box)
        remaining.remove(key)
    intervals = defaultdict(list)
    for b in sorted(
        rows.values(), key=lambda b: (not any(k in targets for k in b.demands), b.y(b.output))
    ):
        b.consumers = {
            k: (targets[k][1] if k in targets else rows[k].y(b.output)) for k in b.demands
        }
        lo = b.y(b.output)
        hi = max(b.consumers.values())
        available = {
            x for x in slots if all(hi + 2 < top or bottom + 2 < lo for top, bottom in intervals[x])
        }
        preferred = [targets[k][0] for k in b.demands if k in targets]
        if preferred:
            available.intersection_update(preferred)
        if not available:
            raise ValueError(f"Bus congestion at {b.key}")

        def length(x, b=b):
            return abs(x - b.front) + sum(abs(x - rows[k].front) for k in b.demands if k in rows)

        b.trunk = min(available, key=lambda x: (length(x), x))
        intervals[b.trunk].append((lo, hi))
    return rows
