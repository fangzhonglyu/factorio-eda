"""Render a placed Nauvis plan with local Factorio graphics, without a game client."""

import argparse
import json
import os
import subprocess
import time
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from ..technology.library import Technology
from .area import regions

DATA = Path("build/technology/space-age")


_STEPS = ((0, -1), (1, 0), (0, 1), (-1, 0))


def belt_manifest(entities, *, underground=None):
    """Return [x, y, entering, leaving, role, span] per surface footprint.

    Positions are tile centers, headings are travel directions in quarter
    turns from north. A splitter occupies two independent straight runs.
    Belt motion is determined by physical adjacency, regardless of cargo.
    """
    tiles = {}
    for e in entities:
        name = e["name"]
        x, y, d = e["x"], e["y"], e["direction"] // 4
        if name.endswith("splitter"):
            for step in (-0.5, 0.5):
                tile = (x, y + step) if d % 2 else (x + step, y)
                tiles[tile] = (d, "splitter", name)
        elif name.endswith("transport-belt"):
            tiles[x, y] = (d, "surface", name)
        elif name.endswith("underground-belt"):
            tiles[x, y] = (d, e["underground"], name)

    incoming = {}
    for (x, y), (d, role, _) in tiles.items():
        if role == "input":
            continue  # The next tile for this belt is underground.
        dx, dy = _STEPS[d]
        target = x + dx, y + dy
        if target not in tiles:
            continue
        facing, kind, _ = tiles[target]
        if kind == "output" or (d - facing) % 4 == 2 or (kind == "splitter" and d != facing):
            continue
        incoming.setdefault(target, []).append(d)

    result = []
    for (x, y), (d, role, name) in tiles.items():
        feeds = incoming.get((x, y), [])
        # Both opposite side feeds together form a straight, two-lane merge.
        entering = feeds[0] if role == "surface" and len(feeds) == 1 else d
        span = 0
        if role == "input":
            dx, dy = _STEPS[d]
            # The viewer also requests the manifest without full art data.
            # Nauvis uses turbo belts with a maximum span of eleven tiles.
            reach = 11 if underground is None else underground[name]["max_distance"]
            for distance in range(1, reach + 1):
                if tiles.get((x + distance * dx, y + distance * dy)) == (d, "output", name):
                    span = distance
                    break
        result.append([x, y, entering, d, role, span])
    return result


def artwork(raw, names, *, belt_only, space_age=False):
    """Select only the sprite layers needed for this layout."""
    art = {}
    if "pump" in names:
        art["pump"] = {"animation": raw["pump"]["pump"]["animations"]}
    # The free demo omits Space Age turbo art. Use the base express
    # atlas for geometry, with the actual tier identified in the viewer.
    if belt_only:
        for kind in ("transport-belt", "underground-belt", "splitter"):
            proto = raw[kind][("turbo-" if space_age else "express-") + kind]
            tile = {"belt": proto["belt_animation_set"]["animation_set"]}
            if "structure" in proto:
                tile["structure"] = proto["structure"]
            if "structure_patch" in proto:
                tile["patch"] = proto["structure_patch"]
            art["turbo-" + kind] = tile
        for kind in ("arithmetic-combinator", "decider-combinator"):
            art[kind] = {"pictures": raw[kind][kind]["sprites"]}

    for kind in (
        "solar-panel",
        "accumulator",
        "assembling-machine",
        "beacon",
        "electric-pole",
        "furnace",
        "inserter",
        "logistic-container",
        "mining-drill",
        "offshore-pump",
        "pipe",
        "pipe-to-ground",
        "roboport",
        "transport-belt",
    ):
        for name in sorted(names & raw[kind].keys()):
            if name in art:
                continue
            p = raw[kind][name]
            art[name] = {
                k: p[k]
                for k in (
                    "picture",
                    "animation",
                    "base",
                    "base_picture",
                    "base_patch",
                    "base_animation",
                    "door_animation_up",
                    "door_animation_down",
                    "pictures",
                    "platform_picture",
                    "hand_base_picture",
                    "hand_open_picture",
                )
                if k in p
            }
            if name == "accumulator":
                art[name]["picture"] = p["chargable_graphics"]["picture"]
            if "graphics_set" in p:
                gfx = p["graphics_set"]
                if name == "beacon":
                    art[name]["parts"] = [
                        layer["animation"]
                        for layer in gfx["animation_list"]
                        if layer.get("always_draw")
                    ]
                    art[name]["slots"] = [
                        item[0]["pictures"] for item in gfx["module_visualisations"][0]["slots"]
                    ]
                elif space_age or name != "big-mining-drill":
                    art[name]["animation"] = gfx["animation"]
                    if name == "electric-furnace":
                        art[name]["working"] = [
                            v["animation"] for v in gfx["working_visualisations"]
                        ]
                    if name == "offshore-pump":
                        art[name]["legs"] = gfx["base_pictures"]
                        art[name]["glass"] = gfx["glass_pictures"]
            if name == "transport-belt":
                art[name]["belt"] = p["belt_animation_set"]["animation_set"]
    return {key: value for key, value in art.items() if key in names}


