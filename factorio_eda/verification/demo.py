"""Package an actual engine-built map, with only the level script required at load."""

import json
from dataclasses import asdict
from pathlib import Path
from shutil import copyfile

from ..blueprint import blueprint, encode
from ..technology.engine import isolated


def save(analysis, tech, engine, destination):
    d = analysis.design
    if tech.profile != "base" or d.problem.supplies or d.problem.surface != "nauvis":
        raise ValueError("The demonstration save requires a self-fed base-game Nauvis factory")
    export = blueprint(analysis, tech)
    spec = {
        "demo": True,
        "blueprint": encode(export),
        "entities": export["blueprint"]["entities"],
        "width": d.problem.width,
        "height": d.problem.height,
        "patches": [{"name": p.resource, **asdict(p.area)} for p in d.problem.patches],
        "targets": [
            {"name": t.name, "x": t.tile[0], "y": t.tile[1], "quality": t.quality}
            for t in d.problem.targets
        ],
        "qualities": ["normal"],
        "feeds": [],
    }
    name = "Ore-to-Science"
    with isolated(engine, tech.profile) as game:
        folder = game.path / "scenarios" / name
        folder.mkdir(parents=True)
        for script in ("control.lua", "demo.lua"):
            copyfile(Path(__file__).with_name(script), folder / script)
        (folder / "case.lua").write_text("return " + json.dumps(json.dumps(spec)))
        game.run("--scenario2map", name)
        archive = game.path / "saves" / (name + ".zip")
        # Verify the archive still loads in a separate base-only engine instance.
        with isolated(engine, tech.profile) as check:
            check.run("--benchmark", str(archive), "--benchmark-ticks", "120")
        destination.parent.mkdir(exist_ok=True, parents=True)
        copyfile(archive, destination)


def replay(archive, tech, engine, minutes=34):
    """Collect the standalone scenario's own counters from a fresh headless load."""
    with isolated(engine, tech.profile) as check:
        check.run(
            "--benchmark", str(archive.resolve()), "--benchmark-ticks", str(minutes * 3600 + 2)
        )
        log = check.path / "script-output" / "science-counts.jsonl"
        counts = [json.loads(line) for line in log.read_text().splitlines()]
        if len(counts) != minutes:
            raise RuntimeError("Demo did not record every minute")
        return counts
