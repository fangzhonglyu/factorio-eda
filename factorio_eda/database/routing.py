"""Connectivity and shared-resource invariants for routed snapshots.

This checks reservations and geometric continuity. Simulation, dynamic belt
behavior, power supply and full transport design rules are separate obligations.
"""

from collections import Counter
from fractions import Fraction
from itertools import pairwise
from math import floor

from ..problem import Problem
from ..technology.library import Technology
from .checks import DesignError, index, require_rate
from .geometry import SpatialIndex, fluid_ports, point
from .records import Implementation, Routing

DIRECTIONS = ((0, -1), (1, 0), (0, 1), (-1, 0))
BELTS = {"transport-belt", "underground-belt"}
CONVEYORS = BELTS | {"splitter"}


def _tile(position):
    return tuple(map(floor, position))


def _check_wires(routing, space, prototypes):
    connections = set()
    for wire in routing.wires:
        pair = frozenset((wire.a, wire.b))
        if len(pair) != 2 or pair in connections:
            raise DesignError("routing", wire.a, f"invalid or duplicate wire to {wire.b}")
        connections.add(pair)
        if any(prototypes.get(k, {}).get("type") != "electric-pole" for k in pair):
            raise DesignError("routing", wire.a, f"wire to {wire.b} needs two poles")
        a, b = space.world[wire.a], space.world[wire.b]
        reach = min(prototypes[k]["maximum_wire_distance"] for k in pair)
        if (a.x2 - b.x2) ** 2 + (a.y2 - b.y2) ** 2 > (2 * reach) ** 2:
            raise DesignError("routing", wire.a, f"wire to {wire.b} exceeds reach")


