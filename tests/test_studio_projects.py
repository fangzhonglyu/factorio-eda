"""The studio keeps project identity separate from immutable compiler revisions."""

import json

import pytest

from factorio_eda.visualization import staged
from factorio_eda.visualization.design import catalog
from factorio_eda.visualization.server import Workspace


def blank():
    return dict(
        seed=1, radius=384, peaceful=True, blank=True, resources={}, water=[], cliffs=[], nests=[]
    )


def test_blank_macro_history_and_save_as(tmp_path, monkeypatch, libraries):
    tech = libraries["space-age"]
    products = catalog(tech)
    monkeypatch.setattr(staged, "DESIGNS", tmp_path)
    monkeypatch.setattr(staged, "survey", lambda *_: pytest.fail("blank map launched Factorio"))

    def run(**order):
        key = staged.create(order, products)
        staged.run(staged.directory(key), None)
        status = staged.status(key)
        assert status["state"] == "complete", status.get("message")
        return status

    first = run(
        stage="map",
        settings=dict(
            map=dict(terrain=blank()),
            planning=dict(targets={"iron-gear-wheel": 120}, inputs={"iron-plate": None}),
            placement=dict(iterations=2000),
        ),
    )
    assert first["name"] == "Factory 1"
    assert first["mapSource"] == "blank"
    mapped = run(parent=first["id"], stage="planning", until="synthesis")
    done = run(parent=mapped["id"], stage="floorplan", until="refinement")
    assert done["macro"]["inputs"] == {"iron-plate": 240}
    assert done["mapSource"] == "blank"
    (head,) = staged.history()
    assert head["id"] == done["id"]
    assert head["revisionCount"] == 3
    assert head["targets"] == {"iron-gear-wheel": 120}
    assert [r["id"] for r in done["revisions"]] == [done["id"], mapped["id"], first["id"]]

    saved = staged.save_as(done["id"], "Factory 1")
    copy = staged.status(saved)
    assert copy["name"] == "Factory 2" and copy["parent"] is None
    assert copy["results"] == done["results"] and copy["macro"] == done["macro"]
    assert len(copy["revisions"]) == 1 and copy["design"] == saved
    assert staged.rename(first["id"], "Gear module") == "Gear module"
    assert staged.status(done["id"])["name"] == "Gear module"
    assert staged.rename(saved, "gear module") == "gear module (2)"
    resumed = run(parent=saved, stage="routing", until="refinement")
    assert resumed["design"] == saved
    assert resumed["mapSource"] == "blank"

    branch = run(parent=first["id"], stage="map")
    assert branch["name"] == "Gear module" and branch["results"]["map"] == blank()
    assert len(branch["revisions"]) == 4 and len(list(staged.history())) == 2
    assert staged.status(done["id"])["results"] == done["results"]
    config = Workspace(tmp_path).config()
    assert {m["id"] for m in config["macros"]} == {done["id"], resumed["id"]}
    assert config["macroRevisions"][saved]["inputs"] == {"iron-plate": 240}
    doc = json.loads(staged.download(done["id"], "refinement", tech))
    imported = staged.status(staged.upload(doc, tech, products))
    assert imported["name"] == "Gear module (3)" and imported["mapSource"] == "blank"
    assert len(list(staged.history())) == 3


def test_existing_chains_are_grouped_by_parent_without_rewriting_files(tmp_path, monkeypatch):
    monkeypatch.setattr(staged, "DESIGNS", tmp_path)
    for i, parent in enumerate((None, 0, None, 1)):
        folder = tmp_path / f"{i:032x}"
        folder.mkdir()
        staged.save(
            folder / "meta.json",
            dict(
                id=folder.name,
                parent=f"{parent:032x}" if parent is not None else None,
                name="Nauvis factory",
                time=i,
                stage="map",
                state="complete",
                settings=dict(map=dict(seed=78), planning=dict(targets={"steel-plate": 120})),
            ),
        )
    a, b = staged.history()
    assert a["name"] == "Factory 1" and a["revisionCount"] == 3 and a["id"] == f"{3:032x}"
    assert b["name"] == "Factory 2" and b["revisionCount"] == 1
    assert staged.unique_name(None, (a["name"], b["name"])) == "Factory 3"
    for path in tmp_path.glob("*/meta.json"):
        assert staged.read(path)["name"] == "Nauvis factory"


