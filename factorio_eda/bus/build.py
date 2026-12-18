"""Realize a southbound distribution bus, with one continuous path per transfer."""

from collections import defaultdict
from dataclasses import dataclass

from ..database import (
    Channel,
    Group,
    Implementation,
    Layout,
    PassInfo,
    Placement,
    Pose,
    Route,
    Routing,
    Transfer,
    Wire,
)
from ..floorplan.build import power
from ..structures.physical import _power


@dataclass(frozen=True)
class Contact:
    owner: str
    x: int
    arm: str | None
    lane: str | None = None


class LayoutBuilder:
    def __init__(self, source, tech, eq, rows):
        self.source = source
        self.tech = tech
        self.eq = eq
        self.rows = rows
        self.groups = []
        self.objects = []
        self.wires = []
        self.channels = {}
        self.transfers = []
        self.routes = []
        self.belts = {}
        self.pins = {}
        self.spans = defaultdict(list)
        self.identifiers = {m.id for b in rows.values() for m in b.machines}
        self.identifiers.update(t.id for t in source.problem.targets)
        self.identifiers.update(rows)
        for b in rows.values():
            self.spans[b.trunk].append((b.y(b.output), max(b.consumers.values())))

    def unique(self, name):
        while name in self.identifiers:
            name += "_"
        self.identifiers.add(name)
        return name

    def channel(self, name, kind, rate):
        key = name, kind
        if key not in self.channels:
            self.channels[key] = Channel(self.unique(f"c{len(self.channels)}"), name, kind, rate)
        return self.channels[key].id

    def install(self, b):
        """Place machine bodies and contacts before constructing their shared belts."""
        box = b.bounds
        self.groups.append(Group(b.key, Pose(2 * box.x, 2 * box.y)))
        loads = []
        occupied = {
            (x, b.y(m)) for m in (b.output, *b.needs) for x in range(box.x, box.x + box.width)
        }

        def place(name, x, y, turns=0, proto=None):
            self.objects.append(
                Placement(name, Pose.tile(x - box.x, y - box.y, turns), b.key, proto)
            )
            occupied.add((x, y))
            loads.append((2 * x + 1, 2 * y + 1))

        for i, m in enumerate(b.machines):
            col = i // 2 if b.patch else i
            x = b.front + b.side * (3 * col + 1)
            y = b.center
            if b.patch:
                y += 2 if i % 2 else -2
            place(m.id, x, y, 2 if b.patch and i % 2 == 0 else 0)
            occupied.update((x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1))
            if b.patch:
                left = (i % 2 == 0) == (b.side < 0)
                self.pins[m.id, b.output] = Contact(m.id, x, None, "left" if left else "right")
                continue
            for item, s in b.rails.items():
                outgoing = item == b.output
                ax = x + (s.reach - 1) * b.side
                ay = y + (2 if s.face == 2 else -2)
                hand = self.unique(f"arm-{len(self.objects)}")
                facing = (s.face + 2) % 4 if outgoing else s.face
                place(
                    hand,
                    ax,
                    ay,
                    facing,
                    "long-handed-inserter" if s.reach == 2 else self.eq.inserter,
                )
                cid = self.channel(
                    hand, "inserter", self.eq.long_rate if s.reach == 2 else self.eq.arm_rate
                )
                direction = 1 if b.side < 0 else 3
                lane = "left" if (direction - s.face) % 4 == 1 else "right"
                self.pins[m.id, item] = Contact(m.id, ax, cid, lane if outgoing else None)
        supply = _power(box, loads, occupied, self.tech.entities[self.eq.pole])
        if supply is None:
            raise ValueError(f"No connected pole placement in {b.key}")
        posts, lines = supply
        names = []
        for x, y in posts:
            key = self.unique(f"pole-{len(self.objects)}")
            names.append(key)
            place(key, x, y, 0, self.eq.pole)
        self.wires.extend(Wire(names[a], names[c]) for a, c in lines)

    def conveyor(self, x, y, turns, lane, role=None):
        """Shared belt identity and capacity are independent of route ownership."""
        key = (x, y)
        use = turns, role
        if key not in self.belts:
            name = self.unique(f"belt-{len(self.belts)}")
            self.belts[key] = name, use
            if role == "split":
                proto = self.eq.belt.replace("transport-belt", "splitter")
                pose = Pose(2 * x + 2, 2 * y + 1, turns)
                self.objects.append(Placement(name, pose, prototype=proto))
            else:
                proto = self.eq.underground if role else self.eq.belt
                self.objects.append(
                    Placement(name, Pose.tile(x, y, turns), prototype=proto, underground=role)
                )
        name, existing = self.belts[key]
        if use != existing:
            raise ValueError(f"Conflicting belt directions at {key}")
        return self.channel(name, lane, self.eq.lane_rate)

    def lateral(self, x, end, y, lane, trunk):
        """Pass beneath every live intervening bus column, including splitters."""
        sign = 1 if end > x else -1
        turns = 1 if sign == 1 else 3
        hidden = set()
        mouths = {}
        for pos, spans in self.spans.items():
            if pos == trunk or not min(x, end) < pos < max(x, end):
                continue
            if any(top <= y <= bottom for top, bottom in spans):
                mouths[pos - 2 * sign] = "input"
                mouths[pos + 2 * sign] = "output"
                hidden.update((pos - 1, pos, pos + 1))
        return [
            self.conveyor(u, y, turns, lane, mouths.get(u))
            for u in range(x, end, sign)
            if u not in hidden
        ]

    def transfer(self, b, src, dst, bank, rate):
        sink = self.rows.get(bank)
        x = b.trunk
        top = b.y(b.output)
        end = b.consumers[bank]
        lane = src.lane
        channels = [] if src.arm is None else [src.arm]
        channels.extend(self.lateral(src.x, x, top, lane, x))
        branches = {
            y - 1: self.rows[k].side
            for k, y in b.consumers.items()
            if y != max(b.consumers.values())
        }
        for y in range(top, end):
            if y in branches:
                channels.append(self.conveyor(min(x, x + branches[y]), y, 2, lane, "split"))
            else:
                channels.append(self.conveyor(x, y, 2, lane))
        if sink is None:
            channels.append(self.conveyor(x, end, 2, lane))
        else:
            start = x + branches.get(end - 1, 0)
            channels.extend(self.lateral(start, dst.x + sink.side, end, lane, x))
            channels.append(dst.arm)
        key = self.unique(f"net-{len(self.transfers)}")
        self.transfers.append(Transfer(key, src.owner, dst.owner, b.output, rate))
        self.routes.append(Route(key, rate, tuple(channels)))

    def connect(self, b):
        """Bind each physical stream once, retaining exact rational machine rates."""
        supply = b.rate / len(b.machines)
        i = 0
        left = supply
        for bank in sorted(b.demands, key=b.consumers.get):
            if bank in self.rows:
                receivers = [self.pins[m.id, b.output] for m in self.rows[bank].machines]
            else:
                receivers = [Contact(bank, b.trunk, None)]
            for dst in receivers:
                need = b.demands[bank] / len(receivers)
                while need:
                    src = self.pins[b.machines[i].id, b.output]
                    rate = min(need, left)
                    self.transfer(b, src, dst, bank, rate)
                    need -= rate
                    left -= rate
                    if not left:
                        i += 1
                        left = supply
        if i != len(b.machines):
            raise ValueError(f"Unused supply at {b.key}")

    def finish(self):
        for b in self.rows.values():
            self.install(b)
        for b in self.rows.values():
            self.connect(b)
        machines = tuple(m for b in self.rows.values() for m in b.machines)
        stage = PassInfo("bank-mapping", "1")
        design = self.source.with_stage(Implementation(machines, tuple(self.transfers)), stage)

        def placed():
            return design.with_stage(
                Layout(tuple(self.objects), tuple(self.groups)), PassInfo("bus-placement", "1")
            )

        bridges = power(placed(), self.tech, self.wires, self.eq.pole, self.unique)
        self.objects.extend(bridges)
        result = placed().with_stage(
            Routing(tuple(self.channels.values()), tuple(self.routes), tuple(self.wires)),
            PassInfo("interval-bus", "1"),
        )
        result.validate(self.tech)
        return result
