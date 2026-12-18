"""A small, offline design exercises each stage boundary including a cold resume."""

import json

import pytest

from factorio_eda.visualization import staged
from factorio_eda.visualization.design import catalog


def terrain():
    return dict(
        seed=71,
        radius=96,
        peaceful=True,
        water=[],
        cliffs=[],
        nests=[],
        resources={"iron-ore": [[x, y, 300] for x in range(10, 55) for y in range(20, 51)]},
    )


def test_pause_import_and_branch_without_upstream_rebuild(tmp_path, monkeypatch, libraries):
    tech = libraries["space-age"]
    monkeypatch.setattr(staged, "DESIGNS", tmp_path)
    products = catalog(tech)
    request = dict(
        name="Iron",
        stage="map",
        until="refinement",
        settings=dict(
            map={"terrain": terrain()},
            planning={"targets": {"iron-plate": 60}},
            floorplan={"width": 48, "height": 32, "pins": {"iron-plate": [0, -30]}},
        ),
    )
    initial = staged.create(request, products)
    folder = staged.directory(initial)
    (folder / "pause").touch()
    staged.run(folder, None)
    state = staged.status(initial)
    assert state["state"] == "paused" and state["stage"] == "map"
    branch = staged.create(dict(stage="planning", until="routing", parent=initial), products)
    staged.run(staged.directory(branch), None)
    data = staged.status(branch)
    assert data["stage"] == "routing", data.get("message")
    assert data["results"]["floorplan"]["pins"]["iron-plate"] == [0, -30]
    assert data["results"]["planning"]["demand"]["iron-ore"] == 60
    trace = data["results"]["routing"]["trace"]
    assert trace["sinks"] == [dict(name="iron-plate", x=0, y=-30)]
    assert data["results"]["placement"]["estimate"]["nets"] == 2

    doc = json.loads(staged.download(branch, "routing", tech))
    imported = staged.upload(doc, tech, products)
    monkeypatch.setattr(staged, "plan", lambda *_: pytest.fail("reran planning"))
    monkeypatch.setattr(staged, "floorplan", lambda *_: pytest.fail("reran floorplan"))
    refined = staged.create(dict(stage="refinement", parent=imported), products)
    staged.run(staged.directory(refined), None)
    done = staged.status(refined)
    assert done["state"] == "complete", done.get("message")
    assert done["results"]["routing"]["trace"] == trace
    assert done["results"]["refinement"]["stats"]["poles"] > 0
    assert staged.status(branch)["stage"] == "routing"

    again = staged.create(
        dict(stage="placement", settings={"placement": {"seed": 36}}, parent=refined), products
    )
    staged.run(staged.directory(again), None)
    changed = staged.status(again)
    assert changed["results"]["placement"]["seed"] == 36
    assert "routing" not in changed["results"] and "refinement" not in changed["results"]
    assert staged.status(refined)["settings"]["placement"]["seed"] == 45


def test_reject_incompatible_import_and_invalid_start(tmp_path, monkeypatch, libraries):
    tech = libraries["space-age"]
    monkeypatch.setattr(staged, "DESIGNS", tmp_path)
    products = catalog(tech)
    with pytest.raises(ValueError, match="checkpoint"):
        staged.upload(dict(format="unknown"), tech, products)
    with pytest.raises(ValueError, match="ID"):
        staged.create({"stage": "placement", "parent": "../bad"}, products)
    with pytest.raises(ValueError, match="Factorio world"):
        staged.create(dict(stage="map", settings={"map": {"terrain": {}}}), products)


def test_pinned_module_is_a_real_bidirectional_boundary(tmp_path, monkeypatch, libraries):
    tech = libraries["space-age"]
    monkeypatch.setattr(staged, "DESIGNS", tmp_path)
    products = catalog(tech)

    def compile_order(planning, floorplan=None):
        key = staged.create(
            dict(
                stage="map",
                until="refinement",
                settings=dict(
                    map={"terrain": terrain()},
                    planning=planning,
                    floorplan=floorplan or {},
                    placement={"iterations": 2000},
                ),
            ),
            products,
        )
        staged.run(staged.directory(key), None)
        status = staged.status(key)
        assert status["state"] == "complete", status.get("message")
        return key, status["results"]

    gear = "iron-gear-wheel"
    child, results = compile_order(
        dict(targets={gear: 120}, inputs={"iron-plate": None}, center=[32, -18]),
        dict(inputPins={"iron-plate": [27, -21]}, pins={gear: [36, -15]}),
    )
    assert results["floorplan"]["center"] == [32, -18]
    assert results["refinement"]["macro"]["inputs"] == {"iron-plate": 240}
    # The cell has one redundant belt before its output drop and one after the input pickup.
    assert results["refinement"]["refinement"]["removed"] == 2
    child_size = results["refinement"]["stats"]["entities"]
    imported = staged.upload(json.loads(staged.download(child, "refinement", tech)), tech, products)
    key, results = compile_order(
        dict(
            targets={"automation-science-pack": 60},
            inputs={"iron-plate": 120, "copper-plate": 60},
            macros=[dict(id=imported, x=-5, y=-24)],
        )
    )
    assert results["planning"]["macros"][0]["rate"] == 60
    assert results["planning"]["demand"] == {}
    assert results["planning"]["inputs"] == {"iron-plate": 120, "copper-plate": 60}
    record = staged.read(staged.data_path(staged.directory(key), "refinement", True))[0]
    equipment = [e for e in record["entities"] if e.get("macro") == imported]
    assert len(equipment) == child_size
    assert sum(e.get("recipe") == gear for e in equipment) == 1
    assert any(n["branch"][1].startswith("macro/") for n in record["nets"])
    assert any(n["branch"][0] == "input/" + gear for n in record["nets"])
    assert results["synthesis"]["cells"][0]["entities"]


def test_bundle_lookup_preserves_the_game_directory(tmp_path):
    from factorio_eda.technology.engine import PROFILES, available, engine_paths, isolated

    app = tmp_path / "Games" / "factorio.app"
    exe = app / "Contents" / "MacOS" / "factorio"
    exe.parent.mkdir(parents=True)
    exe.touch()
    data = app / "Contents" / "data"
    for mod in PROFILES["space-age"]:
        (data / mod).mkdir(parents=True)
        (data / mod / "info.json").write_text('{"version":"2.1.25"}')
    assert available(app)
    assert engine_paths(exe) == engine_paths(app) == (exe, data)
    with isolated(app, "space-age") as game:
        assert game.command[0] == exe and game.version == "2.1.25"
        assert not game.path.is_relative_to(app)
        assert f"read-data={data}" in (game.path / "config.ini").read_text()
    for profile in ("base", "space-age"):
        with isolated(app, profile) as game:
            flags = json.loads((game.path / "mods/mod-list.json").read_text())["mods"]
            assert {m["name"]: m["enabled"] for m in flags}["recycler"] == (profile == "space-age")
