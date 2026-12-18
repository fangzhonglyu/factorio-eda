"""Read actual Factorio maps and explicit chunks without executing supplied scripts."""

import json
import os
import zlib
from pathlib import Path
from zipfile import ZipFile

import pytest

from factorio_eda.technology.engine import isolated
from factorio_eda.visualization import world
from factorio_eda.visualization.staged import valid_map

ENGINE = os.environ.get("EDA_TEST_ENGINE")
needs_game = pytest.mark.skipif(not ENGINE, reason="Requires Factorio Space Age")


def test_private_copy_contains_no_uploaded_code_or_mod_state(tmp_path):
    source, clean = tmp_path / "user.zip", tmp_path / "copy.zip"
    with ZipFile(source, "w") as z:
        z.writestr("old-save/level.datmetadata", (5).to_bytes(8, "little"))
        z.writestr("old-save/level.dat0", zlib.compress(b"level"))
        for path in (
            "control.lua",
            "script.dat",
            "nested/other.lua",
            "info.json",
            "script-init.dat",
        ):
            z.writestr("old-save/" + path, b"untrusted")
    original = source.read_bytes()
    world.prepare_world(source, clean)
    assert source.read_bytes() == original
    with ZipFile(clean) as z:
        assert set(z.namelist()) == {
            "world/control.lua",
            "world/info.json",
            "world/level.dat0",
            "world/level.datmetadata",
        }
        assert zlib.decompress(z.read("world/level.dat0")) == b"level"
        assert z.read("world/control.lua").startswith(b"--")
        assert b"untrusted" not in z.read("world/control.lua")
        assert z.read("world/info.json").strip() == b"null"
    with pytest.raises(ValueError, match="separate"):
        world.prepare_world(source, source)
    assert source.read_bytes() == original


@pytest.mark.parametrize(
    "members",
    [
        {"w/control.lua": b"error()"},
        {"w/level.dat0": b"data"},
        {"w/level.dat": b"data", "w/../control.lua": b"code"},
        {"w/level.dat": b"data", "other/level.dat": b"more"},
        {"w/level.datmetadata": b"x" * 8, "w/level.dat0": b"data"},
        {
            "w/level.datmetadata": (5).to_bytes(8, "little"),
            "w/level.dat0": b"data",
            "w/level.dat2": b"more",
        },
    ],
)
def test_reject_invalid_save_structure(tmp_path, members):
    source, dest = tmp_path / "user.zip", tmp_path / "copy.zip"
    with ZipFile(source, "w") as z:
        for name, contents in members.items():
            z.writestr(name, contents)
    with pytest.raises(ValueError):
        world.prepare_world(source, dest)
    assert not dest.exists()


def test_reject_corrupt_and_large_zip(tmp_path, monkeypatch):
    source, dest = tmp_path / "user.zip", tmp_path / "copy.zip"
    source.write_bytes(b"invalid")
    with pytest.raises(ValueError, match="corrupt"):
        world.prepare_world(source, dest)
    monkeypatch.setattr(world, "MAX_UPLOAD", 5)
    with pytest.raises(ValueError, match="MiB"):
        world.prepare_world(source, dest)
    assert not dest.exists()


def test_sparse_regions_validate_and_merge_coordinates():
    assert world._regions(0, [[31, -32], [31, -32]]) == (1024, [[31, -32, True]])
    radius, regions = world._regions(32, [[-1, 0], [3, 5]])
    assert radius == 192 and len(regions) == 5
    assert world._runs([(32, 1, 40, 2), (15, 1, 32, 2), (90, 1, 91, 2)]) == [
        [15, 1, 25],
        [90, 1, 1],
    ]
    for radius, chunks in ((-1, []), (0, []), (128, [[False, 1]]), (64, [[3, 32]]), (1025, [])):
        with pytest.raises(ValueError):
            world._regions(radius, chunks)


