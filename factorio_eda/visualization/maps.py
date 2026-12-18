"""Local Factorio save storage and incremental world coverage for Studio."""

import re
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory

# Never serve player archives from the public build directory.
WORLDS = Path(".factorio-eda/worlds")
CHUNK = 32
MAX_RADIUS = 1024
MAX_CHUNKS = 256
MAX_UPLOAD = 512 * 1024 * 1024
GROUND = "ground-chunks.json.gz"


def receive(stream, length):
    """Stream an upload to private storage and publish only validated game state."""
    from .world import prepare_world

    if not 0 < length <= MAX_UPLOAD:
        raise ValueError("Choose a Factorio save ZIP up to 512 MiB")
    WORLDS.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(dir=WORLDS) as tmp:
        archive = Path(tmp) / "incoming.zip"
        with archive.open("wb") as output:
            remaining = length
            while remaining:
                block = stream.read(min(remaining, 1024 * 1024))
                if not block:
                    raise ValueError("The Factorio save upload was interrupted")
                output.write(block)
                remaining -= len(block)
        clean = Path(tmp) / "world.zip"
        prepare_world(archive, clean)
        key = uuid.uuid4().hex
        clean.chmod(0o600)
        clean.rename(WORLDS / (key + ".zip"))
    return key


def archive(key, *, required=True):
    if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{32}", key):
        raise ValueError("Select a Factorio save ZIP")
    path = WORLDS / (key + ".zip")
    if not path.is_file() or path.is_symlink():
        if not required:
            return None
        raise ValueError(
            "The local world copy is missing. Import the original Factorio save again."
        )
    return path


def _pairs(chunks, limit, radius):
    if not isinstance(chunks, list) or len(chunks) > limit:
        raise ValueError(f"Select up to {limit} chunks at a time")
    for pair in chunks:
        if not isinstance(pair, list) or len(pair) != 2 or any(type(x) is not int for x in pair):
            raise ValueError("Use integer X and Y chunk coordinates")
        if not all(-radius <= k * CHUNK and (k + 1) * CHUNK <= radius for k in pair):
            raise ValueError(f"Select chunks within {radius} tiles of the origin")
        yield tuple(pair)


def validate_extent(data):
    r = data["radius"]
    start = data.get("initialRadius", r)
    if type(start) is not int or not 16 <= start <= r:
        raise ValueError("Invalid initial map area")
    if data.get("chunks") or start != r:
        if start % CHUNK or r % CHUNK or data.get("blank"):
            raise ValueError("Invalid map chunk boundaries")
    chunks = data.get("chunks", [])
    seen = set(_pairs(chunks, (MAX_RADIUS * 2 // CHUNK) ** 2, r))
    if len(chunks) != len(seen) or any(inside(start, x, y) for x, y in seen):
        raise ValueError("Repeated map chunk")
    buildings = data.get("buildings", [])
    if not isinstance(buildings, list) or (buildings and data.get("blank")):
        raise ValueError("Invalid buildings on this map")
    for b in buildings:
        if not isinstance(b, list) or len(b) != 5 or any(type(i) is not int for i in b[:4]):
            raise ValueError("Invalid building footprint")
        x, y, w, h, name = b
        if not (
            1 <= w <= 128
            and 1 <= h <= 128
            and x < r
            and y < r
            and x + w > -r
            and y + h > -r
            and isinstance(name, str)
            and 0 < len(name) <= 200
        ):
            raise ValueError("Invalid building footprint")
    if data.get("worldPeaceful") is not None and type(data["worldPeaceful"]) is not bool:
        raise ValueError("Invalid world settings")


def inside(radius, x, y):
    return -radius <= x * CHUNK < radius and -radius <= y * CHUNK < radius


def expansion(data, requested):
    area = data.get("initialRadius", data["radius"])
    if area % CHUNK or data.get("blank"):
        raise ValueError("Generate a map or import a Factorio world before loading chunks")
    loaded = set(map(tuple, data.get("chunks", [])))
    new = set(_pairs(requested, MAX_CHUNKS, MAX_RADIUS)) - loaded
    choices = [[x, y] for x, y in sorted(new) if not inside(area, x, y)]
    if not choices:
        raise ValueError("Choose at least one unexplored chunk")
    return choices


def _extend(rows, more):
    """Entities crossing the edge of a chunk can appear in both reads."""
    seen = {tuple(row) for row in rows}
    for row in more:
        key = tuple(row)
        if key not in seen:
            rows.append(row)
            seen.add(key)


def merge(data, extra, selected):
    """Extend a private map snapshot, retaining original world coordinates."""
    if data["seed"] != extra["seed"] or data.get("surface", "nauvis") != extra["surface"]:
        raise ValueError("The new chunks belong to another world")
    if data.get("surfaceSeed") is not None and data["surfaceSeed"] != extra.get("surfaceSeed"):
        raise ValueError("The new chunks belong to another planet")
    data.setdefault("initialRadius", data["radius"])
    data["chunks"] = sorted(data.get("chunks", []) + selected)
    data["radius"] = max(
        data["radius"], max(max(-v, v + 1) * CHUNK for pair in selected for v in pair)
    )
    for name, rows in extra["resources"].items():
        _extend(data["resources"].setdefault(name, []), rows)
    _extend(data.setdefault("buildings", []), extra.get("buildings", []))
    for name, points in extra.get("occupiedResources", {}).items():
        _extend(data.setdefault("occupiedResources", {}).setdefault(name, []), points)
    if extra["surface"] == "vulcanus":
        for name, rows in extra["obstacles"].items():
            _extend(data["obstacles"][name], rows)
    else:
        for name in ("water", "cliffs", "nests"):
            _extend(data[name], extra[name])
    return data