def _check_items(edge, path, space, prototypes, terminals):
    def reaches(owner, offset, neighbor):
        tile = _tile(point(space.world[owner], prototypes[owner][offset]))
        if neighbor in terminals:
            recipient = space.occupancy.get(tile)
            return tile == terminals[neighbor] and prototypes.get(recipient, {}).get("type") in {
                "container",
                "logistic-container",
            }
        return space.occupancy.get(tile) == neighbor

    def fail(owner, reason):
        raise DesignError("routing", edge.id, f"{owner} {reason}")

    nodes = [edge.source, *(hop.entity for hop in path), edge.destination]
    if edge.source in terminals:
        if not path or prototypes[path[0].entity]["type"] != "transport-belt":
            fail(edge.source, "external supply requires a surface input belt")
        if space.occupancy.get(terminals[edge.source]) != path[0].entity:
            fail(edge.source, "input belt misses supply tile")
    elif "vector_to_place_result" in prototypes[edge.source]:
        if (path and path[0].kind == "inserter") or not reaches(
            edge.source, "vector_to_place_result", nodes[1]
        ):
            fail(edge.source, "output misses its recipient")
    elif not path or path[0].kind != "inserter":
        fail(edge.source, "requires an output inserter")
    for i, hop in enumerate(path, start=1):
        prev, name, nxt = nodes[i - 1 : i + 2]
        pose = space.world[name]
        role = space.placements[name].underground
        if hop.kind == "inserter":
            if not reaches(name, "pickup_position", prev) or not reaches(
                name, "insert_position", nxt
            ):
                fail(name, "pickup or drop misses its endpoint")
            if any(prototypes.get(k, {}).get("type") == "inserter" for k in (prev, nxt)):
                fail(name, "cannot hand off to another inserter")
            continue
        if prototypes[name]["type"] == "splitter":
            # A splitter preserves the relative lane even when an item
            # changes belts. Check the outgoing half of the two-tile footprint.
            if any(prototypes.get(k, {}).get("type") not in BELTS for k in (prev, nxt)):
                fail(name, "splitter needs adjacent belts")
            dx, dy = DIRECTIONS[pose.turns]
            x, y = space.world[nxt].x2 // 2, space.world[nxt].y2 // 2
            if (
                space.occupancy.get((x - dx, y - dy)) != name
                or space.placements[nxt].underground == "output"
                or (space.world[nxt].turns - pose.turns) % 4 == 2
                or path[i].kind != hop.kind
            ):
                fail(name, "incorrect splitter exit or lane")
            continue
        if role == "output" and space.placements[prev].underground != "input":
            fail(name, "missing underground input")
        if role == "input":
            dx, dy = DIRECTIONS[pose.turns]
            for distance in range(1, prototypes[name]["max_distance"] + 1):
                tile = (pose.x2 // 2 + dx * distance, pose.y2 // 2 + dy * distance)
                other = space.occupancy.get(tile)
                if (
                    space.prototypes.get(other) == space.prototypes[name]
                    and space.world[other].turns % 2 == pose.turns % 2
                ):
                    break
            else:
                fail(name, "has no underground partner in reach")
            if space.world[other].turns != pose.turns:
                fail(name, "has no underground partner before an opposing mouth")
            if (
                other != nxt
                or space.placements[other].underground != "output"
                or path[i].kind != hop.kind
            ):
                fail(name, "incorrect underground partner or lane")
        elif nxt in terminals:
            if (pose.x2 // 2, pose.y2 // 2) != terminals[nxt]:
                fail(name, f"does not reach terminal {nxt}")
        elif prototypes[nxt]["type"] == "splitter":
            dx, dy = DIRECTIONS[pose.turns]
            if (
                space.world[nxt].turns != pose.turns
                or path[i].kind != hop.kind
                or space.occupancy.get((pose.x2 // 2 + dx, pose.y2 // 2 + dy)) != nxt
            ):
                fail(name, "incorrect splitter entry or lane")
        elif prototypes[nxt]["type"] in BELTS:
            if space.placements[nxt].underground == "output":
                fail(name, "feeds an underground exit")
            dx, dy = DIRECTIONS[pose.turns]
            neighbor = space.world[nxt]
            if (neighbor.x2, neighbor.y2) != (pose.x2 + 2 * dx, pose.y2 + 2 * dy):
                fail(name, "belt does not point at the next segment")
            if (pose.turns - neighbor.turns) % 4 == 2:
                fail(name, "opposing belts")
            if path[i].kind != hop.kind:
                fail(name, "lane changes on a straight belt or isolated turn")
        elif prototypes[nxt]["type"] != "inserter":
            fail(name, "requires a receiving inserter")

        if prototypes.get(prev, {}).get("type") == "inserter":
            # A perpendicular drop onto a straight belt lands on the far lane.
            angle = (pose.turns - space.world[prev].turns) % 4
            if angle in (1, 3) and hop.kind != ("left" if angle == 3 else "right"):
                fail(prev, "drop misses the reserved belt lane")


def _check_fluid(edge, path, space, prototypes, terminals):
    pipes = [(space.world[c.entity].x2 // 2, space.world[c.entity].y2 // 2) for c in path]
    if not pipes or any(abs(x - u) + abs(y - v) != 1 for (x, y), (u, v) in pairwise(pipes)):
        raise DesignError("routing", edge.id, "disconnected pipe run")
    for owner, side, end in (
        (edge.source, "output", pipes[0]),
        (edge.destination, "input", pipes[-1]),
    ):
        if owner in terminals:
            if terminals[owner] != end:
                raise DesignError("routing", edge.id, f"pipe misses terminal {owner}")
            continue
        for port in fluid_ports(prototypes[owner], space.world[owner]):
            dx, dy = DIRECTIONS[port.turns]
            x, y = _tile(port.position)
            if port.role in {side, "input-output"} and (x + dx, y + dy) == end:
                break
        else:
            raise DesignError("routing", edge.id, f"pipe misses {side} on {owner}")


def check_routing(
    tech: Technology, problem: Problem, graph: Implementation, space: SpatialIndex, routing: Routing
) -> Counter:
    prototypes = {k: tech.entities[p] for k, p in space.prototypes.items()}
    terminals = {t.id: t.tile for t in (*problem.targets, *problem.supplies)}
    assigned = {t.id: t.lane for t in (*problem.targets, *problem.supplies) if t.lane}
    _check_wires(routing, space, prototypes)
    channels = index("routing", routing.channels)
    physical = set()
    for name, channel in channels.items():
        require_rate("routing", name, channel.capacity_per_minute)
        key = channel.entity, channel.kind
        if key in physical:
            raise DesignError("routing", name, "duplicate physical channel")
        physical.add(key)
        proto = prototypes.get(channel.entity)
        if proto is None:
            raise DesignError("routing", name, f"unknown channel entity {channel.entity}")
        if proto["type"] in CONVEYORS:
            if channel.kind not in {"left", "right"}:
                raise DesignError("routing", name, "belt needs a lane")
            # Four items per tile per lane, 60 ticks/s, 60 s/min, no stacking.
            if channel.capacity_per_minute > Fraction(str(proto["speed"])) * 4 * 60 * 60:
                raise DesignError("routing", name, "capacity exceeds lane speed")
        elif channel.kind != proto["type"] or channel.kind not in {"inserter", "pipe"}:
            raise DesignError("routing", name, f"invalid channel for {channel.entity}")

    transfers = {t.id: t for t in graph.transfers}
    routed, used = Counter(), Counter()
    fluids, lane_materials = {}, {}
    for route in routing.paths:
        edge = transfers.get(route.transfer)
        if edge is None:
            raise DesignError("routing", route.transfer, "unknown transfer")
        require_rate("routing", edge.id, route.per_minute)
        routed[edge.id] += route.per_minute
        path = []
        for name in route.channels:
            c = channels.get(name)
            if c is None:
                raise DesignError("routing", edge.id, f"unknown channel {name}")
            if (c.kind == "pipe") != (edge.material.kind == "fluid"):
                raise DesignError("routing", edge.id, f"incompatible channel {name}")
            used[name] += route.per_minute
            if used[name] > c.capacity_per_minute:
                raise DesignError("routing", name, f"over capacity at {used[name]}/min")
            if (
                c.kind in ("left", "right")
                and lane_materials.setdefault(name, edge.material) != edge.material
            ):
                raise DesignError("routing", name, "two materials reserved on one lane")
            if c.kind == "pipe":
                pose = space.world[c.entity]
                x, y = pose.x2 // 2, pose.y2 // 2
                for dx, dy in (*DIRECTIONS, (0, 0)):
                    if fluids.get((x + dx, y + dy), edge.material) != edge.material:
                        raise DesignError(
                            "routing", edge.id, "incompatible fluids in adjacent pipes"
                        )
                fluids[x, y] = edge.material
            path.append(c)
        for terminal, hop in ((edge.source, 0), (edge.destination, -1)):
            if terminal in assigned and (not path or path[hop].kind != assigned[terminal]):
                raise DesignError("routing", edge.id, f"wrong terminal lane at {terminal}")
        if edge.material.kind == "item":
            _check_items(edge, path, space, prototypes, terminals)
        else:
            _check_fluid(edge, path, space, prototypes, terminals)
    for name, edge in transfers.items():
        if routed[name] != edge.per_minute:
            raise DesignError(
                "routing", name, f"routed {routed[name]}/min, expected {edge.per_minute}/min"
            )
    return used
