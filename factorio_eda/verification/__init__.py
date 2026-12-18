"""Run a test mod in an isolated Factorio save and evaluate per-terminal measurements."""

import json
from dataclasses import asdict
from fractions import Fraction
from pathlib import Path
from shutil import copyfile

from ..blueprint import blueprint, encode
from ..database import Analysis
from ..technology import engine
from ..technology.library import Technology
from ..technology.quality import tiers
from .live import benchmark

MOD = "factory-eda-test"


def _measure(samples, limits, window, windows, *, ceiling=False):
    """Use exact aggregate bounds and allow one item's rounding within each window."""
    if len(samples) != windows or any(len(row) != len(limits) for row in samples):
        raise RuntimeError("Incomplete engine measurements")
    result = []
    for i, (name, limit) in enumerate(limits):
        counts = [row[i] for row in samples]
        requirement = Fraction(limit) * window / 3600
        differences = [(requirement - n if ceiling else n - requirement) for n in counts]
        result.append(
            {
                "id": name,
                "counts": counts,
                "limit_per_minute": float(limit),
                "measured_per_minute": sum(counts) * 3600 / (window * windows),
                "passed": sum(differences) >= 0 and min(differences) > -1,
            }
        )
    return result


def simulate(
    analysis: Analysis,
    tech: Technology,
    root: Path,
    *,
    warmup: int = 1200,
    window: int = 3600,
    windows: int = 3,
    layout_only: bool = False,
    peaceful: bool = False,
    audit: bool = False,
) -> dict:
    d = analysis.design
    if d.problem.surface != "nauvis" or any(
        t.kind != "item" for t in (*d.problem.targets, *d.problem.supplies)
    ):
        raise ValueError("The headless harness currently accepts Nauvis item targets.")
    if warmup < 0 or min(window, windows) < 1:
        raise ValueError("Use nonnegative warmup and positive window length and count.")
    if any(tech.resources[p.resource]["category"] != "basic-solid" for p in d.problem.patches):
        raise ValueError("The headless harness currently seeds solid ore deposits only.")
    export = blueprint(analysis, tech, layout_only=layout_only)
    supply_ports = {t.id: t for t in d.problem.supplies}
    feeds = []
    if not layout_only:
        channels = {c.id: c for c in d.routing.channels}
        sources = {t.id: t.source for t in d.implementation.transfers}
        lanes = {}
        for route in d.routing.paths:
            port_id = sources[route.transfer]
            if port_id in supply_ports:
                lane = channels[route.channels[0]].kind
                if lanes.setdefault(port_id, lane) != lane:
                    raise ValueError(f"External feed {port_id} requires a single input lane.")
        for draw in d.production.imports:
            t = supply_ports[draw.port]
            feeds.append(
                {
                    "x": t.tile[0],
                    "y": t.tile[1],
                    "name": t.name,
                    "quality": t.quality,
                    "lane": 1 if lanes[draw.port] == "left" else 2,
                    "per_minute": float(draw.per_minute),
                }
            )
    data = {
        "peaceful": peaceful,
        "audit": audit,
        "blueprint": encode(export),
        "entities": export["blueprint"]["entities"],
        "width": d.problem.width,
        "height": d.problem.height,
        "patches": [{"name": p.resource, **asdict(p.area)} for p in d.problem.patches],
        "targets": [
            {
                "name": t.name,
                "x": t.tile[0],
                "y": t.tile[1],
                "quality": t.quality,
                "lane": {"left": 1, "right": 2}.get(t.lane),
            }
            for t in d.problem.targets
        ],
        "qualities": tiers(tech, d.problem.quality_cap),
        "feeds": feeds,
        "warmup": warmup,
        "window": window,
        "windows": windows,
        "layout_only": layout_only,
    }
    ticks = 2 if layout_only else warmup + window * windows + 2
    result = run_fixture(tech, root, Path(__file__).with_name("control.lua"), data, ticks)
    if result.get("built") != len(data["entities"]):
        raise RuntimeError("Factorio did not build the entire blueprint.")
    summary = {
        "engine": tech.version,
        "profile": tech.profile,
        "built": result["built"],
        "mode": "placement" if layout_only else "throughput",
        "passed": True,
    }
    if not layout_only:
        targets = _measure(
            result["samples"], [(t.id, t.per_minute) for t in d.problem.targets], window, windows
        )
        supplies = _measure(
            result["draws"],
            [(p.id, p.max_per_minute) for p in d.problem.patches],
            window,
            windows,
            ceiling=True,
        )
        for row, terminal in zip(targets, d.problem.targets, strict=True):
            row.update(item=terminal.name, quality=terminal.quality)
        summary.update(
            peaceful=peaceful,
            deaths=result.get("deaths", 0),
            targets=targets,
            supplies=supplies,
            inputs=[
                {
                    "id": draw.port,
                    "planned_per_minute": float(draw.per_minute),
                    "counts": [window[i] for window in result["inputs"]],
                }
                for i, draw in enumerate(d.production.imports)
            ],
            warmup_ticks=warmup,
            window_ticks=window,
            windows=windows,
            passed=not result.get("deaths", 0) and all(row["passed"] for row in targets + supplies),
        )
        if audit:
            summary["history"] = result.get("history", [])
    return summary


def run_fixture(
    tech: Technology,
    root: Path,
    script: Path,
    data: dict,
    ticks: int,
    *,
    world=None,
    on_sample=None,
) -> dict:
    """Run a local test script with a JSON case and return its measurements."""
    with engine.isolated(root, tech.profile, extra_mod=MOD) as game:
        if game.version != tech.version:
            raise ValueError(
                f"Engine version {game.version} differs from technology {tech.version}."
            )
        mod = game.path / "mods" / f"{MOD}_0.1.0"
        mod.mkdir()
        (mod / "info.json").write_text(
            json.dumps(
                {
                    "name": MOD,
                    "version": "0.1.0",
                    "title": "Factory test fixture",
                    "author": "Factorio EDA",
                    "factorio_version": game.version.rsplit(".", 1)[0],
                    "dependencies": list(engine.PROFILES[tech.profile]),
                }
            )
        )
        (mod / "control.lua").write_bytes(script.read_bytes())
        # The mod reads a quoted JSON string. No data from a checkpoint becomes Lua code.
        (mod / "case.lua").write_text("return " + json.dumps(json.dumps(data)))
        settings = []
        if data.get("peaceful"):
            (game.path / "peaceful.json").write_text(json.dumps({"peaceful_mode": True}))
            settings = ["--map-gen-settings", "peaceful.json"]
        if world is None:
            game.run(
                "--create", "fixture.zip", "--map-gen-seed", str(data.get("map_seed", 1)), *settings
            )
        else:
            copyfile(world, game.path / "fixture.zip")
        log = benchmark(game, "fixture.zip", ticks, on_sample)
        report = game.path / "script-output/measurements.json"
        if not report.is_file():
            raise RuntimeError(f"Missing headless measurements.\n{log[-2000:]}")
        return json.loads(report.read_text())
