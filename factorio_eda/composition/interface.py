"""Recover fixed machinery and flexible access from routed catalog snapshots."""

import json
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, replace
from fractions import Fraction
from pathlib import Path

from ..database import Design
from ..database.geometry import bounds
from ..problem import Rect
from ..structures import Candidate
from ..structures.seams import Link
from ..structures.search import Sketch, Tap, step, tiles


def load_cells(directory, source, tech):
    manifest = json.loads((directory / "catalog.json").read_text())
    if manifest["schema"] != 1 or manifest["technology"] != asdict(source.technology):
        raise ValueError("Catalog schema or technology mismatch")
    result = []
    for record in manifest["candidates"]:
        file = record["checkpoint"]
        if Path(file).name != file or not file.endswith(".json"):
            raise ValueError("Expected a local cell checkpoint")
        result.append(
            Candidate(
                Design.load(directory / file, tech),
                {**record, "origin": directory.name + "/" + Path(file).stem},
            )
        )
    return result


@dataclass
class Part:
    sketch: Sketch
    links: tuple[Link, ...]
    # Each entry names one selected cell and its parent machine IDs.
    members: tuple[tuple[str, tuple[str, ...]], ...]
    joins: tuple[dict, ...] = ()

    @property
    def boxes(self):
        return self.sketch.boxes

    def fixed(self):
        occupied = {p for b in self.boxes.values() for p in tiles(b)}
        occupied.update(p for sites in self.sketch.direct.values() for p, _ in sites)
        for link in self.links:
            occupied.update(link.path())
            occupied.update((link.source.arm, link.sink.arm))
        return occupied

    def transform(self, dx=0, dy=0, turns=0, mirror=False):
        """Rigid isometries on the tile lattice. Lanes are reassigned after reflection."""

        def tile(p):
            x, y = p
            if mirror:
                x = -x
            for _ in range(turns):
                x, y = -y, x
            return x + dx, y + dy

        def turn(r):
            return (turns + (-r if mirror else r)) % 4

        def tap(t):
            return replace(t, arm=tile(t.arm), face=turn(t.face))

        boxes = {}
        for mid, b in self.boxes.items():
            a, c = tile((b.x, b.y)), tile((b.x + b.width - 1, b.y + b.height - 1))
            boxes[mid] = Rect(
                min(a[0], c[0]), min(a[1], c[1]), abs(a[0] - c[0]) + 1, abs(a[1] - c[1]) + 1
            )
        direct = {
            net: tuple((tile(p), turn(r)) for p, r in sites)
            for net, sites in self.sketch.direct.items()
        }
        links = tuple(
            replace(e, source=tap(e.source), sink=tap(e.sink), turns=turn(e.turns))
            for e in self.links
        )
        return Part(
            Sketch(boxes, direct, tuple(map(tap, self.sketch.taps))),
            links,
            self.members,
            self.joins,
        )


def _validate_bindings(net, cell):
    d = cell.design
    ids = {m.id for m in d.implementation.machines}
    if not ids or any(m != net.machines.get(m.id) for m in d.implementation.machines):
        raise ValueError("Cell machine mapping differs from the parent graph")
    parent = net.analysis.design
    if (
        d.problem.surface != parent.problem.surface
        or d.problem.quality_cap != parent.problem.quality_cap
    ):
        raise ValueError("Cell surface or quality policy differs from parent")
    operations = {p.id: p for p in parent.production.processes}
    if any(
        p.id not in operations
        or replace(p, cycles_per_minute=operations[p.id].cycles_per_minute) != operations[p.id]
        for p in d.production.processes
    ):
        raise ValueError("Cell operations differ from parent")
    inner, cut = net.partition(ids)
    local = {t.id: t for t in d.implementation.transfers}
    for e in inner:
        if local.pop(e.id, None) != e:
            raise ValueError(f"Cell lost parent transfer {e.id}")
    ports = {(p.owner, p.side, p.material): p for p in cut}
    exposed = {t.id: t for t in (*d.problem.supplies, *d.problem.targets)}
    for pin in cell.info["ports"]:
        terminal = exposed.pop(pin["id"], None)
        if terminal is None or (
            terminal.name,
            terminal.quality,
            terminal.tile,
            terminal.lane,
            terminal.per_minute,
        ) != (
            pin["material"],
            pin["quality"],
            tuple(pin["tile"]),
            pin["lane"],
            Fraction(pin["per_minute"]),
        ):
            raise ValueError("Incorrect cell terminal contract")
        for link in pin["bindings"]:
            e = local.pop(link["local"], None)
            mid = link["machine"]
            expected = (terminal.id, mid) if pin["side"] == "in" else (mid, terminal.id)
            if e is None or (e.source, e.destination) != expected:
                raise ValueError("Incorrect local binding")
            port = ports.pop((mid, pin["side"], e.material), None)
            if (
                port is None
                or port.rate != e.per_minute
                or sorted(port.transfers) != sorted(link["original"])
            ):
                raise ValueError(f"Incorrect parent binding at {mid}")
    if local or ports or exposed:
        raise ValueError("Incomplete parent bindings")


