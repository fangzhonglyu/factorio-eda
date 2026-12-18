"""Actual splitter orientation, endpoints and routing for mixed macro loads."""

from collections import Counter
from math import floor

import pytest

from factorio_eda.nauvis.belts.audit import trace
from factorio_eda.nauvis.belts.routes import SPLIT
from factorio_eda.nauvis.blueprint import export_blueprint
from factorio_eda.nauvis.checkpoint import restore
from factorio_eda.visualization import staged
from factorio_eda.visualization.design import catalog


@pytest.fixture
def build(tmp_path, monkeypatch, libraries):
    tech = libraries["space-age"]
    products = catalog(tech)
    monkeypatch.setattr(staged, "DESIGNS", tmp_path)
    terrain = dict(
        seed=1, radius=384, peaceful=True, blank=True, resources={}, water=[], cliffs=[], nests=[]
    )

    def run(targets, inputs, macros=(), snap=True, generation=False, pins=None):
        job = dict(
            stage="map",
            until="refinement",
            settings=dict(
                map=dict(terrain=terrain),
                planning=dict(targets=targets, inputs=inputs, macros=list(macros)),
                floorplan=dict(snap=snap, pins=pins or {}),
                placement=dict(iterations=1000, gap=3),
                refinement=dict(generation=generation),
            ),
        )
        key = staged.create(job, products)
        folder = staged.directory(key)
        staged.run(folder, None)
        result = staged.status(key)
        assert result["state"] == "complete", result.get("message")
        record = staged.stage_data(folder, "refinement", True)[0]
        f = restore(record, tech, terrain)
        trace(f)
        export_blueprint(f, "Splitter audit")
        return key, f

    return run


@pytest.mark.parametrize("science,requested", [(40, 0), (40, 35), (80, 0), (0, 100)])
def test_macro_surplus_and_supplement_share_a_physical_splitter(build, science, requested):
    item = "iron-gear-wheel"
    inputs = {"iron-plate": None}
    child, _ = build({item: 60}, inputs)
    targets = {}
    if science:
        targets["automation-science-pack"] = science
        inputs["copper-plate"] = None
    if requested:
        targets[item] = requested
    _, f = build(targets, inputs, [dict(id=child, x=-55, y=-35)])
    deficit = max(0, science + requested - 60)
    exported = max(60 - science, requested)
    assert f.targets.get(item, 0) == exported
    assert f.inputs.get(item, 0) == deficit
    assert (item in f.inlets) == bool(deficit)
    assert (item in f.outlets) == bool(exported)
    (splitter,) = [e for e in f.entities if e["name"] == SPLIT and e["item"] == item]
    x, y = floor(splitter["x"]), floor(splitter["y"])
    assert splitter["direction"] == 4
    primary = f.macros[0]["outlets"][item][1]
    side = "left" if primary == y - 1 else "right"
    other = y if primary == y - 1 else y - 1
    assert splitter.get("input_priority") == (side if deficit else None)
    assert splitter.get("output_priority") == (side if exported and science else None)
    for net in f.nets:
        if net.item != item:
            continue
        source, dst, _ = f.branches[net]
        if dst.startswith("merge/"):
            assert net.end[:2] == (x - 1, other)
            assert f.banks[source].consumers[dst] == deficit
        elif dst == "sink":
            assert net.start[:2] == (x + 1, other if science else primary)
            assert net.end[:2] == f.outlets[item]
            assert f.banks[source].consumers[dst] == exported
        else:
            assert net.start[:2] == (x + 1, primary)
            assert f.banks[source].consumers[dst] == science


@pytest.mark.parametrize("science", [40, 110])
def test_reusing_a_macro_with_a_supplement_does_not_feed_itself(build, science):
    item = "iron-gear-wheel"
    inputs = {"iron-plate": None}
    child, _ = build({item: 60}, inputs)
    parent, _ = build({item: 90}, inputs, [dict(id=child, x=-55, y=-35)])
    _, f = build(
        {"automation-science-pack": science},
        inputs | {"copper-plate": None},
        [dict(id=parent, x=-130, y=-45)],
    )
    assert f.inputs[item] == 30 + max(0, science - 90)
    assert f.targets.get(item, 0) == max(0, 90 - science)
    # The inner factory itself needs 30 imported gears to deliver 90.
    # The nested input must never be routed back from the outer splitter.
    contact = "macro/0/" + item
    assert f.banks["input/" + item].consumers[contact] == 30
    assert contact not in f.banks["fixed/" + item].consumers


def test_multiple_rows_share_the_priority_lane_before_spilling_to_the_output(build):
    inputs = {"iron-plate": None}
    item = "iron-gear-wheel"
    child, _ = build({item: 60}, inputs)
    _, f = build(
        {"automation-science-pack": 12, "transport-belt": 20},
        inputs | {"copper-plate": None},
        [dict(id=child, x=-55, y=-35)],
        snap=False,
    )
    taps = {dst: pos for net, (_, dst, pos) in f.branches.items() if net.item == item}
    assert taps["sink"] == 0
    assert sorted(taps.values()) == [0, 1, 2]
    assert f.targets[item] == 38
    controls = [e["quota"] for e in f.entities if e.get("item") == item and "quota" in e]
    assert sorted(controls) == [10, 12]


def test_reopen_recessed_output_and_rehouse_inherited_generation(build):
    item = "iron-gear-wheel"
    inputs = {"iron-plate": None}
    child, _ = build({item: 60}, inputs)
    parent, module = build({}, inputs, [dict(id=child, x=55, y=-10)], generation=True)
    assert module.outlets[item][0] < module.macros[0]["outlets"][item][0]
    _, f = build(
        {"automation-science-pack": 10},
        inputs | {"copper-plate": None},
        [dict(id=parent, x=-180, y=-45)],
    )
    assert f.targets[item] == 50
    inherited = Counter(e["name"] for e in module.entities)
    installed = Counter(e["name"] for e in f.entities)
    assert installed["solar-panel"] == inherited["solar-panel"] > 0
    assert installed["accumulator"] == inherited["accumulator"] > 0
    assert any(e["name"] == "solar-panel" and not e.get("macro") for e in f.entities)


@pytest.mark.parametrize("snap", [False, True])
def test_crowded_macro_outlets_can_route_to_a_remote_splitter(build, snap):
    gear = "iron-gear-wheel"
    products = {"copper-cable": 60, gear: 60, "iron-stick": 60}
    pins = {k: [40, i] for i, k in enumerate(products)}
    inputs = {"iron-plate": None, "copper-plate": None}
    child, _ = build(products, inputs, pins=pins)
    _, f = build(
        {"automation-science-pack": 10}, inputs, [dict(id=child, x=-140, y=-30)], snap=snap
    )
    assert f.targets[gear] == 50
    assert any(
        src.startswith("feed/") and dst.startswith("splitter/")
        for src, dst, _ in f.branches.values()
    )
