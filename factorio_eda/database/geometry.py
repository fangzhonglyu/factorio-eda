"""Hierarchy and occupancy derived from a layout. Tile bounds are half-open."""

from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from math import ceil, floor

from ..problem import Problem, Rect
from ..technology.library import CRAFTING, Record, Technology, matches
from .checks import DesignError, index
from .records import Implementation, Layout, Pose, Production


def point(pose: Pose, offset) -> tuple[Fraction, Fraction]:
    """Rotate a prototype offset at its original precision, then translate in tiles."""
    x, y = (Fraction(str(v)) for v in offset)
    for _ in range(pose.turns):
        x, y = -y, x
    return (Fraction(pose.x2, 2) + x, Fraction(pose.y2, 2) + y)


def footprint(name: str, proto: Record, pose: Pose) -> Rect:
    # An explicit tile count takes precedence over the prototype collision span.
    if "collision_box" not in proto and not ("tile_width" in proto and "tile_height" in proto):
        raise DesignError("layout", name, "no static footprint in technology")
    low, high = proto.get("collision_box", ((0, 0), (0, 0)))
    width = proto.get("tile_width", ceil(high[0] - low[0]))
    height = proto.get("tile_height", ceil(high[1] - low[1]))
    if pose.turns % 2:
        width, height = height, width
    if min(width, height) <= 0 or (pose.x2 - width) % 2 or (pose.y2 - height) % 2:
        raise DesignError("layout", name, f"center is off grid for {width}×{height} footprint")
    return Rect((pose.x2 - width) // 2, (pose.y2 - height) // 2, width, height)


def bounds(rectangles) -> Rect:
    boxes = list(rectangles)
    x = min(r.x for r in boxes)
    y = min(r.y for r in boxes)
    return Rect(x, y, max(r.x + r.width for r in boxes) - x, max(r.y + r.height for r in boxes) - y)


@dataclass(frozen=True, slots=True)
class FluidPort:
    box: str
    role: str
    position: tuple[Fraction, Fraction]
    turns: int


def fluid_ports(proto: Record, pose: Pose) -> tuple[FluidPort, ...]:
    """World-space pipe connection anchors. Direction-specific positions are already rotated."""
    boxes = [(f"fluid_boxes[{i}]", box) for i, box in enumerate(proto.get("fluid_boxes", []))]
    boxes.extend((k, v) for k, v in proto.items() if k.endswith("fluid_box"))
    ports = []
    for key, box in boxes:
        for connection in box.get("pipe_connections", []):
            direction = connection["direction"]
            if direction % 4:
                raise ValueError(f"non-cardinal fluid connection in {key}")
            if "positions" in connection:
                position = point(Pose(pose.x2, pose.y2), connection["positions"][pose.turns])
            else:
                position = point(pose, connection["position"])
            role = box.get("production_type", connection.get("flow_direction", "input-output"))
            ports.append(FluidPort(key, role, position, (direction // 4 + pose.turns) % 4))
    return tuple(ports)


class SpatialIndex:
    """A derived view. Changes to the database create a new snapshot, never patch this one."""

    def __init__(
        self,
        tech: Technology,
        problem: Problem,
        production: Production,
        implementation: Implementation,
        layout: Layout,
    ):
        required = {m.id: m for m in implementation.machines}
        targets = {t.id for t in (*problem.targets, *problem.supplies)}
        self.placements = index("layout", layout.placements, targets)
        missing = required.keys() - self.placements.keys()
        if missing:
            raise DesignError("layout", min(missing), "missing machine placement")
        self.groups = index("layout", layout.groups, targets | self.placements.keys())
        self.world: dict[str, Pose] = {}
        self.prototypes: dict[str, str] = {}
        self.boxes: dict[str, Rect] = {}
        self.occupancy: dict[tuple[int, int], str] = {}
        self.members: dict[str, set[str]] = defaultdict(set)
        for row in (*layout.groups, *layout.placements):
            if row.parent is not None and row.parent not in self.groups:
                raise DesignError("layout", row.id, f"unknown parent {row.parent}")
            if not 0 <= row.pose.turns < 4:
                raise DesignError("layout", row.id, "turns must be 0, 1, 2 or 3")
        for group in self.groups:
            self._resolve_group(group)

        patches = {p.id: p for p in problem.patches}
        extraction = {row.id: patches[row.patch] for row in production.mining}
        surface = tech.surfaces[problem.surface]["properties"]
        for name, row in self.placements.items():
            assigned = required.get(name)
            if assigned is not None:
                if row.prototype is not None:
                    raise DesignError("layout", name, "machine prototype must come from mapping")
                prototype = assigned.prototype
            else:
                prototype = row.prototype
                if prototype not in tech.entities:
                    raise DesignError("layout", name, f"unknown infrastructure {prototype}")
                if tech.entities[prototype]["type"] in CRAFTING | {"mining-drill"}:
                    raise DesignError("layout", name, "unmapped production machine")
            proto = tech.entities[prototype]
            if not matches(proto.get("surface_conditions", []), surface):
                raise DesignError("layout", name, f"{prototype} unavailable on {problem.surface}")
            if (proto["type"] == "underground-belt") != (row.underground is not None):
                raise DesignError(
                    "layout", name, "underground endpoint role conflicts with prototype"
                )
            parent = row.parent
            pose = row.pose if parent is None else self.world[parent].compose(row.pose)
            while parent is not None:
                self.members[parent].add(name)
                parent = self.groups[parent].parent
            box = footprint(name, proto, pose)
            if (
                box.x < 0
                or box.y < 0
                or box.x + box.width > problem.width
                or box.y + box.height > problem.height
            ):
                raise DesignError("layout", name, "footprint outside map")
            if any(box.overlaps(b) for b in problem.blocked):
                raise DesignError("layout", name, "footprint intersects a keepout")
            if assigned and assigned.operation in extraction:
                patch = extraction[assigned.operation]
                radius = Fraction(str(proto["resource_searching_radius"]))
                # Tile centers, not tile corners, must be within the search square.
                x0 = ceil((pose.x2 - 1) / 2 - radius)
                y0 = ceil((pose.y2 - 1) / 2 - radius)
                x1 = floor((pose.x2 - 1) / 2 + radius)
                y1 = floor((pose.y2 - 1) / 2 + radius)
                search = Rect(x0, y0, x1 - x0 + 1, y1 - y0 + 1)
                if not search.overlaps(patch.area):
                    raise DesignError("layout", name, f"cannot reach patch {patch.id}")
                for other in problem.patches:
                    if other.resource != patch.resource and search.overlaps(other.area):
                        if other.resource in tech.resources and prototype in tech.drills_for(
                            other.resource
                        ):
                            raise DesignError(
                                "layout", name, f"mixed mining area includes {other.id}"
                            )
            for x in range(box.x, box.x + box.width):
                for y in range(box.y, box.y + box.height):
                    previous = self.occupancy.setdefault((x, y), name)
                    if previous != name:
                        raise DesignError("layout", name, f"collides with {previous} at {(x, y)}")
            self.world[name] = pose
            self.prototypes[name] = prototype
            self.boxes[name] = box
        for name in self.groups:
            if not self.members[name]:
                raise DesignError("layout", name, "empty group")

    def _resolve_group(self, name: str):
        # Iterative so a cyclic checkpoint cannot overflow the call stack.
        chain = {}
        while name is not None and name not in self.world:
            if name in chain:
                raise DesignError("layout", name, "cyclic hierarchy")
            chain[name] = self.groups[name]
            name = self.groups[name].parent
        pose = self.world.get(name, Pose(0, 0))
        for row in reversed(chain.values()):
            pose = self.world[row.id] = pose.compose(row.pose)

    def bounds(self, group: str | None = None) -> Rect:
        if group is None:
            return bounds(self.boxes.values())
        if group not in self.groups:
            raise KeyError(group)
        return bounds(self.boxes[k] for k in self.members[group])
