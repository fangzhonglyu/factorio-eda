"""Exercise saved design playback and the studio's opt-in engine test."""

import json
import os
from copy import deepcopy
from pathlib import Path

import pytest

from factorio_eda.nauvis.stages import DEFAULT_SETTINGS
from factorio_eda.nauvis.view import summary
from factorio_eda.visualization import staged, studio
from factorio_eda.visualization.design import catalog


@pytest.mark.parametrize(
    "stage, option",
    [("refinement", k) for k in ("cleanup", "downgrade", "generation", "aesthetic")]
    + [("export", "verify")],
)
def test_advanced_options_are_boolean(stage, option):
    settings = deepcopy(DEFAULT_SETTINGS)
    settings[stage][option] = "false"
    with pytest.raises(ValueError, match="option|test in Factorio"):
        staged.validate(settings, settings["planning"]["targets"], "export")


def test_check_each_requested_output_each_minute():
    plan = dict(
        seed=78,
        rate=None,
        entities=[],
        cycles={},
        targets={"iron-plate": 60, "water": 90},
        sinks=[
            dict(name="iron-plate"),
            dict(name="water", kind="fluid", rate=120),
            dict(name="light-oil", kind="fluid", rate=150, byproduct=True),
        ],
    )
    records = [
        dict(second=second, totals=[60, 89.999, 0], robots=0, cells=0, uncovered=0)
        for second in range(30, 721, 30)
    ]
    assert summary(plan, records)["passed"]
    records[-3]["totals"][0] -= 1
    records[-1]["totals"][0] += 1
    report = summary(plan, records)
    assert not report["passed"]
    assert report["outputs"][0] == dict(
        name="iron-plate", target=60, counts=[60, 60, 59, 61], passed=False, average=60
    )
    assert report["outputs"][1]["passed"]


def test_replay_and_render_before_export_without_art(tmp_path, monkeypatch, libraries):
    tech = libraries["space-age"]
    monkeypatch.setattr(staged, "DESIGNS", tmp_path)
    monkeypatch.setattr(studio.render, "DATA", tmp_path)
    terrain = dict(seed=71, radius=96, peaceful=True, water=[], cliffs=[], nests=[], resources={})
    order = dict(
        stage="map",
        until="refinement",
        settings=dict(
            map=dict(terrain=terrain),
            planning=dict(targets={"iron-gear-wheel": 60}, inputs={"iron-plate": None}),
            placement=dict(iterations=1000),
            refinement=dict(downgrade=True, generation=True),
        ),
    )
    key = staged.create(order, catalog(tech))
    folder = staged.directory(key)
    staged.run(folder, None)
    state = staged.status(key)
    assert state["state"] == "complete", state.get("message")
    record = staged.read(staged.data_path(folder, "refinement", True))[0]
    data = studio.render_data(key, tech, None, {})
    assert data["files"] == data["art"] == {}
    assert data["wires"] == record["wires"]
    assert data["entities"] == record["entities"]
    assert "solar-panel" in data["sizes"]
    assert "assembling-machine-2" in data["sizes"]
    assert "assembling-machine-3" not in data["sizes"]
    replay = studio.replay_page(key, {})
    for event in ("cleanup", "downgrade", "power"):
        assert f'"kind":"{event}"'.encode() in replay
    assert key.encode() in replay
    assert b"blueprint.txt" not in replay.split(b'"files":', 1)[1].split(b"}", 1)[0]
    workspace = studio.workspace_page({})
    for asset in ("studio.js", "gestures.js", "raster.js", "studio.css"):
        assert f"/*{asset}*/".encode() not in workspace


def test_split_sprites_use_installed_dimensions_and_pixel_shifts(tmp_path):
    def resolve(source):
        return tmp_path / Path(source).name

    for part in ("shadow", "base", "anim"):
        stem = tmp_path / f"assembling-machine-3-{part}.lua"
        stem.write_text("return {width = 100, height = 120, shift = util.by_pixel( 1.0, -16.0)}")
    spec = studio.split_artwork("assembling-machine-3", [], resolve)
    shadow, base, movement = spec["animation"]["layers"]
    assert shadow["draw_as_shadow"] and not base["draw_as_shadow"]
    assert (base["width"], base["height"]) == (100, 120)
    assert movement["shift"] == [1 / 32, -0.5]
    assert movement["scale"] == 0.5
    assert (
        studio.split_artwork("chemical-plant", [dict(name="chemical-plant", direction=4)], resolve)
        is None
    )


def test_planets_use_one_workspace():
    page = studio.workspace_page({})
    assert page.count(b'<nav id="stages"') == 1
    assert b'<select id="planet"' in page
    assert b'<dialog id="vulcanus"' not in page
    assert b"/api/vulcanus/" not in page


def test_worlds_and_chunks_share_the_map_workspace():
    page = studio.workspace_page({})
    assert b"Import a world" in page and b"Generate a map" in page
    assert b"Import a design" in page and b"Blank factory" in page
    assert b'data-action="survey"' not in page
    assert b'id="drop-world"' in page and b"/api/worlds" in page
    assert b'id="explore"' in page and b'id="load-chunks"' in page
    assert b'id="chunk-count" role="status"' in page


def test_foundry_art_uses_recipe_ports_and_first_animation_sheet():
    visual = {
        "name": "input-pipe",
        "north_animation": {"filenames": ["sheet-1.png", "sheet-2.png"]},
    }
    raw = {
        "assembling-machine": {"foundry": {"graphics_set": {"working_visualisations": [visual]}}},
        "recipe": {
            "casting-iron": {"ingredients": [{"type": "fluid"}], "results": [{"type": "item"}]},
            "molten-iron-from-lava": {
                "ingredients": [{"type": "fluid"}],
                "results": [{"type": "fluid"}],
            },
        },
        "logistic-container": {},
    }
    art = {"foundry": {}}
    studio.production_art(raw, [dict(name="foundry", recipe=k) for k in raw["recipe"]], art)
    assert art["foundry"]["connections"] == {
        "casting-iron": [True, False],
        "molten-iron-from-lava": [True, True],
    }
    assert art["foundry"]["input-pipe"]["north"]["filename"] == "sheet-1.png"


