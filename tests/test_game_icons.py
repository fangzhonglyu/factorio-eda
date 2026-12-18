"""Exercise the local icon index with synthetic stock directories."""

import json
from pathlib import Path

import pytest

from factorio_eda.technology.library import Technology
from factorio_eda.visualization import game_icons


def art(data, name, mod="base"):
    path = data / mod / "graphics/icons" / f"{name}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    return path


@pytest.fixture
def local_data(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    data = tmp_path / "data"
    monkeypatch.setattr(game_icons, "data_roots", lambda engine: [data])
    return data


@pytest.fixture
def tech(sample):
    sample["surface"] = {"space-platform": {"type": "surface", "name": "space-platform"}}
    return Technology.from_dump(sample, "space-age", "2.0.77")


def write_dump(raw):
    dump = Path("build/technology/space-age/prototypes.json")
    dump.parent.mkdir(parents=True, exist_ok=True)
    dump.write_text(json.dumps(raw))


def test_steam_data_is_discovered_with_headless_engine_and_launcher(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    (tmp_path / "Applications/Factorio.app/Contents/MacOS").mkdir(parents=True)
    steam = tmp_path / "Library/Application Support/Steam/steamapps/common/Factorio"
    data = steam / "factorio.app/Contents/data"
    art(data, "gleba", "space-age")
    engine = tmp_path / ".tools/factorio"
    (engine / "data/base").mkdir(parents=True)
    roots = list(game_icons.data_roots(engine))
    assert roots[0] == engine / "data"
    assert data in roots and roots.index(data) < roots.index(
        tmp_path / ".tools/demo-art/factorio/data"
    )


def test_prototype_paths_layers_and_recipe_fallbacks(local_data, sample, tech):
    item = art(local_data, "custom-sheet", "space-age")
    process = art(local_data, "fluid/sheet-processing", "space-age")
    ore = art(local_data, "ore")
    art(local_data, "ore-resource")
    sample["tool"]["sheet"]["icon"] = "__space-age__/graphics/icons/custom-sheet.png"
    sample["resource"]["ore"]["icon"] = "__base__/graphics/icons/ore-resource.png"
    sample["recipe"]["sheet"]["icon"] = "__space-age__/graphics/icons/fluid/sheet-processing.png"
    tech.recipes["sheet-recycling"] = {"results": [{"name": "ore"}]}
    sample["recipe"]["sheet-recycling"] = {
        "icons": [
            {"icon": "__quality__/graphics/icons/recycling.png"},
            {"icon": sample["tool"]["sheet"]["icon"]},
        ]
    }
    art(local_data, "recycling", "quality")
    tech.recipes["rolling"] = {
        "main_product": "sheet",
        "results": [{"name": "ore"}, {"name": "sheet"}],
    }
    tech.recipes["casting"] = {"results": [{"name": "sheet"}]}
    sample["item"]["ore"]["icons"] = [{"icon": "__base__/graphics/icons/ore.png"}]
    write_dump(sample)
    index = game_icons.icons(tech, local_data.parent)
    assert index["sheet"] == item
    assert index["recipe/sheet"] == process
    assert index["recipe/sheet-recycling"] == item
    assert index["recipe/rolling"] == index["recipe/casting"] == item
    assert index["ore"] == ore


def test_installed_filenames_without_dump_and_recycler_move(local_data, tech):
    assert not game_icons.icons(tech, local_data.parent)
    tech.entities["recycler"] = {"type": "furnace"}
    tech.items["stone-wall"] = {"type": "item"}
    tech.fluids["molten-iron"] = {}
    tech.recipes["molten-iron"] = {"results": [{"name": "molten-iron"}]}
    expected = {
        "recycler": art(local_data, "recycler", "recycler"),
        "stone-wall": art(local_data, "wall"),
        "nauvis": art(local_data, "nauvis"),
        "space-platform": art(local_data, "space-platform-surface", "space-age"),
        "normal": art(local_data, "quality-normal"),
        "molten-iron": art(local_data, "fluid/molten-iron", "space-age"),
        "recipe/molten-iron": art(local_data, "iron-ore-melting", "space-age"),
    }
    assert game_icons.icons(tech, local_data.parent) == expected
    write_dump({"furnace": {"recycler": {"icon": "__quality__/graphics/icons/recycler.png"}}})
    assert game_icons.icons(tech, local_data.parent) == expected
    tech.profile = "base"
    assert "recycler" not in game_icons.icons(tech, local_data.parent)


def test_only_known_names_and_stock_files_are_exposed(local_data, sample, tech):
    outside = art(local_data, "private", "custom-mod")
    valid = art(local_data, "ore")
    art(local_data, "not-a-prototype")
    (valid.parent / "sheet.png").symlink_to(outside)
    (valid.parent / "fluid").symlink_to(outside.parent, target_is_directory=True)
    art(local_data, "water", "custom-mod")
    sample["tool"]["sheet"]["icon"] = str(outside)
    sample["assembling-machine"]["mill"]["icon"] = "__custom-mod__/graphics/icons/private.png"
    sample["mining-drill"]["drill"]["icon"] = "__base__/graphics/icons/../icons/ore.png"
    tech.items["../ore"] = {"type": "item"}
    write_dump(sample)
    assert game_icons.icons(tech, local_data.parent) == {"ore": valid}
