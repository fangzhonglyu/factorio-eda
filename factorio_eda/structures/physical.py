"""Resolve lane sharing, local power, individual inserters and transfer reservations."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from fractions import Fraction
from math import floor

from ..database import (
    Channel,
    Design,
    Draw,
    Group,
    Implementation,
    Layout,
    PassInfo,
    Placement,
    Pose,
    Production,
    Route,
    Routing,
    Transfer,
    Wire,
)
from ..database.geometry import bounds
from ..problem import Problem, Rect, Target
from . import seams
from .groups import Network
from .search import Sketch, Tap, Tile, step, tiles
from .transport import route_tracks, terminal_streams


@dataclass(frozen=True)
class Equipment:
    inserter: str
    arm_rate: Fraction
    belt: str
    lane_rate: Fraction
    pole: str
    long_rate: Fraction = Fraction()
    underground: str | None = None
    dual_lane: bool = False
    shared_pickups: bool = False


@dataclass
class Physical:
    sketch: Sketch
    area: Rect
    lines: tuple
    poles: tuple[Tile, ...]
    wires: tuple[tuple[int, int], ...]
    assignments: dict[Tap, str]
    tunnels: dict[Tile, str] = field(default_factory=dict)
    links: tuple[seams.Link, ...] = ()

    @property
    def cost(self):
        return (
            self.area.width * self.area.height,
            len(self.lines),
            sum(len(path) for path, _, _ in self.lines)
            + len({tile for link in self.links for tile in link.path()}),
            len(self.poles),
        )


def _power(area, loads, obstacles, proto):
    """Cover machine centers and arms. Grow one wire-connected set of poles."""
    radius = floor(proto["supply_area_distance"])
    reach2 = proto["maximum_wire_distance"] ** 2
    sites = sorted(set(tiles(area)) - obstacles)
    if not sites:
        return None
    # Coordinates are doubled so an even-sized entity keeps its exact center.
    covers = {
        p: {
            (x, y)
            for x, y in loads
            if abs(2 * p[0] + 1 - x) <= 2 * radius and abs(2 * p[1] + 1 - y) <= 2 * radius
        }
        for p in sites
    }
    poles, wires = [], []
    remaining = set(loads)
    while remaining:
        best = None
        for site, covered in covers.items():
            count = len(covered & remaining)
            if not count:
                continue
            distance, parent = min(
                (((x - site[0]) ** 2 + (y - site[1]) ** 2, i) for i, (x, y) in enumerate(poles)),
                default=(0, 0),
            )
            if distance > reach2:
                continue
            key = (-count, distance, site, parent)
            if best is None or key < best:
                best = key
        if best is None:
            return None
        _, _, site, parent = best
        if poles:
            wires.append((parent, len(poles)))
        poles.append(site)
        remaining -= covers[site]
    return tuple(poles), tuple(wires)


def physical(
    sketch: Sketch,
    equipment: Equipment,
    tech,
    *,
    isolate=None,
    through=False,
    balance_ends=False,
    links=(),
    sinks=None,
) -> Physical | None:
    """Global checks after copying a unit. Every reserved tile has exactly one owner."""
    occupied = set()
    loads = []
    for box in sketch.boxes.values():
        cells = set(tiles(box))
        if occupied & cells:
            return None
        occupied.update(cells)
        loads.append((2 * box.x + box.width, 2 * box.y + box.height))
    arms = [p for sites in sketch.direct.values() for p, _ in sites]
    by_site = defaultdict(list)
    reservation = seams.reserve(links, equipment)
    if reservation is None:
        return None
    internal, guards, contacts = reservation
    if occupied & internal:
        return None
    occupied.update(internal)
    for tap in (*sketch.taps, *contacts):
        if tap.rate > (equipment.arm_rate if tap.reach == 1 else equipment.long_rate):
            return None
        by_site[tap.arm].append(tap)
    for site, taps in by_site.items():
        if len(taps) > 1:
            a = taps[0]
            short = a.reach == 1
            arm = equipment.inserter if short else "long-handed-inserter"
            if not (
                equipment.shared_pickups
                and equipment.dual_lane
                and len(taps) == 2
                and a.can_share(taps[1], equipment.arm_rate if short else equipment.long_rate)
                and tech.entities[arm].get("filter_count", 0) >= 2
            ):
                return None
        arms.append(site)
    if len(set(arms)) != len(arms) or occupied.intersection(arms):
        return None
    occupied.update(arms)
    loads.extend((2 * x + 1, 2 * y + 1) for x, y in arms)
    lanes = defaultdict(list)
    for tap in sketch.taps:
        lanes[tap.lane].append(tap)
    # Reserve straight access all the way to the local boundary. Jointly
    # choose the end of each lane so two ports never claim the same corner.
    extent = occupied | {t.belt for t in sketch.taps}
    xs, ys = zip(*extent, strict=True)
    area = Rect(min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1)

    reach = tech.entities[equipment.underground]["max_distance"] if equipment.underground else 0

    def supply(belts):
        return _power(area, loads, occupied | belts, tech.entities[equipment.pole])

    result = route_tracks(
        area,
        lanes,
        occupied,
        equipment,
        reach,
        isolate,
        supply,
        through=through,
        balance_ends=balance_ends,
        internal=internal,
        guards=guards,
        sinks=sinks,
    )
    if result is None:
        return None
    lines, tunnels, power, assignments = result
    return Physical(sketch, area, lines, *power, assignments, tunnels, links)


def build(
    network: Network, plan: Physical, units, eq: Equipment, *, algorithm="structure-discovery"
):
    """Materialize a standalone cell plus the parent transfer IDs bound to every port."""
    parent = network.analysis.design
    sk = plan.sketch
    inner, cut = network.partition(sk.boxes)
    machines = tuple(network.machines[k] for k in sorted(sk.boxes))
    cycles = Counter()
    for m in machines:
        cycles[m.operation] += m.cycles_per_minute
    processes = tuple(
        replace(p, cycles_per_minute=cycles[p.id])
        for p in parent.production.processes
        if p.id in cycles
    )
    amounts = {(p.owner, p.side, p.material): p for p in cut}
    ids = set(sk.boxes) | {e.id for e in inner} | set(cycles)

    def allocate(label):
        while label in ids:
            label += "_"
        ids.add(label)
        return label

    def local(p):
        return p[0] - plan.area.x, p[1] - plan.area.y

    groups, placements, channels, routes = [], [], [], []
    transfers = list(inner)
    supplies, targets, draws, ports = [], [], [], []
    owners = {}
    for i, unit in enumerate(units):
        group = allocate(f"unit-{i + 1}")
        box = bounds(sk.boxes[mid] for mid in unit)
        groups.append(Group(group, Pose(2 * (box.x - plan.area.x), 2 * (box.y - plan.area.y))))
        for mid in unit:
            b = sk.boxes[mid]
            placements.append(
                Placement(
                    mid, Pose(2 * (b.x - box.x) + b.width, 2 * (b.y - box.y) + b.height), group
                )
            )
            owners[mid] = (group, box)

    def arm(p, turns, mid, reach=1):
        name = allocate(f"arm-{len(channels) + 1}")
        group, box = owners[mid]
        prototype = eq.inserter if reach == 1 else "long-handed-inserter"
        placements.append(
            Placement(name, Pose.tile(p[0] - box.x, p[1] - box.y, turns), group, prototype)
        )
        channels.append(
            Channel(name, name, "inserter", eq.arm_rate if reach == 1 else eq.long_rate)
        )
        return name

    for e in inner:
        if e.id not in sk.direct:
            continue
        sites = sk.direct[e.id]
        for p, turns in sites:
            routes.append(
                Route(e.id, Fraction(e.per_minute, len(sites)), (arm(p, turns, e.source),))
            )

    hands = {}

    def contact(tap):
        if tap.arm not in hands:
            facing = tap.face if tap.side == "in" else (tap.face + 2) % 4
            hands[tap.arm] = arm(tap.arm, facing, tap.owner, tap.reach)
        return hands[tap.arm]

    seams.realize(plan.links, eq, allocate, local, contact, placements, channels, routes)
    for i, (path, taps, turns) in enumerate(plan.lines, 1):
        belt_ids = []
        for j, p in enumerate(path):
            bid = allocate(f"belt-{i}-{j}")
            belt_ids.append(bid)
            role = plan.tunnels.get(p)
            placements.append(
                Placement(
                    bid,
                    Pose.tile(*local(p), turns=turns),
                    prototype=eq.underground if role else eq.belt,
                    underground=role,
                )
            )
        assigned = {t: plan.assignments[t] for t in taps}
        paths = {}
        for lane in sorted(set(assigned.values())):
            paths[lane] = []
            for bid in belt_ids:
                channel = allocate(f"{bid}-{lane}")
                paths[lane].append(channel)
                channels.append(Channel(channel, bid, lane, eq.lane_rate))
        groups_by_stream = terminal_streams(taps, assigned)
        for (side, material, _), group in groups_by_stream.items():
            entry = side == "in"
            suffix = ("-" + assigned[group[0]]) if len(groups_by_stream) > 1 else ""
            name = allocate(f"{side}-{i}{suffix}")
            rate = sum(t.rate for t in group)
            tile = local(path[0 if entry else -1])
            direction = turns
            if entry:
                x, y = tile
                behind = step(tile, (turns + 2) % 4)
                if 0 <= behind[0] < plan.area.width and 0 <= behind[1] < plan.area.height:
                    direction = (
                        1 if x == 0 else 3 if x == plan.area.width - 1 else 2 if y == 0 else 0
                    )
            terminal = Target(
                name,
                material.kind,
                material.name,
                rate,
                tile,
                material.quality,
                assigned[group[0]] if suffix else None,
            )
            if entry:
                supplies.append(terminal)
                draws.append(Draw(name, rate))
            else:
                targets.append(terminal)
            links = {}
            for tap in group:
                if tap.owner not in links:
                    port = amounts[tap.owner, side, material]
                    edge = allocate(f"access-{len(transfers) + 1}")
                    links[tap.owner] = edge
                    a, b = (name, tap.owner) if entry else (tap.owner, name)
                    transfers.append(Transfer(edge, a, b, material, port.rate))
                lane = assigned[tap]
                j = path.index(tap.belt)
                hand = contact(tap)
                hops = (*paths[lane][: j + 1], hand) if entry else (hand, *paths[lane][j:])
                routes.append(Route(links[tap.owner], tap.rate, hops))
            ports.append(
                {
                    "id": name,
                    "side": side,
                    "tile": list(tile),
                    "direction": direction,
                    "lane": terminal.lane,
                    "belt_direction": turns,
                    "material": material.name,
                    "quality": material.quality,
                    "per_minute": str(rate),
                    "bindings": [
                        {
                            "machine": mid,
                            "local": links[mid],
                            "original": list(amounts[mid, side, material].transfers),
                        }
                        for mid in sorted(links)
                    ],
                }
            )
    pole_ids = []
    for i, p in enumerate(plan.poles):
        name = allocate(f"pole-{i + 1}")
        pole_ids.append(name)
        placements.append(Placement(name, Pose.tile(*local(p)), prototype=eq.pole))
    wires = tuple(Wire(pole_ids[a], pole_ids[b]) for a, b in plan.wires)
    problem = Problem(
        parent.problem.surface,
        plan.area.width,
        plan.area.height,
        (),
        (),
        tuple(targets),
        tuple(supplies),
        parent.problem.quality_cap,
    )
    design = Design.start(problem, network.tech, parent.seed)
    info = PassInfo(algorithm, "1")
    for stage in (
        Production(processes, imports=tuple(draws)),
        Implementation(machines, tuple(transfers)),
        Layout(tuple(placements), tuple(groups)),
        Routing(tuple(channels), tuple(routes), wires),
    ):
        design = design.with_stage(stage, info)
    design.validate(network.tech)
    return design, ports
