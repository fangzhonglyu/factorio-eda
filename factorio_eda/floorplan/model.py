"""Reusable placed hierarchy and exact flow contracts for map routing."""

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from fractions import Fraction
from math import ceil

from ..composition.interface import interface
from ..database import Channel, Layout, Placement, Pose, Wire
from ..problem import Rect
from ..structures.physical import _power
from ..structures.search import Tile, tiles


@dataclass(frozen=True)
class Pin:
    tile: Tile
    direction: int
    lane: str | None = None


@dataclass(frozen=True)
class Half:
    fraction: Fraction
    path: tuple[Channel, ...]


@dataclass
class Macro:
    name: str
    size: Tile
    members: tuple[str, ...]
    layout: Layout
    wires: tuple[Wire, ...]
    internal: dict
    inputs: dict
    outputs: dict
    patch: Rect | None = None


@dataclass(frozen=True)
class Site:
    x: int
    y: int
    turns: int

    def rect(self, m):
        w, h = m.size
        if self.turns % 2:
            w, h = h, w
        return Rect(self.x, self.y, w, h)

    def pose(self, m):
        b = self.rect(m)
        return Pose(
            2 * (self.x + (b.width if self.turns in (1, 2) else 0)),
            2 * (self.y + (b.height if self.turns in (2, 3) else 0)),
            self.turns,
        )

    def pin(self, m, pin):
        pose = self.pose(m).compose(Pose.tile(*pin.tile, turns=pin.direction))
        return Pin((pose.x2 // 2, pose.y2 // 2), pose.turns, pin.lane)


def template(net, candidate, name):
    """Recover paths on each side of the cut, before local terminal IDs disappear."""
    _, ports = interface(net, candidate, name)
    d = candidate.design
    cs = {c.id: c for c in d.routing.channels}
    edges = {t.id: t for t in d.implementation.transfers}
    paths = defaultdict(list)
    for r in d.routing.paths:
        paths[r.transfer].append(
            Half(r.per_minute / edges[r.transfer].per_minute, tuple(cs[k] for k in r.channels))
        )
    inputs, outputs = {}, {}
    for p in ports:
        pin = Pin(tuple(p["approach"]), p["direction"], p["lane"])
        side = inputs if p["side"] == "in" else outputs
        for b in p["bindings"]:
            halves = paths.pop(b["local"])
            for eid in b["original"]:
                side[eid] = pin, halves
    return Macro(
        name,
        (d.problem.width, d.problem.height),
        tuple(m.id for m in d.implementation.machines),
        d.layout,
        d.routing.wires,
        dict(paths),
        inputs,
        outputs,
    )


def drill_row(net, op, eq):
    """Two facing rows on one solid deposit, with a common collection belt."""
    tech = net.tech
    source = net.analysis.design
    patch = next(p for p in source.problem.patches if p.id == op.patch)
    machines = [m for m in source.implementation.machines if m.operation == op.id]
    if not machines or any(m.prototype != "electric-mining-drill" for m in machines):
        raise ValueError("Deposit placement currently supports electric mining drills")
    proto = tech.entities[machines[0].prototype]
    lo, hi = proto["collision_box"]
    width = proto.get("tile_width", ceil(hi[0] - lo[0]))
    height = proto.get("tile_height", ceil(hi[1] - lo[1]))
    drop_x, drop_y = proto["vector_to_place_result"]
    pitch = (height + 1) // 2
    if not (width % 2 and height % 2 and drop_x == 0 and round(-drop_y) == pitch):
        raise ValueError("Drill output must reach the tile just beyond its footprint")
    w = width * ceil(len(machines) / 2)
    # Leave a pole row outside each bank. All occupied sites stay on the patch.
    central = height + 1
    area = Rect(0, 0, w, 2 * central + 1)
    occupied = {(x, central) for x in range(w)}
    belts = [
        Placement(f"collector-{x}", Pose.tile(x, central, 1), prototype=eq.belt) for x in range(w)
    ]
    placements = list(belts)
    loads = []
    outputs = {}
    pin = Pin((w, central), 1)
    for j, m in enumerate(machines):
        x, y = width * (j // 2) + width // 2, central + (pitch if j % 2 else -pitch)
        placements.append(Placement(m.id, Pose.tile(x, y, 0 if j % 2 else 2)))
        occupied.update(tiles(Rect(x - width // 2, y - height // 2, width, height)))
        loads.append((2 * x + 1, 2 * y + 1))
        lane = "right" if j % 2 else "left"
        for e in net.analysis.connectivity.outgoing[m.id]:
            if e.material.name != patch.resource or e.material.kind != "item":
                raise ValueError("Mining byproducts need a separate collection network")
            outputs[e.id] = (
                pin,
                [
                    Half(
                        Fraction(1),
                        tuple(
                            Channel(b.id + "-" + lane, b.id, lane, eq.lane_rate) for b in belts[x:]
                        ),
                    )
                ],
            )
    power = _power(area, loads, occupied, tech.entities[eq.pole])
    if not power:
        raise ValueError(f"Cannot power mining group {op.id}")
    poles, wires = power
    placements.extend(
        Placement(f"pole-{i}", Pose.tile(*p), prototype=eq.pole) for i, p in enumerate(poles)
    )
    return Macro(
        op.id,
        (w, area.height),
        tuple(m.id for m in machines),
        Layout(tuple(placements)),
        tuple(Wire(f"pole-{a}", f"pole-{b}") for a, b in wires),
        {},
        {},
        outputs,
        patch.area,
    )


@dataclass(frozen=True)
class End:
    index: int | None
    pin: Pin

    def at(self, macros, sites):
        if self.index is None:
            return self.pin
        return sites[self.index].pin(macros[self.index], self.pin)


@dataclass
class Flow:
    edge: str
    rate: Fraction
    lane: str
    prefix: tuple
    suffix: tuple


@dataclass
class Net:
    start: End
    end: End
    flows: list

    @property
    def rate(self):
        return sum(f.rate for f in self.flows)


def connect(source, macros, eq):
    """Bind original transfers to physically distinct trunks and their two lanes."""
    owners = {mid: i for i, m in enumerate(macros) for mid in m.members}
    if Counter(k for m in macros for k in m.members) != Counter(
        m.id for m in source.implementation.machines
    ):
        raise ValueError("Placement requires exactly one owner per mapped machine")
    terminals = {p.id: p for p in (*source.problem.targets, *source.problem.supplies)}
    grouped = defaultdict(list)
    for e in source.implementation.transfers:
        a, b = owners.get(e.source), owners.get(e.destination)
        if a == b and a is not None:
            if e.id not in macros[a].internal:
                raise ValueError(f"Missing internal net {e.id}")
            continue
        if a is None:
            port = terminals[e.source]
            src, prefix = Pin(port.tile, -1, port.lane), [Half(Fraction(1), ())]
        else:
            src, prefix = macros[a].outputs[e.id]
        if b is None:
            port = terminals[e.destination]
            dst, suffix = Pin(port.tile, -1, port.lane), [Half(Fraction(1), ())]
        else:
            dst, suffix = macros[b].inputs[e.id]
        key = End(a, replace(src, lane=None)), End(b, replace(dst, lane=None))
        for head in prefix:
            for tail in suffix:
                # A single-material pickup can draw from either lane. Its
                # upstream producer determines which lane to reserve.
                lane = (
                    head.path[-1].kind
                    if head.path
                    else src.lane or dst.lane or (tail.path[0].kind if tail.path else "left")
                )
                if dst.lane and dst.lane != lane:
                    raise ValueError(f"Conflicting lanes on {e.id}")
                grouped[key].append(
                    Flow(
                        e.id,
                        e.per_minute * head.fraction * tail.fraction,
                        lane,
                        head.path,
                        tuple(
                            replace(c, kind=lane) if c.kind in ("left", "right") else c
                            for c in tail.path
                        ),
                    )
                )
    nets = [Net(s, t, flows) for (s, t), flows in grouped.items()]
    loads = Counter()
    materials = {}
    edges = {e.id: e for e in source.implementation.transfers}
    for trunk in nets:
        for flow in trunk.flows:
            for side, port in (("out", trunk.start), ("in", trunk.end)):
                key = side, port, flow.lane
                item = edges[flow.edge].material
                if materials.setdefault(key, item) != item:
                    raise ValueError("A trunk lane has conflicting material or grade")
                loads[key] += flow.rate
                if loads[key] > eq.lane_rate:
                    raise ValueError("A trunk lane exceeds its transport capacity")
    return nets