def interface(net, cell, label):
    """A composed block enters through exactly the same path as a leaf cell."""
    d = cell.design
    a = d.validate(net.tech)
    if not d.routing:
        raise ValueError("Cell must be routed")
    _validate_bindings(net, cell)
    space = a.space
    machines = tuple(m.id for m in d.implementation.machines)
    boxes = {k: space.boxes[k] for k in machines}
    channels = {c.id: c for c in d.routing.channels}
    edges = {e.id: e for e in d.implementation.transfers}
    direct = defaultdict(list)
    taps = []
    pieces = []
    amounts = Counter()
    lanes = defaultdict(Counter)

    def hand(mid, side, material, c):
        b = space.boxes[c.entity]
        face = (space.world[c.entity].turns + (2 if side == "out" else 0)) % 4
        reach = 2 if space.prototypes[c.entity] == "long-handed-inserter" else 1
        return Tap(mid, side, material, Fraction(), face, (b.x, b.y), reach)

    for route in d.routing.paths:
        e = edges[route.transfer]
        path = [channels[k] for k in route.channels]
        if e.source in boxes and e.destination in boxes:
            if len(path) == 1:
                h = path[0].entity
                if space.prototypes[h] != "fast-inserter":
                    raise ValueError("Expected direct fast inserter")
                direct[e.id].append(((space.boxes[h].x, space.boxes[h].y), space.world[h].turns))
            else:
                src = hand(e.source, "out", e.material, path[0])
                dst = hand(e.destination, "in", e.material, path[-1])
                link = Link(e.id, src, dst, space.world[path[1].entity].turns, route.per_minute)
                if link.path() != tuple(
                    (space.boxes[c.entity].x, space.boxes[c.entity].y) for c in path[1:-1]
                ):
                    raise ValueError("Only straight internal seams can be reopened")
                pieces.append(link)
                amounts[src] += route.per_minute
                amounts[dst] += route.per_minute
        else:
            if e.source in boxes:
                t = hand(e.source, "out", e.material, path[0])
                terminal, rail = e.destination, path[-1]
            else:
                t = hand(e.destination, "in", e.material, path[-1])
                terminal, rail = e.source, path[0]
            lanes[terminal][rail.kind] += route.per_minute
            taps.append(replace(t, rate=route.per_minute))
    links = tuple(
        replace(
            e,
            source=replace(e.source, rate=amounts[e.source]),
            sink=replace(e.sink, rate=amounts[e.sink]),
        )
        for e in pieces
    )
    ports = []
    for pin in cell.info["ports"]:
        entry = pin["side"] == "in"
        approach = step(pin["tile"], (pin["direction"] + (2 if entry else 0)) % 4)
        if 0 <= approach[0] < d.problem.width and 0 <= approach[1] < d.problem.height:
            raise ValueError("Terminal does not escape the cell")
        belt = space.occupancy[tuple(pin["tile"])]
        if space.world[belt].turns != pin["belt_direction"]:
            raise ValueError("Terminal belt orientation mismatch")
        ports.append(
            {
                **pin,
                "approach": list(approach),
                "belt": space.prototypes[belt],
                "lane_capacity": str(
                    Fraction(str(net.tech.entities[space.prototypes[belt]]["speed"])) * 14400
                ),
                "lane_loads": {k: str(v) for k, v in lanes[pin["id"]].items()},
            }
        )
    part = Part(
        Sketch(boxes, {k: tuple(v) for k, v in direct.items()}, tuple(taps)),
        links,
        ((label, machines),),
        tuple(cell.info.get("block", {}).get("joins", ())),
    )
    return part, ports


def dimensions(part):
    extents = [*part.boxes.values()]
    for t in part.sketch.taps:
        extents.append(Rect(*t.belt, 1, 1))
    for link in part.links:
        extents.extend(Rect(*t.belt, 1, 1) for t in (link.source, link.sink))
    return bounds(extents)