@pytest.mark.skipif(
    not os.environ.get("EDA_TEST_ENGINE"), reason="Requires a local Factorio engine"
)
def test_export_with_power_and_external_supply(tmp_path, monkeypatch, libraries):
    tech = libraries["space-age"]
    monkeypatch.setattr(staged, "DESIGNS", tmp_path)
    order = dict(
        stage="map",
        until="export",
        settings=dict(
            map=dict(seed=78),
            planning=dict(targets={"iron-gear-wheel": 120}, inputs={"iron-plate": None}),
            synthesis=dict(beacons="off"),
            floorplan=dict(snap=True),
            placement=dict(iterations=2000, reduceCongestion=True),
            refinement=dict(aesthetic=True, downgrade=True, generation=True),
            export=dict(verify=True),
        ),
    )
    key = staged.create(order, catalog(tech))
    folder = staged.directory(key)
    staged.run(folder, Path(os.environ["EDA_TEST_ENGINE"]).resolve())
    state = staged.status(key)
    assert state["state"] == "complete", state.get("message")
    assert (folder / "blueprint.txt").is_file() and not list(folder.glob("*.zip"))
    plan = staged.read(staged.data_path(folder, "refinement", True))[0]
    assert not plan.get("test_inputs") and not plan.get("power")
    assert any(e["name"] == "solar-panel" for e in plan["entities"])
    report = state["results"]["export"]["verification"]
    assert report["passed"], report
    assert report["inputs"] == {"iron-plate": 240}
    restored = staged.upload(json.loads(staged.download(key, "export", tech)), tech, catalog(tech))
    assert staged.status(restored)["results"]["export"]["verification"] == report


def test_step_previews_stop_at_selected_operation_and_keep_settings(
    tmp_path, monkeypatch, libraries
):
    monkeypatch.setattr(staged, "DESIGNS", tmp_path)
    items = catalog(libraries["space-age"])
    options = dict(
        map=dict(
            terrain=dict(
                seed=1,
                radius=128,
                peaceful=True,
                blank=True,
                resources={},
                water=[],
                cliffs=[],
                nests=[],
            )
        ),
        planning=dict(targets={"iron-gear-wheel": 60}, inputs={"iron-plate": None}),
        synthesis=dict(beacons="off"),
        placement=dict(iterations=2000, reduceCongestion=True),
        floorplan=dict(snap=True),
        refinement=dict(cleanup=True, generation=True),
    )

    def compile(**kwargs):
        key = staged.create(kwargs, items)
        staged.run(staged.directory(key), None)
        state = staged.status(key)
        assert state["state"] in ("complete", "paused"), state.get("message")
        return state

    first = compile(stage="map", until="synthesis", settings=options)
    prior = first
    for step in ("bounds", "discovery"):
        prior = compile(stage="floorplan", previewStep=step, parent=prior["id"])
        assert prior["state"] == "paused" and prior["stage"] == "synthesis"
        assert prior["preview"][-1] == ["substage", {"id": step, "state": "complete"}]
        assert any(k == "window" and data["width"] > 0 for k, data in prior["preview"])
        assert "floorplan" not in prior["results"]
    prior = compile(stage="floorplan", until="routing", parent=prior["id"])
    routing = prior["results"]["routing"]
    for step in ("cleanup", "aesthetic", "downgrade"):
        prior = compile(stage="refinement", previewStep=step, parent=prior["id"])
        assert prior["state"] == "paused" and prior["stage"] == "routing"
        assert prior["results"]["routing"] == routing
        assert prior["preview"][-1] == ["substage", {"id": step, "state": "complete"}]
        assert not any(k == "event" and data.get("kind") == "power" for k, data in prior["preview"])
        assert prior["settings"]["refinement"][step] is True
    result = compile(stage="refinement", parent=prior["id"])
    assert result["settings"]["placement"]["reduceCongestion"]
    assert result["settings"]["synthesis"]["beacons"] == "off"
    assert result["settings"]["floorplan"]["snap"]
    assert all(
        result["settings"]["refinement"][key]
        for key in ("generation", "aesthetic", "downgrade", "cleanup")
    )
    assert result["results"]["refinement"]["refinement"]["power"]["panels"] > 0
    assert len(list(staged.history())) == 1
    with pytest.raises(ValueError, match="substage"):
        staged.create(dict(stage="floorplan", parent=prior["id"], previewStep="downgrade"), items)

    # Explicit skips are saved decisions. They still stop at their own step
    # and do not enable the pass during the final power/validation run.
    for step in ("cleanup", "aesthetic", "downgrade"):
        prior = compile(stage="refinement", parent=prior["id"], previewStep=step, skipStep=True)
        assert prior["preview"][-1] == ["substage", {"id": step, "state": "complete"}]
        assert not prior["settings"]["refinement"][step]
        assert not any(k == "event" and e.get("kind") == "power" for k, e in prior["preview"])
    final = compile(stage="refinement", parent=prior["id"])
    assert not any(final["settings"]["refinement"][k] for k in staged.PREVIEW_STEPS["refinement"])
    assert final["results"]["refinement"]["refinement"]["power"]["panels"] > 0
    with pytest.raises(ValueError, match="optional"):
        staged.create(
            dict(stage="floorplan", parent=prior["id"], previewStep="bounds", skipStep=True), items
        )