def test_reject_nonempty_blank_map():
    with pytest.raises(ValueError, match="blank map"):
        staged.valid_map(dict(blank(), water=[[2, 0]]))


def test_extra_macro_outputs_follow_the_plan_and_survive_import(tmp_path, monkeypatch, libraries):
    tech = libraries["space-age"]
    products = catalog(tech)
    monkeypatch.setattr(staged, "DESIGNS", tmp_path)

    def run(**order):
        key = staged.create(order, products)
        staged.run(staged.directory(key), None)
        status = staged.status(key)
        assert status["state"] == "complete", status.get("message")
        return status

    gears = {"iron-gear-wheel": 120}
    module = run(
        stage="map",
        until="refinement",
        settings=dict(
            map=dict(terrain=blank()),
            planning=dict(targets=gears, inputs={"iron-plate": None}),
            placement=dict(iterations=1000),
        ),
    )
    position = dict(id=module["id"], x=-75, y=-10)
    live = Workspace(tmp_path).estimate(
        (), (("iron-plate", None),), ((module["id"], -75, -10, ()),)
    )
    assert live["macroOutputs"] == live["targets"] == gears
    assert live["inputs"] == {"iron-plate": 240}
    requested = {"copper-cable": 60}
    parent = run(
        stage="map",
        until="planning",
        settings=dict(
            map=dict(terrain=blank()),
            planning=dict(
                targets=requested,
                inputs={"iron-plate": None, "copper-plate": None},
                macros=[position],
            ),
        ),
    )
    assert parent["settings"]["planning"]["targets"] == requested
    assert parent["results"]["planning"]["targets"] == requested | gears
    saved = run(parent=parent["id"], stage="synthesis")
    assert saved["macroOutputs"] == gears
    assert next(staged.history())["targets"] == requested | gears
    doc = json.loads(staged.download(saved["id"], "synthesis", tech))
    restored = staged.status(staged.upload(doc, tech, products))
    assert restored["macroOutputs"] == gears
    assert restored["settings"]["planning"]["targets"] == requested
    assert restored["revisions"][0]["targets"] == requested | gears
    staged.create(
        dict(
            parent=restored["id"],
            stage="floorplan",
            settings=dict(floorplan=dict(pins={"iron-gear-wheel": [50, 12]})),
        ),
        products,
    )
    doc["results"]["planning"]["macroOutputs"]["iron-gear-wheel"] = 119
    with pytest.raises(ValueError, match="Output requirements"):
        staged.upload(doc, tech, products)
    consumed = run(
        parent=saved["id"],
        stage="planning",
        settings=dict(planning=dict(targets={"automation-science-pack": 60})),
    )
    assert consumed["macroOutputs"] == {"iron-gear-wheel": 60}
    assert consumed["results"]["planning"]["targets"] == {
        "automation-science-pack": 60,
        "iron-gear-wheel": 60,
    }
    assert consumed["results"]["planning"]["macros"][0]["rates"] == gears
    rates = {"transport-belt": 25, "iron-gear-wheel": 15}
    partial = run(
        parent=saved["id"],
        stage="planning",
        settings=dict(planning=dict(targets=rates, inputs={"iron-plate": None})),
    )
    # 12.5 gears go into belts, 15 are requested, 92.5 are additional exports.
    assert partial["macroOutputs"] == {"iron-gear-wheel": 92.5}
    assert partial["revisions"][0]["targets"] == {"transport-belt": 25, "iron-gear-wheel": 107.5}
    check = json.loads(staged.download(partial["id"], "planning", tech))
    loaded = staged.status(staged.upload(check, tech, products))
    assert loaded["revisions"][0]["targets"] == partial["revisions"][0]["targets"]
    assert loaded["settings"]["planning"]["targets"] == rates
    removed = run(
        parent=saved["id"],
        stage="planning",
        settings=dict(planning=dict(macros=[], inputs={"copper-plate": None})),
    )
    assert removed["results"]["planning"]["targets"] == requested
    assert removed["macroOutputs"] == {}