@pytest.fixture(scope="module")
def player_save(tmp_path_factory):
    """An actual save with a machine straddling chunks and a customized ore tile."""
    path = tmp_path_factory.mktemp("world") / "player.zip"
    with isolated(Path(ENGINE), "space-age", extra_mod="eda-world-fixture") as game:
        mod = game.path / "mods/eda-world-fixture_0.1.0"
        mod.mkdir()
        (mod / "info.json").write_text(
            json.dumps(
                dict(
                    name="eda-world-fixture",
                    version="0.1.0",
                    title="Test map",
                    author="EDA",
                    factorio_version=game.version.rsplit(".", 1)[0],
                    dependencies=["base", "space-age"],
                )
            )
        )
        (mod / "control.lua").write_text("""
script.on_init(function()
    local s = game.surfaces.nauvis
    s.request_to_generate_chunks({0,0},3)
    s.force_generate_chunk_requests()
    for _,e in pairs(s.find_entities({{0,0},{40,22}})) do e.destroy() end
    local ground = {}
    for x=0,39 do for y=0,21 do
        table.insert(ground, {name="grass-1",position={x,y}})
    end end
    s.set_tiles(ground)
    s.set_tiles({{name="water",position={7,7}}})
    assert(s.create_entity{name="iron-ore",position={5.5,5.5},amount=765432})
    assert(s.create_entity{name="assembling-machine-1",position={32.5,16.5},force="player"})
    assert(s.create_entity{name="transport-belt",position={10.5,10.5},force="player"})
    -- The drill has a 3x3 body, but reaches the neighboring chunk.
    for x=30,33 do
        assert(s.create_entity{name="iron-ore",position={x+0.5,5.5},amount=1000})
    end
    assert(s.create_entity{name="electric-mining-drill",position={30.5,5.5},force="player"})
    assert(s.create_entity{name="crude-oil",position={16.5,5.5},amount=300000})
    assert(s.create_entity{name="pumpjack",position={16.5,5.5},force="player"})
end)
""")
        game.run("--create", "player.zip", "--map-gen-seed", "77")
        with ZipFile(game.path / "player.zip") as original, ZipFile(path, "w") as out:
            for info in original.infolist():
                if not info.filename.endswith("/control.lua"):
                    out.writestr(info.filename, original.read(info))
            out.writestr("player/control.lua", 'error("executed save-supplied Lua")')
    return path


@needs_game
def test_read_save_and_expand_only_requested_chunks(libraries, player_save):
    original = player_save.read_bytes()
    tech = libraries["space-age"]
    opts = dict(surface="nauvis", seed=1, world=player_save)
    data = world.generate(tech, Path(ENGINE), **opts, initial_radius=64)
    valid_map(data)
    assert data["seed"] == 77 and data["surface"] == "nauvis"
    assert data["worldPeaceful"] is False
    assert data["buildings"].count([31, 15, 3, 3, "assembling-machine-1"]) == 1
    assert [10, 10, 1, 1, "transport-belt"] in data["buildings"]
    assert [5, 5, 765432] in data["resources"]["iron-ore"]
    assert data["occupiedResources"]["iron-ore"] == [[30, 5], [31, 5], [32, 5]]
    assert data["occupiedResources"]["crude-oil"] == [[16, 5]]
    assert [7, 7] in data["water"]
    rows = next(rows for x, y, rows in data["groundChunks"] if (x, y) == (0, 0))
    assert rows[7][7] == "water"
    extra = world.generate(tech, Path(ENGINE), **opts, initial_radius=0, chunks=[[1, 0], [19, -10]])
    assert extra["buildings"] == [[31, 15, 3, 3, "assembling-machine-1"]]
    assert extra["occupiedResources"]["iron-ore"] == [[32, 5]]
    assert [(x, y) for x, y, _ in extra["groundChunks"]] == [(1, 0), (19, -10)]
    for _, _, rows in extra["groundChunks"]:
        assert len(rows) == 32 and all(len(r) == 32 for r in rows)
        assert not any(tile == "out-of-map" for r in rows for tile in r)
    assert all((x // 32, y // 32) in {(1, 0), (19, -10)} for x, y in extra["water"])
    assert player_save.read_bytes() == original


@needs_game
def test_vulcanus_from_unvisited_save_and_matching_seed(libraries, player_save):
    tech = libraries["space-age"]
    original = player_save.read_bytes()
    data = world.generate(
        tech,
        Path(ENGINE),
        surface="vulcanus",
        seed=None,
        world=player_save,
        initial_radius=128,
        chunks=[[19, -10]],
    )
    valid_map(data, "vulcanus")
    assert data["surface"] == "vulcanus" and data["seed"] == 77
    assert set(data["obstacles"]) == {"lava", "cliffs", "territory"}
    chunk = world.generate(
        tech,
        Path(ENGINE),
        surface="vulcanus",
        seed=77,
        initial_radius=0,
        chunks=[[19, -10], [-1, 3]],
    )
    assert chunk["surfaceSeed"] == data["surfaceSeed"]
    for ground in chunk["groundChunks"]:
        assert ground in data["groundChunks"]

    # The second chunk cuts through the rounded tile boxes of sloping cliffs.
    def tiles(mask):
        return {(x + i, y) for x, y, n in mask for i in range(n)}

    for name, mask in chunk["obstacles"].items():
        expected = {
            (x, y)
            for x, y in tiles(data["obstacles"][name])
            if (x // 32, y // 32) in {(19, -10), (-1, 3)}
        }
        assert tiles(mask) == expected
    assert player_save.read_bytes() == original


@needs_game
def test_zero_seed_uses_standard_nauvis_settings(libraries):
    data = world.generate(
        libraries["space-age"], Path(ENGINE), surface="nauvis", seed=0, initial_radius=64
    )
    valid_map(data)
    assert data["surface"] == "nauvis" and data["seed"] == 0
    assert data["settings"] == world.SETTINGS and data["worldPeaceful"]
    assert len(data["groundChunks"]) == 16
