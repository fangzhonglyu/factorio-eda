"""Find an intact Vulcanus blueprint site on a fresh generated planet."""

import json
from pathlib import Path

import numpy as np
from scipy.signal import fftconvolve

from ..coverage import Coverage
from ..nauvis.belts.path import STEPS
from ..nauvis.render import belt_manifest
from ..technology.engine import isolated

MOD = "factorio-eda-vulcanus-survey"


def generate(tech, engine, seed, *, ground=None):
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
                    title="Vulcanus map",
                    author="Factorio EDA",
                    factorio_version=game.version.rsplit(".", 1)[0],
                    dependencies=["base", "space-age"],
                )
            )
        )
        (mod / "control.lua").write_bytes(Path(__file__).with_suffix(".lua").read_bytes())
        game.run("--create", "survey.zip", "--map-gen-seed", str(seed))
        report = game.path / "script-output" / "survey.json"
        if not report.is_file():
            raise RuntimeError("Factorio did not return a Vulcanus map")
        data = json.loads(report.read_bytes())
        if ground:
            ground.write_bytes(report.with_name("ground.json").read_bytes())
    if data["seed"] != seed:
        raise RuntimeError("Factorio generated a different map seed")
    # Empty Lua sequences can serialize as objects.
    data["obstacles"] = {k: rows or [] for k, rows in data["obstacles"].items()}
    return data


def _footprint(result):
    box = result["bounds"]
    surface = np.zeros((box["height"], box["width"]), dtype=bool)
    buried = np.zeros_like(surface)
    mouths = {}
    for e in result["entities"]:
        w, h = result["sizes"][e["name"]]
        if e.get("direction", 0) % 8:
            w, h = h, w
        x = int(e["x"] - w / 2) - box["x"]
        y = int(e["y"] - h / 2) - box["y"]
        surface[y : y + h, x : x + w] = True
        if e["name"] == "pipe-to-ground":
            mouths[x, y] = e["direction"]
    # Lava interrupts both kinds of tunnel even when both ends are on land.
    # Cliffs only block surface entities.
    belts = (e for e in result["entities"] if e["name"].endswith("belt"))
    for x, y, _, direction, _, span in belt_manifest(belts):
        if span:
            dx, dy = STEPS[direction]
            for i in range(1, span):
                buried[int(y - box["y"]) + dy * i, int(x - box["x"]) + dx * i] = True
    for (x, y), d in mouths.items():
        if d not in (0, 12):
            continue
        dx, dy = (1, 0) if d == 12 else (0, 1)
        u, v = x + dx, y + dy
        while u < box["width"] and v < box["height"] and mouths.get((u, v)) != (d + 8) % 16:
            buried[v, u] = True
            u, v = u + dx, v + dy
    return surface, buried


def _find_site(result, data, center=None):
    box, r = result["bounds"], data["radius"]
    if max(box["width"], box["height"]) > 2 * r:
        return None, False
    # Factorio snaps landing pads to the 2×2 grid on import. Translate the whole
    # assembly together to keep the filtered inserters next to the pad.
    pad = next((e for e in result["entities"] if e["name"] == "cargo-landing-pad"), None)

    def aligned(x, y):
        if not pad:
            return True
        return ((pad["x"] + x - box["x"]) % 2 == 0) & ((pad["y"] + y - box["y"]) % 2 == 0)

    def fits(x, y):
        return -r <= x <= r - box["width"] and -r <= y <= r - box["height"]

    coverage = Coverage(data)
    if center is not None:
        left = center[0] - box["width"] // 2
        top = center[1] - box["height"] // 2
        candidates = [(left, top)]
        if not aligned(left, top):
            candidates = [
                (x, y)
                for x in (left, left - 1, left + 1)
                for y in (top, top - 1, top + 1)
                if aligned(x, y)
            ]
        candidates = [(x, y) for x, y in candidates if fits(x, y)]
        if not candidates:
            return None, False
        if coverage.tiles is not None:
            # A pinned assembly may shift one tile for pad alignment. Do
            # not report a conflict until all legal grid offsets are tried.
            choices = [
                (x, y)
                for x, y in candidates
                if coverage.contains(x, y, box["width"], box["height"])
            ]
            if not choices:
                coverage.require(
                    f"Factory at center {tuple(center)}",
                    *candidates[0],
                    box["width"],
                    box["height"],
                )
            candidates = choices
        if data.get("blank"):
            left, top = candidates[0]
            return dict(x=left - box["x"], y=top - box["y"]), False
    surface, buried = _footprint(result)

    if center is not None:

        def blocked_at(kind, x, y, shape):
            return sum(
                int(shape[v - y, max(0, u - x) : u + size - x].sum())
                for u, v, size in data["obstacles"][kind]
                if y <= v < y + box["height"] and u + size > x and u < x + box["width"]
            )

        valid = [
            (blocked_at("territory", x, y, surface), x, y)
            for x, y in candidates
            if not blocked_at("lava", x, y, surface | buried)
            and not blocked_at("cliffs", x, y, surface)
        ]
        if not valid:
            return None, False
        danger, left, top = min(valid, key=lambda c: c[0])
        return dict(x=left - box["x"], y=top - box["y"]), bool(danger)

    def overlap(kind, shape):
        if not data["obstacles"][kind]:
            return np.zeros(
                (2 * r - shape.shape[0] + 1, 2 * r - shape.shape[1] + 1), dtype=np.int32
            )
        terrain = np.zeros((2 * r, 2 * r), dtype=bool)
        for x, y, length in data["obstacles"][kind]:
            terrain[y + r, x + r : x + r + length] = True
        # Score every translation at once. The reversed kernel counts
        # overlapping tiles with the given footprint at each top-left tile.
        return np.rint(fftconvolve(terrain, shape[::-1, ::-1], mode="valid"))

    clear = (overlap("lava", surface | buried) == 0) & (overlap("cliffs", surface) == 0)
    if coverage.tiles is not None:
        # Match the whole floor rectangle against coverage, not just the
        # visible machinery. This also covers all belts and buried pipes.
        prefix = np.pad(
            coverage.mask().cumsum(0, dtype=np.int32).cumsum(1, dtype=np.int32), ((1, 0), (1, 0))
        )
        h, w = box["height"], box["width"]
        clear &= prefix[h:, w:] - prefix[:-h, w:] - prefix[h:, :-w] + prefix[:-h, :-w] == 0
    ys, xs = np.nonzero(clear)
    if pad:
        valid = aligned(xs - r, ys - r)
        ys, xs = ys[valid], xs[valid]
    if not len(xs):
        return None, False
    danger = overlap("territory", surface)[ys, xs]
    distance = (xs - r + box["width"] / 2) ** 2 + (ys - r + box["height"] / 2) ** 2
    i = np.lexsort((distance, danger))[0]
    offset = dict(x=int(xs[i]) - r - box["x"], y=int(ys[i]) - r - box["y"])
    return offset, bool(danger[i])


def survey(tech, engine, result, seed):
    """Return a compressed survey and a translation for the compiled entity coordinates."""
    if type(seed) is not int or not 1 <= seed <= 4294967295:
        raise ValueError("Choose a map seed between 1 and 4294967295")
    data = generate(tech, engine, seed)
    data["offset"], data["territoryOverlap"] = _find_site(result, data)
    return data
