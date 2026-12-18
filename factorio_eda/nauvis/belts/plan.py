"""Size and connect item banks, with local direct-insertion stages."""

from collections import defaultdict
from dataclasses import dataclass, field
from fractions import Fraction
from math import ceil

import networkx as nx

from ...bus.plan import _bins
from ...equipment import effect
from ..plan import RAW, SCIENCES
from ..policy import beacon_mode, speed_bonus
from .rates import lane_rate, multipliers, smelting

# Tile coordinates use the game axes. Banks face a northbound distribution bus.
WEST, EAST = -1, 1
FRONT = {WEST: -115, EAST: -37}
MARGIN = Fraction(7, 6)


@dataclass
class Bank:
    id: str
    key: str
    rate: Fraction
    needs: dict
    consumers: dict
    coupled: str | None = None
    n: int = 0
    mods: tuple = ()
    beacons: tuple = ()
    hits: tuple = ()
    pair_broadcast: tuple = ()
    pair_load: tuple = ()
    local_load: tuple = ()
    broadcast_load: tuple = ()
    # Offsets from the machine center, in tiles. Paired inputs meet on a belt.
    rails: dict = field(default_factory=dict)
    pair: tuple = ()
    low: int = 0
    high: int = 0
    side: int = 0
    center: int = 0
    col: int = 0
    sources: dict = field(default_factory=dict)

    def front(self, f):
        # Fluid rows abut the manifold. Dry rows abut the distribution bus.
        return -164 + 3 * self.n if f.fluid(self.key) else FRONT[self.side]

    def y(self, k):
        return self.center + self.rails[k]

    @property
    def out(self):
        return self.y(self.key)


def items(f, key, role="ingredients"):
    return {
        i["name"]: Fraction(i["amount"]) for i in f.tech.recipes[key][role] if i["type"] == "item"
    }


def local_inputs(f, k):
    """Fold a high-traffic single-input predecessor into a two-stage row."""
    needs = items(f, k)
    coupled = None
    if not f.fluid(k) and len(needs) <= 2:
        # Prefer the largest transfer. Folding a small plate load instead
        # can leave the three-cable input above the available lane rate.
        for a, q in sorted(needs.items(), key=lambda entry: -entry[1]):
            if a in RAW or a in f.external or f.fluid(a) or len(items(f, a)) != 1:
                continue
            if f.cycles[k] * q <= lane_rate(f.tech):
                continue
            raw, amount = next(iter(items(f, a).items()))
            if raw in needs:
                continue
            needs[raw] = needs.pop(a) * amount / items(f, a, "results")[a]
            coupled = a
            break
    return coupled, needs


def speed(f, k, modules):
    p = f.tech.entities[f.types[k]]
    # Exact slot choices include productivity's speed penalty. Keep the
    # unbonused material balance as a conservative floor for output capacity.
    boost = effect(f.tech, f.loadouts[k], "speed") if k in f.loadouts else modules * speed_bonus(f)
    return (
        Fraction(str(p["crafting_speed"]))
        * (1 + boost)
        * 60
        / Fraction(str(f.tech.recipes[k]["energy_required"]))
    )


def row_throughput(f, key, coupled):
    """Limit work per row before splitting loads for slower machines.

    Thirty coupled pairs including service gaps, or 36 single machines,
    fit the default 116-tile window. A full beacon run gives the end
    furnaces two hits each, a lower bound for every interior furnace.
    """
    machine = f.types[key]
    slots = f.tech.entities[machine].get("module_slots", 0)
    out = items(f, key, "results").get(key, 1)
    rate = speed(f, key, slots)
    if coupled:
        feed = items(f, key)[coupled]
        source = f.tech.entities[f.types[coupled]].get("module_slots", 0)
        supply = speed(f, coupled, source) * items(f, coupled, "results")[coupled]
        return min(rate, supply / feed, 480 / feed, Fraction(110)) * 30 * out / MARGIN
    if machine == "electric-furnace" and key not in f.loadouts and beacon_mode(f) != "off":
        boost = multipliers(f.tech, 2, speed_bonus(f))[2]
        return min(speed(f, key, 0) * boost * out, Fraction(160)) * 12 / MARGIN
    return rate * 36 * out / MARGIN


