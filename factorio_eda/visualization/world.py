"""Read selected regions of a seed or a private, script-free copy of a Factorio save."""

import json
import re
import zlib
from collections import defaultdict
from math import ceil
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from ..nauvis.terrain import SETTINGS
from ..technology.engine import isolated
from .maps import CHUNK, MAX_RADIUS, MAX_UPLOAD

MOD = "factorio-eda-world"
LEVEL = re.compile(r"level[.]dat(?:metadata|0|[1-9][0-9]{0,4})?")
WATER = {
    "water",
    "water-green",
    "deepwater",
    "deepwater-green",
    "water-shallow",
    "water-mud",
    "water-wube",
}


def _level_files(archive):
    """Allow one level payload. No filename from the upload becomes a local path."""
    if len(archive.infolist()) > 16384:
        raise ValueError("Too many files in the Factorio save")
    files = {}
    roots = set()
    size = 0
    for member in archive.infolist():
        path = member.orig_filename
        parts = path.split("/")
        if "\\" in path or "\x00" in path or ".." in parts or not parts[0]:
            raise ValueError("Invalid path in Factorio save")
        name = parts[-1]
        if not LEVEL.fullmatch(name):
            continue
        if len(parts) != 2 or name in files or member.flag_bits & 1:
            raise ValueError("Expected a single unencrypted Factorio save")
        if member.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
            raise ValueError("Unsupported Factorio archive compression")
        roots.add(parts[0])
        files[name] = member
        size += member.file_size
        if size > 2 * MAX_UPLOAD:
            raise ValueError("Factorio save exceeds the expanded archive limit")
    if len(roots) != 1:
        raise ValueError("Select one Factorio save ZIP containing level.dat files")
    if set(files) == {"level.dat"} and files["level.dat"].file_size:
        return files
    metadata = files.get("level.datmetadata")
    if not metadata or metadata.file_size != 8 or "level.dat0" not in files:
        raise ValueError("Missing Factorio level data or metadata")
    if not 0 < int.from_bytes(archive.read(metadata), "little") <= 4 * 1024**3:
        raise ValueError("Invalid or oversized Factorio level")
    for i in range(len(files) - 1):
        part = files.get(f"level.dat{i}")
        if not part or not part.file_size:
            raise ValueError("Missing Factorio level data part")
    return files


def prepare_world(upload: Path, destination: Path):
    """Repack only game data. Omit scenario code, mod state and all auxiliary files."""
    if upload.resolve() == destination.resolve():
        raise ValueError("Use a separate destination for the private world copy")
    if not upload.is_file() or upload.stat().st_size > MAX_UPLOAD:
        raise ValueError(f"Select a Factorio save ZIP up to {MAX_UPLOAD // 1024**2} MiB")
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with TemporaryDirectory(dir=destination.parent) as temp, ZipFile(upload) as archive:
            files = _level_files(archive)
            clean = Path(temp) / "world.zip"
            with ZipFile(clean, "w") as out:
                out.writestr("world/control.lua", "-- Private map copy\n")
                out.writestr("world/info.json", "null\n")
                for name, member in files.items():
                    with archive.open(member) as src, out.open(f"world/{name}", "w") as dst:
                        copyfileobj(src, dst, 1024**2)
            clean.replace(destination)
    except (BadZipFile, EOFError, zlib.error, NotImplementedError) as exc:
        raise ValueError("Invalid or corrupt Factorio save ZIP") from exc
    return destination


def _regions(initial_radius, chunks):
    limit = MAX_RADIUS // CHUNK
    total = (2 * limit) ** 2
    if type(initial_radius) is not int or not 0 <= initial_radius <= MAX_RADIUS:
        raise ValueError(f"Choose a map radius up to {MAX_RADIUS} tiles")
    if not isinstance(chunks, (list, tuple)) or len(chunks) > total:
        raise ValueError(f"Choose up to {total} map chunks")
    count = ceil(initial_radius / CHUNK)
    coords = range(-count, count)
    regions = {(x, y): False for y in coords for x in coords}
    radius = initial_radius
    for pair in chunks:
        if (
            not isinstance(pair, (list, tuple))
            or len(pair) != 2
            or any(type(n) is not int or not -limit <= n < limit for n in pair)
        ):
            raise ValueError(f"Choose integer map chunk coordinates from {-limit} to {limit - 1}")
        x, y = pair
        regions[x, y] = True
        radius = max(radius, CHUNK * max(-x, -y, x + 1, y + 1))
    if not regions:
        raise ValueError("Choose at least one map chunk")
    return radius, [[x, y, explicit] for (x, y), explicit in regions.items()]


def _runs(rectangles):
    """Merge overlapping cliff boxes and adjacent chunks into horizontal spans."""
    lines = defaultdict(list)
    for x, y, right, bottom in rectangles:
        for j in range(y, bottom):
            lines[j].append((x, right))
    rows = []
    for y, spans in sorted(lines.items()):
        for x, right in sorted(spans):
            if rows and rows[-1][1] == y and x <= rows[-1][0] + rows[-1][2]:
                rows[-1][2] = max(rows[-1][2], right - rows[-1][0])
            else:
                rows.append([x, y, right - x])
    return rows


