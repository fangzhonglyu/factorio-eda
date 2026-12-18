"""Join Vulcanus machines to shared fluid lines and west-facing public pipes."""

from collections import defaultdict
from itertools import pairwise
from math import floor

from ..database import Pose, fluid_ports

ROW_PITCH = 32
MAX_LANES = 5


def _contacts(tech, machine):
    """Resolve 1-based fluidbox indices before rotating the machine."""
    recipe = tech.recipes[machine["recipe"]]
    proto = tech.entities[machine["name"]]
    pose = Pose(int(machine["x"] * 2), int(machine["y"] * 2), machine.get("direction", 0) // 4)
    ports = fluid_ports(proto, pose)
    for role, field, sign in (("input", "ingredients", 1), ("output", "results", -1)):
        available = [port for port in ports if port.role == role]
        fluids = [p for p in recipe[field] if p["type"] == "fluid"]
        for i, fluid in enumerate(fluids, 1):
            index = fluid.get("fluidbox_index", i) - 1
            if not 0 <= index < len(available):
                raise ValueError(f"Missing {role} connection for {fluid['name']}")
            port = available[index]
            if port.turns != (2 if sign == 1 else 0):
                raise ValueError(f"Rotate {machine['name']} to put fluid inputs on the south side")
            x, y = map(floor, port.position)
            yield sign, fluid["name"], x, y + sign


def route(tech, machines, inputs, outputs, *, levels=None):
    """Route one connected pipeline per fluid and expose any net import or export.

    Machine and entity coordinates are centers. Internally use integer tile
    indices. Each row has a north bank of output pipes and a south input bank.
    The west margin carries one vertical line per fluid, three tiles apart so
    two consecutive underground crossings can connect back to back.
    """
    rows = defaultdict(lambda: defaultdict(list))
    for machine in machines:
        if machine.get("recipe"):
            for sign, fluid, x, y in _contacts(tech, machine):
                rows[floor(machine["y"]), sign][fluid].append((x, y))
    lanes = defaultdict(dict)
    for (center, sign), groups in sorted(rows.items()):
        if len(groups) > MAX_LANES:
            raise ValueError(f"Row {center} needs more than {MAX_LANES} fluid lanes on one side")
        for index, (fluid, taps) in enumerate(groups.items()):
            y = (
                levels[center, sign, fluid]
                if levels is not None
                else center + sign * (4 + 2 * index)
            )
            lanes[fluid].setdefault(y, []).extend(taps)

    external = {}
    for kind, rates in (("input", inputs), ("output", outputs)):
        for fluid, rate in rates.items():
            if fluid not in tech.fluids or not rate:
                continue
            if fluid not in lanes:
                raise ValueError(f"No machine connection for {fluid}")
            if fluid in external:
                raise ValueError(f"Choose a single net import or export for {fluid}")
            external[fluid] = kind, rate
    if not lanes:
        return [], []

    # Give the longest horizontal lines the closest vertical connections.
    fluids = sorted(
        lanes, key=lambda k: max(x for taps in lanes[k].values() for x, _ in taps), reverse=True
    )
    if levels is None:
        columns = {fluid: -7 - 3 * i for i, fluid in enumerate(fluids)}
    else:
        # Adjacent rows can share one header between a producer and its
        # consumers. Fluids confined to that level need no vertical trunk.
        trunks = [k for k in fluids if len(lanes[k]) > 1]
        columns = {fluid: -2 - 3 * i for i, fluid in enumerate(trunks)}
    edge = min(columns.values(), default=1) - 2
    connections = tech.entities["pipe-to-ground"]["fluid_box"]["pipe_connections"]
    reach = next(
        p["max_underground_distance"]
        for p in connections
        if p.get("connection_type") == "underground"
    )
    grid = {}
    ports = []

    def pipe(x, y, fluid, direction=None):
        if (x, y) in grid:
            raise ValueError(f"Fluid lines overlap at {(x, y)}")
        grid[x, y] = dict(
            name="pipe" if direction is None else "pipe-to-ground",
            x=x + 0.5,
            y=y + 0.5,
            direction=direction or 0,
            fluid=fluid,
        )

    def straight(x, y, size, fluid, vertical=False):
        """Fill untapped tiles between two junctions, burying long stretches."""
        dx, dy = (0, 1) if vertical else (1, 0)
        while size > 0:
            length = min(reach, size - 1) if size > 2 else 0
            if length:
                pipe(x, y, fluid, 0 if vertical else 12)
                pipe(x + dx * length, y + dy * length, fluid, 8 if vertical else 4)
            else:
                pipe(x, y, fluid)
            x += dx * (length + 1)
            y += dy * (length + 1)
            size -= length + 1

    def header(left, right, y, fluid):
        # Pass beneath as many foreign columns as the prototype permits.
        crossings = sorted(x for x in columns.values() if left < x < right)
        cursor = left + 1
        while crossings:
            start = crossings[0] - 1
            straight(cursor, y, start - cursor, fluid)
            while crossings and crossings[0] + 1 - start <= reach:
                end = crossings.pop(0) + 1
            pipe(start, y, fluid, 12)
            pipe(end, y, fluid, 4)
            cursor = end + 1
        straight(cursor, y, right - cursor, fluid)

    for fluid in fluids:
        column = columns.get(fluid, edge)
        levels = sorted(lanes[fluid])
        west = edge if fluid in external else column
        east = max(x for taps in lanes[fluid].values() for x, _ in taps)
        if max(east - west, levels[-1] - levels[0]) >= 320:
            raise ValueError(f"The {fluid} pipeline exceeds 320 tiles. Use fewer rows or columns.")
        for a, b in pairwise(levels):
            straight(column, a + 1, b - a - 1, fluid, vertical=True)
        for y in levels:
            junctions = [column] if fluid in columns else []
            if y == levels[0] and fluid in external:
                kind, rate = external[fluid]
                ports.append(dict(name=fluid, x=edge + 0.5, y=y + 0.5, kind=kind, rate=rate))
                junctions.append(edge)
            for x, start in lanes[fluid][y]:
                junctions.append(x)
                # Cross the intervening horizontal lanes underground. The
                # end facing the machine sits directly on its pipe socket.
                length = abs(start - y)
                if length > reach + 1:
                    raise ValueError(f"The {fluid} tap is out of underground pipe range")
                if length > 2:
                    sign = 1 if y > start else -1
                    pipe(x, start, fluid, 0 if sign == 1 else 8)
                    pipe(x, y - sign, fluid, 8 if sign == 1 else 0)
                else:
                    straight(x, min(start, y) + int(start > y), length, fluid, vertical=True)
            junctions = set(junctions)
            for x in junctions:
                pipe(x, y, fluid)
            for left, right in pairwise(sorted(junctions)):
                header(left, right, y, fluid)
    return list(grid.values()), ports