def size(f, b):
    k = b.key
    if k in RAW:
        b.rails[k] = 0
        b.center = -20
        return
    out = items(f, k, "results").get(k, 1)
    cycles = b.rate / out
    p = f.tech.entities[f.types[k]]
    boost = speed_bonus(f) if k not in f.loadouts else 0
    slots = p.get("module_slots", 0) if boost else 0
    ins = sorted(b.needs, key=lambda a: -b.needs[a])
    if b.coupled:
        # Upstream takes from the south, feeds the next machine directly north.
        a = b.coupled
        raw = next(iter(items(f, a)))
        load = cycles * items(f, k)[a]
        b.rails = {raw: 7, k: -3}
        if len(ins) == 2:
            other = next(i for i in ins if i != raw)
            b.rails[other] = -4
        b.n = ceil(
            max(
                cycles / speed(f, k, slots),
                load
                / items(f, a, "results")[a]
                / speed(f, a, f.tech.entities[f.types[a]].get("module_slots", 0)),
                load / 480,
                cycles / 110,
            )
            * MARGIN
        )
        b.low, b.high = min(b.rails.values()), 7
    elif f.fluid(k):
        # Reserve the top port for the fluid manifold. Belts cross its drops below ground.
        if not items(f, k, "results"):
            b.rails = dict(zip(ins, (-3, -4), strict=True))
            b.low, b.high = -6, 3
        elif not ins:
            b.rails = {k: 3}
            b.low, b.high = -5, 3
        else:
            b.rails = {k: 3, ins[0]: -3}
            if len(ins) > 1:
                b.rails[ins[1]] = 4
            b.low, b.high = -6, max(b.rails.values())
        b.n = ceil(
            max(
                [cycles / speed(f, k, slots), b.rate / 390]
                + [q / (105 if abs(b.rails[a]) == 4 else 390) for a, q in b.needs.items()]
            )
            * MARGIN
        )
    elif f.types[k] == "electric-furnace":
        # Single-sided handling leaves the back of the row for staggered beacons.
        b.rails = {ins[0]: 3, k: 4}
        b.low, b.high = -4, 4
        smelting(f, b, MARGIN)
    else:
        b.rails = {k: 3}
        if len(ins) == 4:
            b.pair = tuple(ins[-2:])
            b.rails.update({ins[0]: -3, ins[1]: 4, ins[2]: -5, ins[3]: -7})
        else:
            for i, offset in zip(ins, (-3, -4, 4), strict=False):
                b.rails[i] = offset
        b.low, b.high = min(b.rails.values()), max(b.rails.values())
        b.n = ceil(
            max(
                [cycles / speed(f, k, slots), b.rate / 390]
                + [q / (100 if abs(b.rails[a]) >= 4 else 390) for a, q in b.needs.items()]
            )
            * MARGIN
        )
        if k in SCIENCES and k not in f.loadouts:
            # Size the final clock close to the requested rate to prevent
            # a faster branch from consuming the reserve of a slower one.
            candidates = []
            for n in range(b.n, b.n + 12):
                for total in range(slots * n + 1):
                    cap = speed(f, k, 0) * (n + total * boost) * out
                    if cap >= b.rate * Fraction(109, 100):
                        candidates.append((cap, n, total))
            _, b.n, total = min(candidates)
            b.mods = tuple(total // b.n + (i < total % b.n) for i in range(b.n))
    # The splitter rail needs two tiles per additional outgoing branch.
    if not b.beacons:
        b.n = max(b.n, ceil(2 * (len(b.consumers) - 1) / 3))
    if not b.mods:
        b.mods = (slots,) * b.n


def _row_limits(graph, jobs, f):
    """Propagate single-row capacities from extraction to the final consumers.

    A row has one rail per input. Each rail needs both a lane and a producer
    that can feed it. Quantities here are in product units per minute, except
    for fluid-only outputs where the mixed row is sized by crafts per minute.
    """
    tech = f.tech
    lane = lane_rate(tech) * Fraction(5, 6)
    limits = {}
    for key in nx.topological_sort(graph):
        if key in RAW or key in f.external:
            limits[key] = 2 * lane
            continue
        _, needs = jobs[key]
        out = next(
            (
                Fraction(i["amount"])
                for i in tech.recipes[key]["results"]
                if i["type"] == "item" and i["name"] == key
            ),
            Fraction(1),
        )
        limits[key] = min(
            [lane, row_throughput(f, key, jobs[key][0])]
            + [min(lane, limits[src]) * out / amount for src, amount in needs.items()]
        )
    return limits


def _partition(demands, limit, fanout=None):
    """Share producers where possible, splitting external loads into equal rows."""
    normal = {}
    split = []
    for port, amount in demands.items():
        if amount <= limit:
            normal[port] = amount
        else:
            # Internal requests are bounded before their consumers are sized.
            # Only an outlet or a fluid header can span several such consumers.
            if port not in ("sink", "fluid"):
                raise ValueError(f"Inconsistent upstream row sizing for {port}")
            count = ceil(amount / limit)
            split.extend({port: amount / count} for _ in range(count))
    return split + _bins(normal, limit, fanout=fanout)


def mapping(f):
    # Material demand is partitioned before placement so each branch has a
    # continuous lane upstream, including repeated producers of one item.
    g = nx.DiGraph()
    jobs = {}
    loads = defaultdict(dict)
    for k in f.cycles:
        if not items(f, k) and not items(f, k, "results"):
            continue
        coupled, needs = local_inputs(f, k)
        jobs[k] = coupled, needs
        g.add_node(k)
        g.add_edges_from((a, k) for a in needs)
        if k in f.targets and k not in f.tech.fluids:
            loads[k]["sink"] = Fraction(f.targets[k])
        if not items(f, k, "results"):
            loads[k]["fluid"] = f.cycles[k]
    banks = {}
    for key in sorted(f.targets.keys() & f.external.keys()):
        # A parent output may be supplied directly by a fixed module.
        g.add_node(key)
        loads[key]["sink"] = Fraction(f.targets[key])
    for port, record in f.receivers.items():
        g.add_node(record["item"])
        loads[record["item"]][port] = Fraction(record["rate"])
    f.links = {}
    # Synthesis can change row counts. Recreate the partition instead of
    # retaining parallel input pins from the preliminary planning estimate.
    f.inputs = {k: v for k, v in f.inputs.items() if "#" not in k}
    limits = _row_limits(g, jobs, f)
    for k in reversed(list(nx.topological_sort(g))):
        if not loads[k]:
            continue
        if k in f.external:
            # Fixed sources have zero movable area. Their branches still take
            # part in placement, lane partitioning, routing and connectivity.
            from ..interfaces import partition_ports

            partition_ports(f, k, loads[k], banks, limits[k])
            continue
        local, needs = jobs.get(k, (None, {}))
        out = 1 if k in RAW else items(f, k, "results").get(k, 1)
        # A collector has one straight pin or a two-way splitter.
        groups = _partition(loads[k], limits[k], fanout=2 if k in RAW else None)
        for i, group in enumerate(groups):
            rate = sum(group.values())
            b = Bank(
                f"{k}/{i}", k, rate, {a: q * rate / out for a, q in needs.items()}, group, local
            )
            size(f, b)
            banks[b.id] = b
            for dst in group:
                if dst in banks:
                    banks[dst].sources[k] = b.id
            for a, q in b.needs.items():
                loads[a][b.id] = q
    return banks


def place_rows(f, bs, seed=0):
    from random import Random

    rnd = Random(seed)
    pending = {b.id for b in bs.values() if b.key not in RAW}
    # Bank clearance also accommodates power substations.
    bottom = {WEST: -75, EAST: -22}
    cross = set()
    taps = defaultdict(list)
    priority = {k: rnd.random() for k in sorted(pending)}
    while pending:
        choices = []
        for key in sorted(pending):
            b = bs[key]
            if pending.intersection(b.sources.values()):
                continue
            for side in [WEST, EAST]:
                if b.key in SCIENCES and side == WEST or f.fluid(b.key) and side == EAST:
                    continue
                if side == WEST and 3 * b.n + (3 if b.pair else 0) > 45 or b.n > 24:
                    continue
                y = bottom[side] - b.high
                for a, k in b.sources.items():
                    y = min(y, bs[k].out - 3 - b.rails[a])
                while any(
                    y + offset in cross for a, offset in b.rails.items() if a not in SCIENCES
                ):
                    y -= 1
                while any(
                    any(abs(y + b.rails[a] - v) < 2 for v in taps[k]) for a, k in b.sources.items()
                ):
                    y -= 1
                    while any(y + v in cross for v in b.rails.values()):
                        y -= 1
                closed = sum(len(taps[k]) + 1 == len(bs[k].consumers) for k in b.sources.values())
                bonus = (closed - (b.key not in SCIENCES and b.key in b.rails)) * 6
                choices.append((-y - bonus - 12 * priority[key], key, side, y))
        if not choices:
            raise ValueError("No bank fits")
        _, key, side, y = min(choices)
        b = bs[key]
        b.center = y
        b.side = side
        bottom[side] = y + b.low - 3
        for a, k in b.sources.items():
            taps[k].append(b.y(a))
        cross.update(b.y(a) for a in b.rails if a not in SCIENCES)
        pending.remove(key)
    return bottom


def intervals(bs):
    return {
        b.id: (min(bs[v].y(b.key) for v in b.consumers), b.out)
        for b in bs.values()
        if b.key in b.rails and b.key not in SCIENCES
    }