def _normalize(data, initial_radius, regions):
    data["peaceful"] = True  # Layout convention. worldPeaceful records the actual setting.
    data["resources"] = data.get("resources") or {}
    for key in ("cliffs", "nests", "buildings"):
        # A structure can straddle several queried chunks.
        data[key] = [list(row) for row in sorted(set(map(tuple, data[key])))]
    palette = data.pop("palette")
    volcanic = data["surface"] == "vulcanus"
    water = data["water"] = []
    lava = []
    for (cx, cy, rows), (_, _, explicit) in zip(data["groundChunks"], regions, strict=True):
        left = cx * CHUNK if explicit else max(cx * CHUNK, -initial_radius)
        right = (cx + 1) * CHUNK if explicit else min((cx + 1) * CHUNK, initial_radius)
        for j, indices in enumerate(rows):
            line = rows[j] = [palette[n - 1] for n in indices]
            y = cy * CHUNK + j
            if not explicit and not -initial_radius <= y < initial_radius:
                continue
            run = None
            for x in range(left, right):
                tile = line[x - cx * CHUNK]
                if volcanic:
                    if tile in ("lava", "lava-hot", "out-of-map"):
                        if run is None:
                            run = x
                    elif run is not None:
                        lava.append((run, y, x, y + 1))
                        run = None
                elif tile in WATER or tile == "out-of-map":
                    water.append([x, y])
            if run is not None:
                lava.append((run, y, right, y + 1))
    territory = data.pop("territory")
    if volcanic:
        data["obstacles"] = dict(
            lava=_runs(lava), cliffs=_runs(data["cliffs"]), territory=_runs(territory)
        )
    return data


def generate(tech, engine, *, surface, seed, world=None, initial_radius, chunks=()):
    """Query a square around the origin and/or explicit 32-tile chunks in world coordinates."""
    if surface not in ("nauvis", "vulcanus") or surface not in tech.surfaces:
        raise ValueError("Choose a supported planet for the map")
    if world is None and (type(seed) is not int or not 0 <= seed <= 4294967295):
        raise ValueError("Choose a map seed between 0 and 4294967295")
    radius, regions = _regions(initial_radius, chunks)
    case = dict(surface=surface, radius=initial_radius, chunks=regions)
    if world is not None:
        case["reach"] = ceil(
            max(
                (
                    e.get("resource_searching_radius", 0)
                    for e in tech.entities.values()
                    if e.get("type") == "mining-drill"
                ),
                default=0,
            )
        )
    with isolated(engine, tech.profile, extra_mod=MOD) as game:
        if game.version != tech.version:
            raise ValueError(
                f"Engine version {game.version} differs from technology {tech.version}"
            )
        mod = game.path / "mods" / f"{MOD}_0.1.0"
        mod.mkdir()
        (mod / "info.json").write_text(
            json.dumps(
                dict(
                    name=MOD,
                    version="0.1.0",
                    title="World map",
                    author="Factorio EDA",
                    factorio_version=game.version.rsplit(".", 1)[0],
                    dependencies=["base"] + (["space-age"] if tech.profile == "space-age" else []),
                )
            )
        )
        (mod / "control.lua").write_bytes(Path(__file__).with_suffix(".lua").read_bytes())
        (mod / "case.lua").write_text("return " + json.dumps(json.dumps(case)))
        if world is not None:
            prepare_world(world, game.path / "world.zip")
        else:
            args = []
            if surface == "nauvis":
                (game.path / "settings.json").write_text(json.dumps(SETTINGS))
                args = ["--map-gen-settings", "settings.json"]
            game.run("--create", "world.zip", "--map-gen-seed", str(seed), *args)
        game.run("--benchmark", "world.zip", "--benchmark-ticks", "1")
        report = game.path / "script-output/world.json"
        if not report.is_file():
            raise RuntimeError("Factorio did not return map data")
        data = json.loads(report.read_bytes())
    if world is None and data["seed"] != seed:
        raise RuntimeError("Factorio generated a different map seed")
    data["radius"] = radius
    if surface == "nauvis" and world is None:
        data["settings"] = SETTINGS
    data = _normalize(data, initial_radius, regions)
    drills = set(map(tuple, data.pop("drills", ())))
    if world is not None:
        mark_occupied(data, tech, drills)
    return data


def mark_occupied(data, tech, drills=()):
    """Keep observed reserves intact alongside the tiles already being worked."""
    from ..coverage import existing_claims

    claims = existing_claims(tech, data, drills=drills)
    data["occupiedResources"] = {
        key: [list(p) for p in sorted(tiles)] for key, tiles in claims.items() if tiles
    }
