"""Studio floorplan and placement controls use the same durable stage data."""

from copy import deepcopy

import pytest

from factorio_eda.nauvis import stages
from factorio_eda.nauvis.checkpoint import dump
from factorio_eda.visualization.staged import validate


def assert_edges(result):
    report = result.get("extraction", result)
    box = report["interfaceBounds"]
    if "regions" in result:
        core = result["regions"]["core"]
        assert {k: core[k] for k in box} == box
    for pins, fixed, edge in (
        ("inputPins", "fixedInputs", box["x"] - 1),
        ("pins", "fixedOutputs", box["x"] + box["width"]),
    ):
        for key, (x, y) in report[pins].items():
            if key not in report[fixed]:
                assert x == edge
                assert box["y"] <= y < box["y"] + box["height"]


def compile_placement(tech, targets, *, inputs=None, center=(0, -10), reduce=False):
    terrain = dict(
        radius=96,
        water=[[x, 80] for x in range(5, 90)],
        cliffs=[],
        nests=[],
        resources={
            "crude-oil": [[70, 30, 600000], [70, 50, 600000], [-60, 80, 500000]],
            "iron-ore": [[x, y, 300] for x in range(10, 55) for y in range(20, 51)],
        },
    )
    events = []

    def send(kind, data):
        if kind == "substage":
            events.append((data["id"], data["state"]))

    _, f = stages.plan(tech, targets, terrain, send, inputs=inputs)
    stages.synthesis(f, {}, send)
    floor = stages.floorplan(f, dict(width=50, height=44, center=center, snap=True), send)
    assert events == [
        (key, state) for key in ("bounds", "discovery", "pins") for state in ("running", "complete")
    ]
    options = dict(stages.DEFAULT_SETTINGS["placement"], iterations=1000, reduceCongestion=reduce)
    placed, records = stages.physical("placement", options, [dump(f)], tech, terrain, send)
    assert_edges(floor)
    assert_edges(placed)
    return floor, placed, records[0]


