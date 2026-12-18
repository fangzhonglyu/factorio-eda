"""Generate Nauvis in the engine and read the actual terrain before planning."""

import json
from pathlib import Path
from shutil import copyfile

from ..technology.engine import DEFAULT_ENGINE, isolated

ROOT = Path(__file__).parent
SETTINGS = {
    "peaceful_mode": True,
    "autoplace_controls": {
        k: {"frequency": 3, "size": 3, "richness": 6 if k == "crude-oil" else 3}
        for k in ("iron-ore", "copper-ore", "coal", "stone", "crude-oil")
    },
}


def generate(seed, folder, engine=DEFAULT_ENGINE, radius=384):
    folder.mkdir(parents=True, exist_ok=True)
    with isolated(engine, "space-age") as game:
        archive = game.path / "saves" / "terrain.zip"
        archive.parent.mkdir()
        (game.path / "settings.json").write_text(json.dumps(SETTINGS))
        game.run(
            "--create",
            str(archive),
            "--map-gen-seed",
            str(seed),
            "--map-gen-settings",
            "settings.json",
        )
        copyfile(archive, folder / f"Nauvis-{seed}-unbuilt.zip")
        game.run("--map2scenario", "terrain.zip")
        original = game.path / "scenarios/terrain.zip/blueprint.zip"
        copyfile(original, folder / "terrain.zip")
        d = game.path / "scenarios/survey"
        d.mkdir()
        copyfile(original, d / "blueprint.zip")
        copyfile(ROOT / "terrain.lua", d / "terrain.lua")
        (d / "control.lua").write_text(f"""local t=require("terrain")
script.on_init(function()
 local map=t.survey(t.generate({radius}),{radius})
 helpers.write_file("terrain.json",helpers.table_to_json(map))
end)""")
        game.run("--scenario2map", "survey")
        item = json.loads((game.path / "script-output/terrain.json").read_text())
        assert item["seed"] == seed and item["peaceful"]
        item["radius"] = radius
        item["settings"] = SETTINGS
        (folder / "terrain.json").write_text(json.dumps(item, separators=(",", ":")))
        return item