def sheet_names(obj):
    """Walk graphics specifications from the installed prototype dump."""
    if isinstance(obj, list):
        for child in obj:
            yield from sheet_names(child)
    elif isinstance(obj, dict):
        for key, value in obj.items():
            if key in ("filename", "picture") and isinstance(value, str):
                yield value
            else:
                yield from sheet_names(value)


def scene(folder, assets):
    def read(name):
        return json.loads((folder / name).read_text())

    raw = json.loads((DATA / "prototypes.json").read_text())
    plan = read("plan.json")
    boxes = regions(Technology.load(DATA / "library.json"), plan["entities"])
    entities = plan["entities"]
    names = {e["name"] for e in entities}
    art = artwork(raw, names, belt_only=plan.get("belt_only"))
    ground = read("ground.json")
    north = 174 - 2 * len(ground)
    tile = {
        name: raw["tile"][name]["variants"]["main"][0]
        for name in {v for row in ground for v in row}
    }
    terrain = read("terrain.json")
    ore = {
        k: [[x, y] for x, y, _ in coords if -260 <= x <= 112 and north <= y <= 172]
        for k, coords in terrain["resources"].items()
    }
    sheets = {name: raw["resource"][name]["stages"]["sheet"] for name in ore}
    files = {}

    for name in set(sheet_names([art, tile, sheets])):
        if name.startswith("__base__/graphics/"):
            path = assets / name.removeprefix("__base__/graphics/")
            if not path.is_file():
                raise FileNotFoundError(path)
            files[name] = path.resolve().as_uri()
    drill = Path(".tools/nauvis-art/Big_mining_drill.gif")
    if not drill.is_file():
        raise FileNotFoundError(drill)
    files["drill"] = drill.resolve().as_uri()
    return dict(
        entities=entities,
        belts=belt_manifest(entities, underground=raw["underground-belt"]),
        art=art,
        ground=ground,
        north=north,
        tiles=tile,
        ores=ore,
        sheets=sheets,
        wires=plan["wires"],
        regions=boxes,
        files=files,
    )


def render(data, path, rect, scale):
    x, y, w, h = rect
    template = Path(__file__).with_name("raster.html").read_text()
    payload = dict(data, rect=[x, y, w, h], scale=scale)
    template = template.replace("/*raster.js*/", Path(__file__).with_name("raster.js").read_text())
    page = template.replace(
        "/*SCENE*/", json.dumps(payload, separators=(",", ":")).replace("<", "\\u003c")
    )
    with TemporaryDirectory() as td, NamedTemporaryFile("w", suffix=".html", dir=Path.cwd()) as fp:
        fp.write(page)
        fp.flush()
        out = Path(td) / "map.png"
        proc = subprocess.Popen(
            [
                "firefox",
                "--no-remote",
                "--headless",
                "--profile",
                td,
                "--screenshot",
                str(out),
                "--window-size",
                f"{w * scale},{h * scale}",
                Path(fp.name).as_uri(),
            ],
            env=os.environ | {"GSETTINGS_BACKEND": "memory", "XDG_CACHE_HOME": td},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        # Some Firefox builds leave the headless process running on Linux.
        # A completed PNG can be collected before profile shutdown.
        try:
            for _ in range(600):
                if out.exists() and out.stat().st_size >= 12:
                    with out.open("rb") as png:
                        png.seek(-8, 2)
                        if png.read(4) == b"IEND":
                            path.write_bytes(out.read_bytes())
                            return
                if proc.poll() is not None:
                    raise RuntimeError(proc.stderr.read().decode()[-1200:])
                time.sleep(0.1)
            raise TimeoutError("No PNG produced by Firefox")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("plan", type=Path)
    p.add_argument(
        "--assets", type=Path, default=Path(".tools/demo-art/factorio/data/base/graphics")
    )
    p.add_argument("--region", choices=("core", "routed", "site"), default="core")
    p.add_argument("--rect", type=int, nargs=4, metavar=("X", "Y", "W", "H"))
    p.add_argument("--scale", type=int, default=24)
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    if args.scale <= 0 or (args.rect and min(args.rect[2:]) <= 0):
        p.error("Width, height and pixels per tile must be positive")
    data = scene(args.plan, args.assets)
    q = data["regions"][args.region]
    rect = args.rect or [q["x"] - 4, q["y"] - 4, q["width"] + 8, q["height"] + 8]
    render(data, args.out or args.plan / (args.region + ".png"), rect, args.scale)

    if (
        args.region == "site"
        and not args.rect
        and not args.out
        and (args.plan / "audit.jsonl").is_file()
    ):
        from .view import publish

        logs = [json.loads(line) for line in (args.plan / "audit.jsonl").read_text().splitlines()]
        publish(args.plan, logs, geometry=data["regions"])


if __name__ == "__main__":
    main()
