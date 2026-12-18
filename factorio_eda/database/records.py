"""Immutable pass inputs. IDs survive remapping and regrouping, never array indices."""

from dataclasses import dataclass
from fractions import Fraction
from typing import Literal

from ..technology.quality import QualityModules


@dataclass(frozen=True, slots=True)
class Material:
    name: str
    kind: Literal["item", "fluid"] = "item"
    quality: str = "normal"
    temperature: Fraction | None = None


@dataclass(frozen=True, slots=True)
class Process:
    id: str
    recipe: str
    cycles_per_minute: Fraction
    # Built-in productivity required from the selected machine, before modules.
    productivity: Fraction = Fraction(0)
    quality: str = "normal"
    modules: QualityModules | None = None


@dataclass(frozen=True, slots=True)
class Mining:
    id: str
    patch: str
    cycles_per_minute: Fraction
    modules: QualityModules | None = None


@dataclass(frozen=True, slots=True)
class Draw:
    port: str
    per_minute: Fraction


@dataclass(frozen=True, slots=True)
class Production:
    processes: tuple[Process, ...] = ()
    mining: tuple[Mining, ...] = ()
    imports: tuple[Draw, ...] = ()


@dataclass(frozen=True, slots=True)
class Machine:
    id: str
    operation: str
    prototype: str
    cycles_per_minute: Fraction
    quality: str = "normal"


@dataclass(frozen=True, slots=True)
class Transfer:
    id: str
    source: str
    destination: str
    material: Material
    per_minute: Fraction


@dataclass(frozen=True, slots=True)
class Implementation:
    machines: tuple[Machine, ...]
    transfers: tuple[Transfer, ...]


@dataclass(frozen=True, slots=True)
class Pose:
    """Entity center or group origin in half tiles, rotated clockwise in quarter turns."""

    x2: int
    y2: int
    turns: int = 0

    @classmethod
    def tile(cls, x: int, y: int, turns: int = 0) -> "Pose":
        return cls(2 * x + 1, 2 * y + 1, turns)

    def compose(self, local: "Pose") -> "Pose":
        x, y = local.x2, local.y2
        for _ in range(self.turns):
            x, y = -y, x
        return Pose(self.x2 + x, self.y2 + y, (self.turns + local.turns) % 4)


@dataclass(frozen=True, slots=True)
class Group:
    id: str
    pose: Pose
    parent: str | None = None


@dataclass(frozen=True, slots=True)
class Placement:
    """A mapped machine reuses its machine ID. Infrastructure declares a prototype."""

    id: str
    pose: Pose
    parent: str | None = None
    prototype: str | None = None
    underground: Literal["input", "output"] | None = None


@dataclass(frozen=True, slots=True)
class Layout:
    placements: tuple[Placement, ...]
    groups: tuple[Group, ...] = ()


@dataclass(frozen=True, slots=True)
class Channel:
    """A capacity reservation resource shared by routes, e.g. one belt lane."""

    id: str
    entity: str
    kind: Literal["left", "right", "inserter", "pipe"]
    capacity_per_minute: Fraction


@dataclass(frozen=True, slots=True)
class Route:
    transfer: str
    per_minute: Fraction
    channels: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Wire:
    a: str
    b: str


@dataclass(frozen=True, slots=True)
class Routing:
    channels: tuple[Channel, ...]
    paths: tuple[Route, ...]
    wires: tuple[Wire, ...] = ()
