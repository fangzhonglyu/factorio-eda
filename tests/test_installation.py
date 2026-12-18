"""Studio discovers Factorio and reads local worlds without editing their folders."""

import json
from zipfile import ZipFile

import pytest

from factorio_eda.technology.engine import DEFAULT_ENGINE, PROFILES
from factorio_eda.visualization import installation, maps, server


def snapshot(path):
    return {
        p.relative_to(path): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
        for p in path.rglob("*")
        if not p.is_symlink()
    }


@pytest.fixture
def local_game(tmp_path, monkeypatch):
    monkeypatch.setattr(installation, "PREFERENCES", tmp_path / "private/installation.json")
    monkeypatch.setattr(maps, "WORLDS", tmp_path / "private/worlds")
    game = tmp_path / "game"
    engine = game / "factorio.app/Contents"
    for mod in PROFILES["space-age"]:
        p = engine / "data" / mod / "info.json"
        p.parent.mkdir(parents=True)
        p.write_text(json.dumps({"name": mod, "version": "2.1.25"}))
    file = engine / "MacOS/factorio"
    file.parent.mkdir()
    file.write_text("never run")
    file.chmod(0o700)
    saves = game / "saves"
    saves.mkdir()
    with ZipFile(saves / "Factory v1.ZIP", "w") as z:
        z.writestr("my save/level.dat", b"game")
        z.writestr("my save/control.lua", b"unexpected script")
    (saves / "unused.txt").write_text("do not read")
    (saves / "alias.zip").symlink_to(saves / "Factory v1.ZIP")
    return game


def test_direct_save_selection_is_read_only(local_game):
    game = local_game
    before = snapshot(game)
    engine, folder = installation.choose(
        dict(engine=str(game), savesPath=str(game / "saves")), "2.1.25"
    )
    assert installation.configured(DEFAULT_ENGINE) == (engine, folder)
    assert engine == game / "factorio.app"
    details = installation.describe(engine, folder)
    assert details["available"] and details["version"] == "2.1.25"
    (only,) = details["saves"]
    assert only["name"] == "Factory v1.ZIP"
    assert str(game) not in only["id"]
    data = installation.copy_save(engine, folder, only["id"])
    assert data["name"] == only["name"]
    with ZipFile(maps.archive(data["id"])) as copy:
        assert copy.read("world/level.dat") == b"game"
        assert b"unexpected" not in copy.read("world/control.lua")
    assert snapshot(game) == before
    for invalid in ("../Factory v1.ZIP", "alias.zip", str(folder / only["name"])):
        with pytest.raises(ValueError, match="moved"):
            installation.copy_save(engine, folder, invalid)
    moved = folder / only["name"]
    moved.rename(folder / "new.zip")
    moved.symlink_to(folder / "new.zip")
    with pytest.raises(ValueError, match="moved"):
        installation.copy_save(engine, folder, only["id"])


def test_only_save_verified_installation_preferences(local_game):
    game = local_game
    with pytest.raises(ValueError, match="match"):
        installation.choose({"engine": str(game)}, "2.1.0")
    with pytest.raises(ValueError, match="game folder"):
        installation.choose({"engine": str(game / "saves")}, "2.1.25")
    with pytest.raises(ValueError, match="readable"):
        installation.choose({"engine": str(game), "savesPath": str(game / "missing")}, "2.1.25")
    assert not installation.PREFERENCES.exists()
    assert not (game / "missing").exists()


def test_local_world_api_blocks_other_sites(local_game):
    h = object.__new__(server.Handler)
    h.reply = lambda data, code=200: (code, data)
    h.path = "/api/installation"
    h.headers = {"Host": "localhost:8771", "Origin": "https://example.com", "X-Factorio-EDA": "1"}
    assert h.do_POST()[0] == 403
    h.path = "/api/worlds/local"
    assert h.do_POST()[0] == 403
