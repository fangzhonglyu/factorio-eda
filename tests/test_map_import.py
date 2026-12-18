"""Studio save uploads, incremental terrain reads and immutable revisions."""

import json
from io import BytesIO
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from factorio_eda.coverage import Coverage
from factorio_eda.visualization import maps, server, staged, world
from factorio_eda.visualization.design import catalog


@pytest.fixture
def workspace(tmp_path, monkeypatch, libraries):
    monkeypatch.setattr(staged, "DESIGNS", tmp_path / "designs")
    monkeypatch.setattr(maps, "WORLDS", tmp_path / "private")
    monkeypatch.setattr(server, "available", lambda engine: True)
    tech = libraries["space-age"]
    items = catalog(tech)

    def run(**order):
        key = staged.create(order, items, tech=tech)
        staged.run(staged.directory(key), None)
        result = staged.status(key)
        assert result["state"] == "complete", result.get("message")
        return result

    return SimpleNamespace(run=run, tech=tech, items=items)


def upload(**headers):
    buf = BytesIO()
    with ZipFile(buf, "w") as save:
        save.writestr("foo/level.dat", b"test level")
        save.writestr("foo/control.lua", b"never run this")
    handler = object.__new__(server.Handler)
    handler.path = "/api/worlds"
    handler.server = SimpleNamespace(workspace=SimpleNamespace(engine=None))
    handler.headers = {
        "Host": "localhost:8765",
        "X-Factorio-EDA": "1",
        "Content-Length": str(buf.tell()),
        **headers,
    }
    buf.seek(0)
    handler.rfile = buf
    handler.reply = lambda data, code: (code, data)
    return handler.do_POST()


def test_upload_is_private_and_bounded(workspace):
    assert upload(Origin="https://example.org")[0] == 403
    assert upload(**{"X-Factorio-EDA": "0"})[0] == 403
    assert upload(**{"Content-Length": str(maps.MAX_UPLOAD + 1)})[0] == 400
    assert upload(**{"Content-Length": "123456"})[0] == 400
    assert list(maps.WORLDS.iterdir()) == []
    code, data = upload()
    assert code == 201 and set(data) == {"id"}
    path = maps.archive(data["id"])
    assert path.parent == maps.WORLDS
    assert path.stat().st_mode & 0o077 == 0
    assert b"never run" not in path.read_bytes()
    with pytest.raises(ValueError):
        maps.archive("../foo")


def base(seed, radius=384, **kw):
    return dict(
        seed=seed,
        surface="nauvis",
        radius=radius,
        peaceful=True,
        resources={},
        water=[],
        cliffs=[],
        nests=[],
        **kw,
    )


def test_import_load_more_preserves_compiled_factory(workspace, monkeypatch):
    key = upload()[1]["id"]
    reads = []

    def reader(tech, engine, *, surface, seed, world, initial_radius, chunks):
        assert world == maps.archive(key)
        reads.append((initial_radius, chunks))
        cx, cy = chunks[0] if chunks else (0, 0)
        return base(
            0,
            initial_radius,
            buildings=[[383, 0, 2, 2, "stone-wall"]],
            groundChunks=[[cx, cy, [["sand-1"]]]],
        )

    monkeypatch.setattr(world, "generate", reader)
    d = workspace.run(
        settings=dict(
            map=dict(world=key, worldName="Player.zip"),
            planning=dict(targets={"iron-gear-wheel": 120}, inputs={"iron-plate": None}),
            placement=dict(iterations=2000),
        ),
        until="export",
    )
    assert d["settings"]["map"]["seed"] == 0
    assert d["mapSource"] == "world" and d["results"]["map"]["initialRadius"] == 384
    old = staged.directory(d["id"])
    selected = workspace.run(parent=d["id"], expand=[[12, 0], [12, 0], [0, 0]])
    new = staged.directory(selected["id"])
    assert selected["stage"] == "export"
    assert selected["settings"] == d["settings"]
    assert selected["results"]["export"] == d["results"]["export"]
    assert (old / "blueprint.txt").read_bytes() == (new / "blueprint.txt").read_bytes()
    assert len(staged.read(old / maps.GROUND)) == 1 and len(staged.read(new / maps.GROUND)) == 2
    assert staged.stage_data(old, "map")["chunks"] == []
    terrain = selected["results"]["map"]
    assert terrain["chunks"] == [[12, 0]]
    assert len(terrain["buildings"]) == 1
    area = Coverage(terrain)
    assert area.known(384, 0) and area.blocked(384, 0) and area.contains(385, 0)
    assert not area.known(385, -1)
    copied = staged.save_as(selected["id"], "Copy")
    assert staged.read(staged.directory(copied) / maps.GROUND) == staged.read(new / maps.GROUND)
    assert workspace.run(parent=copied)["results"]["map"] == terrain
    assert reads == [(384, []), (0, [[12, 0]])]

    doc = json.loads(staged.download(selected["id"], "map", workspace.tech))
    assert "artifacts" not in doc
    local = staged.upload(doc, workspace.tech, workspace.items)
    assert staged.status(local)["mapSource"] == "world"
    monkeypatch.setattr(maps, "WORLDS", maps.WORLDS / "other")
    assert staged.status(local)["mapSource"] == "snapshot"
    assert workspace.run(parent=local)["results"]["map"] == terrain
    detached = staged.upload(doc, workspace.tech, workspace.items)
    offline = workspace.run(parent=detached)
    assert offline["mapSource"] == "snapshot"
    assert offline["settings"]["map"]["worldName"] == "Player.zip"
    assert offline["results"]["map"] == terrain
    with pytest.raises(ValueError, match="generated map or imported world"):
        workspace.run(parent=detached, expand=[[13, 0]])


