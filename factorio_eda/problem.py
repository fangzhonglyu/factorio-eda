"""Rectangular maps for design experiments. All coordinates and spans are in tiles."""

import json
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Literal

from .technology.library import Technology, positive
from .technology.quality import tiers


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    width: int
    height: int

    def overlaps(self, other: "Rect") -> bool:
        return (
            self.x < other.x + other.width
            and other.x < self.x + self.width
            and self.y < other.y + other.height
            and other.y < self.y + self.height
        )


@dataclass(frozen=True)
class Patch:
    resource: str
    area: Rect
    max_per_minute: Fraction

    @property
    def id(self) -> str:
        """Map schema 1 has disjoint patches. Their origins survive list reordering."""
        return f"{self.resource}@{self.area.x},{self.area.y}"


@dataclass(frozen=True)
class Target:
    id: str
    kind: str
    name: str
    per_minute: Fraction
    tile: tuple[int, int]
    quality: str = "normal"
    lane: Literal["left", "right"] | None = None


def coordinates(values: object, size: int) -> list[int]:
    if (
        not isinstance(values, list)
        or len(values) != size
        or any(type(v) is not int for v in values)
    ):
        raise ValueError(f"Expected {size} integer coordinates, received {values!r}.")
    return values


def rate(value: object) -> Fraction:
    if isinstance(value, Fraction) and value > 0:
        return value
    if not positive(value):
        raise ValueError(f"Expected a positive finite rate, received {value!r}.")
    return Fraction(str(value))


@dataclass(frozen=True)
class Problem:
    surface: str
    width: int
    height: int
    blocked: tuple[Rect, ...]
    patches: tuple[Patch, ...]
    targets: tuple[Target, ...]
    supplies: tuple[Target, ...] = ()
    quality_cap: str | None = None

    def validate(self, tech: Technology) -> None:
        """Shared by the map parser and typed checkpoints."""
        if self.surface not in tech.surfaces:
            raise ValueError(f"Unknown surface {self.surface!r} in {tech.profile}.")
        if self.width <= 0 or self.height <= 0:
            raise ValueError("Map dimensions must be positive.")

        def check_bounds(box: Rect):
            if (
                min(box.x, box.y) < 0
                or min(box.width, box.height) <= 0
                or box.x + box.width > self.width
                or box.y + box.height > self.height
            ):
                raise ValueError(f"Rectangle {box} is empty or outside the map.")

        for box in self.blocked:
            check_bounds(box)
        occupied = list(self.blocked)
        for p in self.patches:
            check_bounds(p.area)
            rate(p.max_per_minute)
            if p.resource not in tech.resources:
                raise ValueError(f"Unknown patch resource {p.resource!r}.")
            if any(p.area.overlaps(b) for b in occupied):
                raise ValueError(f"Patch {p.area} overlaps a keepout or another patch.")
            occupied.append(p.area)

        if not self.targets:
            raise ValueError("At least one target is required.")
        ids, tiles = set(), set()
        chain = tiers(tech, self.quality_cap)
        for t in (*self.targets, *self.supplies):
            if not isinstance(t.id, str) or not t.id.strip() or t.id in ids:
                raise ValueError("Target IDs must be unique nonempty strings.")
            materials = {"item": tech.items, "fluid": tech.fluids}.get(t.kind, {})
            if t.name not in materials:
                raise ValueError(f"Unknown {t.kind} target {t.name!r}.")
            if t.quality not in chain:
                raise ValueError(
                    f"Unavailable quality {t.quality!r} at {t.id}. Available tiers: {chain}."
                )
            if t.kind == "fluid" and t.quality != "normal":
                raise ValueError(f"Fluids cannot have quality at {t.id}.")
            rate(t.per_minute)
            tile = Rect(*t.tile, 1, 1)
            check_bounds(tile)
            if t.lane not in (None, "left", "right") or (t.lane and t.kind != "item"):
                raise ValueError(f"Invalid belt lane at {t.id}.")
            claimed = {(t.tile, side) for side in ("left", "right") if not t.lane or side == t.lane}
            if any(tile.overlaps(b) for b in self.blocked) or tiles.intersection(claimed):
                raise ValueError(f"Target tile {t.tile} is blocked or already assigned.")
            ids.add(t.id)
            tiles.update(claimed)

    @classmethod
    def load(cls, path: Path, tech: Technology) -> "Problem":
        try:
            return cls.parse(json.loads(path.read_text()), tech)
        except (ValueError, KeyError, TypeError) as exc:
            raise ValueError(f"Invalid problem {path} ({exc})") from exc

    @classmethod
    def parse(cls, data: dict, tech: Technology) -> "Problem":
        if not isinstance(data, dict) or data.get("schema") != 1:
            raise ValueError("Expected problem schema 1.")
        if set(data) - {"supplies", "quality_cap"} != {
            "schema",
            "surface",
            "size",
            "blocked",
            "patches",
            "targets",
        }:
            raise ValueError("Expected schema, surface, size, blocked, patches and targets.")
        width, height = coordinates(data["size"], 2)
        if not all(isinstance(data[k], list) for k in ("blocked", "patches", "targets")):
            raise ValueError("Expected lists for blocked, patches and targets.")
        blocked = tuple(Rect(*coordinates(box, 4)) for box in data["blocked"])
        patches = []
        for p in data["patches"]:
            if not isinstance(p, dict) or set(p) != {"resource", "area", "max_per_minute"}:
                raise ValueError("Each patch needs resource, area and max_per_minute.")
            patches.append(
                Patch(p["resource"], Rect(*coordinates(p["area"], 4)), rate(p["max_per_minute"]))
            )

        def terminals(rows):
            if not isinstance(rows, list):
                raise ValueError("Expected a list of terminals.")
            for t in rows:
                fields = {"id", "type", "name", "per_minute", "tile"}
                if not isinstance(t, dict) or set(t) - {"quality", "lane"} != fields:
                    raise ValueError("Each terminal needs id, type, name, per_minute and tile.")
                x, y = coordinates(t["tile"], 2)
                yield Target(
                    t["id"],
                    t["type"],
                    t["name"],
                    rate(t["per_minute"]),
                    (x, y),
                    t.get("quality", "normal"),
                    t.get("lane"),
                )

        result = cls(
            data["surface"],
            width,
            height,
            blocked,
            tuple(patches),
            tuple(terminals(data["targets"])),
            tuple(terminals(data.get("supplies", []))),
            data.get("quality_cap"),
        )
        result.validate(tech)
        return result