@pytest.mark.parametrize("center", [(0, -10), (31, 4)])
def test_pin_centers_actual_machine_even_with_slack_and_distant_ports(libraries, center):
    floor, placed, record = compile_placement(
        libraries["space-age"],
        {"iron-gear-wheel": 120},
        inputs={"iron-plate": None},
        center=center,
    )
    x, y = center
    assert floor["pins"]["iron-gear-wheel"] == [x + 25, y]
    assert floor["inputPins"]["iron-plate"] == [x - 26, y]
    core = placed["regions"]["core"]
    assert placed["extraction"]["pins"]["iron-gear-wheel"][0] == core["x"] + core["width"]
    assert placed["extraction"]["inputPins"]["iron-plate"][0] == core["x"] - 1
    assert (core["x"] + core["width"] // 2, core["y"] + core["height"] // 2) == center
    (machine,) = [e for e in record["entities"] if e.get("recipe")]
    assert (machine["x"], machine["y"]) == (x + 0.5, y + 0.5)
    assert "feedback" not in placed["estimate"]


def test_extract_pumpjacks_before_binding_actual_wells_and_product_drains(libraries):
    floor, placed, _ = compile_placement(libraries["space-age"], {"heavy-oil": 100})
    assert set(floor["pins"]) == {"heavy-oil", "petroleum-gas"}
    assert len({y for x, y in floor["pins"].values() if x == 25}) == 2
    candidates = {(x, y) for x, y, _ in floor["oil"]["wells"]}
    assert len(candidates) == 3
    installed = [s for s in placed["trace"]["resources"] if s["key"] == "crude-oil"]
    assert all((s["x"], s["y"]) in candidates for s in installed)
    assert sum(s["capacity"] for s in installed) >= floor["oil"]["required"]


@pytest.mark.parametrize("legacy", [False, True])
def test_snapped_imports_leave_room_for_both_fluid_headers(libraries, legacy):
    tech = libraries["space-age"]
    terrain = dict(radius=96, resources={}, water=[], cliffs=[], nests=[])
    targets = {"assembling-machine-3": 10, "electric-engine-unit": 60, "battery": 60}
    inputs = dict.fromkeys(
        (
            "assembling-machine-2",
            "speed-module",
            "engine-unit",
            "lubricant",
            "electronic-circuit",
            "sulfuric-acid",
            "iron-plate",
            "copper-plate",
        )
    )

    def send(*args):
        pass

    _, f = stages.plan(tech, targets, terrain, send, inputs=inputs)
    stages.synthesis(f, {}, send)
    floor = stages.floorplan(f, dict(snap=True), send)
    assert_edges(floor)
    west = floor["bounds"]["x"]
    assert floor["wet"] and "advanced-oil-processing" not in f.cycles
    assert all(x < west - 4 for x, _ in floor["inputPins"].values())
    if legacy:
        # Old checkpoints marked these rows as dry. On resume the lubricant
        # approach could then take the sulfuric-acid header's tile.
        floor["wet"] = False
        f.inlets = {key: (west - 1, y) for key, (_, y) in f.inlets.items()}
        floor["inputPins"] = {key: list(p) for key, p in f.inlets.items()}
    options = dict(stages.DEFAULT_SETTINGS["placement"], gap=3, reduceCongestion=True)
    placed, records = stages.physical("placement", options, [dump(f)], tech, terrain, send)
    assert_edges(placed)
    assert placed["extraction"]["wet"]
    assert all(x < west - 4 for x, _ in records[0]["inlets"].values())
    for stage in ("routing", "refinement"):
        result, records = stages.physical(
            stage, stages.DEFAULT_SETTINGS[stage], records, tech, terrain, send
        )
        assert_edges(result)
        assert result["extraction"]["interfaceBounds"] == placed["extraction"]["interfaceBounds"]
    assert {e["fluid"] for e in records[0]["entities"] if e.get("inlet") and "fluid" in e} == {
        "lubricant",
        "sulfuric-acid",
    }


def test_snap_slides_obstructed_output_without_displacing_pinned_row(libraries):
    def send(*args):
        pass

    terrain = dict(
        radius=96,
        water=[[63, -30]],
        cliffs=[],
        nests=[],
        resources={"iron-ore": [[x, y, 300] for x in range(10, 55) for y in range(20, 51)]},
    )
    _, f = stages.plan(libraries["space-age"], {"iron-plate": 60}, terrain, send)
    stages.synthesis(f, {}, send)
    settings = dict(stages.DEFAULT_SETTINGS["floorplan"], center=[60, -30], snap=True)
    floor = stages.floorplan(f, settings, send)
    assert floor["center"] == [60, -30]
    assert floor["pins"]["iron-plate"] == [62, -31]
    stages.place(f, dict(stages.DEFAULT_SETTINGS["placement"], iterations=1000), send)
    furnace = next(e for e in f.entities if e.get("recipe") == "iron-plate")
    assert (furnace["x"], furnace["y"]) == (60.5, -29.5)


def test_repacking_preserves_interfaces_and_never_worsens_pressure(libraries):
    floor, placed, record = compile_placement(
        libraries["space-age"],
        {"automation-science-pack": 120, "logistic-science-pack": 90},
        inputs={"iron-plate": None, "copper-plate": None},
        reduce=True,
    )
    estimate = placed["estimate"]
    feedback = estimate["feedback"]
    assert feedback["regions"] > 0
    assert len(floor["inputPins"]) == 3
    assert {k: list(xy) for k, xy in record["inlets"].items()} == placed["extraction"]["inputPins"]
    assert {k: list(xy) for k, xy in record["outlets"].items()} == placed["extraction"]["pins"]
    assert all(estimate[k] <= v for k, v in feedback["before"].items())
    assert feedback["accepted"] == any(estimate[k] < v for k, v in feedback["before"].items())


@pytest.mark.parametrize("stage,key", [("placement", "reduceCongestion"), ("floorplan", "snap")])
def test_repacking_and_snap_require_boolean(stage, key):
    settings = deepcopy(stages.DEFAULT_SETTINGS)
    settings[stage][key] = "false"
    with pytest.raises(ValueError, match="Choose whether"):
        validate(settings, settings["planning"]["targets"], stage)


def test_move_pins_without_repacking(tmp_path, monkeypatch, libraries):
    from factorio_eda.visualization import staged
    from factorio_eda.visualization.design import catalog

    monkeypatch.setattr(staged, "DESIGNS", tmp_path)
    products = catalog(libraries["space-age"])

    def run(**request):
        key = staged.create(request, products)
        folder = staged.directory(key)
        staged.run(folder, None)
        state = staged.status(key)
        assert state["state"] == "complete", state.get("message")
        return state

    original = run(
        stage="map",
        until="refinement",
        settings=dict(
            map=dict(
                terrain=dict(
                    seed=72, radius=96, peaceful=True, resources={}, water=[], cliffs=[], nests=[]
                )
            ),
            planning=dict(
                targets={"iron-gear-wheel": 60}, inputs={"iron-plate": None}, center=[0, 0]
            ),
            floorplan=dict(snap=True),
            placement=dict(iterations=1500, reduceCongestion=True),
        ),
    )
    inputs = {"iron-plate": [-10, 2]}
    outputs = {"iron-gear-wheel": [12, 1]}
    fixed = run(
        stage="floorplan",
        parent=original["id"],
        settings={"floorplan": dict(pins=outputs, inputPins=inputs)},
    )
    frozen = run(stage="placement", until="refinement", parent=fixed["id"])
    source = staged.stage_data(staged.directory(original["id"]), "placement", True)[0]
    result = staged.stage_data(staged.directory(frozen["id"]), "placement", True)[0]
    assert source["sites"] == result["sites"]
    assert result["outlets"] == outputs and result["inlets"] == inputs
    assert result["generation"]["annealing"][-1]["reason"] == "fixed"
    assert frozen["results"]["refinement"]["trace"]["sinks"][0]["x"] == 12
    assert frozen["settings"]["floorplan"]["snap"]
    assert frozen["settings"]["floorplan"]["pins"] == outputs

    snapped = run(
        stage="floorplan",
        until="refinement",
        parent=frozen["id"],
        settings={"floorplan": dict(pins={}, inputPins={}, snap=True)},
        resnap=True,
    )
    for stage in ("floorplan", "placement", "routing", "refinement"):
        current = snapped["results"][stage]
        assert_edges(current)
        assert (
            current.get("extraction", current)["interfaceBounds"]
            == (original["results"]["placement"]["extraction"]["interfaceBounds"])
        )
    assert (
        staged.stage_data(staged.directory(snapped["id"]), "placement", True)[0]["sites"]
        == source["sites"]
    )