def test_generated_map_grows_in_batches_and_resets_on_new_seed(workspace, monkeypatch):
    def reader(tech, engine, *, world, seed, chunks, **kwargs):
        assert world is None and len(chunks) == 1
        d = base(seed)
        x, y = chunks[0]
        d["water"] = [[x * 32, y * 32]]
        return d

    monkeypatch.setattr(staged, "survey", lambda folder, export, engine, seed: base(seed))
    monkeypatch.setattr(world, "generate", reader)
    blank = workspace.run(settings={"map": {"terrain": dict(base(1), blank=True)}})
    first = workspace.run(parent=blank["id"], generate=True, settings={"map": {"seed": 78}})
    a = workspace.run(parent=first["id"], expand=[[-32, 12]])
    b = workspace.run(parent=a["id"], expand=[[-32, 12], [12, 0]])
    terrain = b["results"]["map"]
    assert terrain["water"] == [[-1024, 384], [384, 0]]
    assert terrain["radius"] == 1024
    assert workspace.run(parent=b["id"])["results"]["map"] == terrain
    changed = workspace.run(parent=b["id"], settings={"map": {"seed": 80}})
    assert changed["results"]["map"]["chunks"] == []
    assert changed["results"]["map"]["radius"] == 384
    with pytest.raises(ValueError, match="changed map"):
        workspace.run(parent=b["id"], expand=[[13, 0]], settings={"map": {"seed": 12}})


def test_failed_expansion_preserves_active_revision(workspace, monkeypatch):
    monkeypatch.setattr(staged, "survey", lambda folder, export, engine, seed: base(seed))
    monkeypatch.setattr(world, "generate", lambda *args, **kwargs: base(90))
    parent = workspace.run(settings={"map": {"seed": 78}})["id"]
    key = staged.create(dict(parent=parent, expand=[[12, 0]]), workspace.items)
    assert next(staged.history(active=key))["id"] == parent
    staged.run(staged.directory(key), None)
    assert staged.status(key)["state"] == "error"
    assert next(staged.history())["id"] == parent
    assert not staged.status(parent)["results"]["map"]["chunks"]


@pytest.mark.parametrize(
    "pairs", [[], [[1, 1]], [[True, 0]], [[32, 1]], [[1, -33]], [[12]], [[12, 0]] * 257, None]
)
def test_invalid_chunk_requests(pairs):
    with pytest.raises(ValueError):
        maps.expansion(base(77), pairs)


def test_expand_legacy_world_keeps_existing_and_neighboring_drill_claims(tmp_path):
    data = base(42, 32, buildings=[[28, 1, 3, 3, "electric-mining-drill"]])
    data["resources"] = {"iron-ore": [[31, 2, 50], [16, 2, 80]]}
    path = staged.data_path(tmp_path, "map")
    staged.save(path, data)
    original = path.read_bytes()
    old = staged.stage_data(tmp_path, "map")
    assert old["occupiedResources"] == {"iron-ore": [[31, 2]]}
    assert path.read_bytes() == original
    extra = base(42, 64, occupiedResources={"iron-ore": [[32, 3]]})
    extra["resources"] = {"iron-ore": [[32, 3, 30]]}
    merged = staged.valid_map(maps.merge(old, extra, [[1, 0]]))
    assert merged["occupiedResources"]["iron-ore"] == [[31, 2], [32, 3]]
    merged["occupiedResources"]["iron-ore"].append([5, 5])
    with pytest.raises(ValueError, match="Occupied resources"):
        staged.valid_map(merged)
