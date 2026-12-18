"""A saved three-output cell with both pipe and belt contacts."""

import json

import pytest

from factorio_eda.nauvis.belts.audit import trace
from factorio_eda.nauvis.belts.outlets import _join, _taps
from factorio_eda.nauvis.checkpoint import restore
from factorio_eda.nauvis.interfaces import compose
from factorio_eda.nauvis.plan import Factory
from factorio_eda.visualization import staged
from factorio_eda.visualization.design import catalog


@pytest.mark.parametrize("snap", [False, True])
def test_blank_factory_with_shared_ports_and_fluid_imports(tmp_path, monkeypatch, libraries, snap):
    tech = libraries["space-age"]
    products = catalog(tech)
    monkeypatch.setattr(staged, "DESIGNS", tmp_path)
    blank = dict(
        seed=1, radius=384, peaceful=True, blank=True, resources={}, water=[], cliffs=[], nests=[]
    )
    supplies = dict.fromkeys(
        [
            "assembling-machine-2",
            "speed-module",
            "engine-unit",
            "lubricant",
            "electronic-circuit",
            "sulfuric-acid",
            "iron-plate",
            "copper-plate",
        ]
    )
    outputs = {"assembling-machine-3": 10, "electric-engine-unit": 60, "battery": 60}

    def compile_design(targets, inputs, modules, snap=False):
        order = dict(
            stage="map",
            until="refinement",
            settings=dict(
                map=dict(terrain=blank),
                planning=dict(targets=targets, inputs=inputs, macros=modules),
                floorplan=dict(snap=snap),
                placement=dict(iterations=1000, gap=3),
            ),
        )
        key = staged.create(order, products)
        staged.run(staged.directory(key), None)
        result = staged.status(key)
        assert result["state"] == "complete", result.get("message")
        return result

    child = compile_design(outputs, supplies, [])
    spec = child["macro"]
    assert spec["outputs"] == outputs
    assert set(spec["inlets"]) == set(supplies)
    assert set(spec["outlets"]) == set(outputs)
    # A pre-upgrade blank design has the hardware and no macro metadata.
    meta = staged.directory(child["id"]) / "meta.json"
    staged.save(meta, dict(staged.read(meta), macro=None))
    (prior,) = staged.history()
    assert prior["macroVersions"][0]["outputs"] == outputs
    assert staged.read(meta)["macro"] is None
    document = json.loads(staged.download(child["id"], "refinement", tech))
    imported = staged.upload(document, tech, products)
    placement = dict(id=imported, x=-55, y=-35)
    parent = compile_design(
        {"flying-robot-frame": 10}, supplies | {"steel-plate": None}, [placement], snap=snap
    )
    if snap:
        for stage in ("floorplan", "placement", "routing", "refinement"):
            result = parent["results"][stage]
            report = result.get("extraction", result)
            box = report["interfaceBounds"]
            # The single flying-robot-frame row is shorter than this bundle.
            # Even the provisional pass must fit all nine contacts in one column.
            assert len(report["inputPins"]) == 9
            assert {x for x, _ in report["inputPins"].values()} == {box["x"] - 1}
            assert all(
                box["y"] <= y < box["y"] + box["height"] for _, y in report["inputPins"].values()
            )
    planned = parent["results"]["planning"]
    assert planned["macros"][0]["rates"] == outputs
    assert not planned["demand"] and not planned["byproducts"]
    assert planned["inputs"]["sulfuric-acid"] == 1200
    assert planned["inputs"]["lubricant"] == 900
    state = staged.stage_data(staged.directory(parent["id"]), "refinement", True)[0]
    f = restore(state, tech, blank)
    surplus = {"assembling-machine-3": 10, "electric-engine-unit": 50, "battery": 40}
    assert f.targets == {"flying-robot-frame": 10, **surplus}
    assert f.macro_outputs == planned["macroOutputs"] == surplus
    assert {p["name"] for p in f.sinks} == f.targets.keys()
    assert any(n.item == "assembling-machine-3" and f.branches[n][1] == "sink" for n in f.nets)
    assert not f.fluid_outputs
    assert trace(f)["recipes"] == 4
    assert {n.item for n in f.nets if f.branches[n][1] == "flying-robot-frame/0"} == {
        "battery",
        "electric-engine-unit",
        "steel-plate",
        "electronic-circuit",
    }
    assert {e["fluid"] for e in f.entities if e.get("macro_inlet") and e.get("fluid")} == {
        "lubricant",
        "sulfuric-acid",
    }
    assert (
        len([e for e in f.entities if e.get("macro")])
        == child["results"]["refinement"]["stats"]["entities"]
    )
    # A direct export of one selected outlet needs no movable production rows.
    chosen = dict(placement, outputs=["battery"])
    direct = compile_design({"battery": 60}, supplies, [chosen])
    assert direct["results"]["refinement"]["stats"]["blocks"] == 0
    assert set(direct["results"]["planning"]["macros"][0]["rates"]) == {"battery"}
    # Even an entirely unused module is a real run at its declared capacity.
    standalone = compile_design({}, supplies, [placement], snap=snap)
    assert standalone["results"]["refinement"]["stats"]["blocks"] == 0
    assert standalone["results"]["planning"]["targets"] == outputs
    assert standalone["results"]["planning"]["inputs"] == spec["inputs"]
    record = staged.stage_data(staged.directory(standalone["id"]), "refinement", True)[0]
    factory = restore(record, tech, blank)
    assert factory.macro_outputs == standalone["macroOutputs"] == outputs
    assert {p["name"] for p in factory.sinks} == set(outputs)
    assert set(factory.outlets) == set(outputs)
    assert trace(factory)["recipes"] == 3
    with pytest.raises(ValueError, match="distinct item outputs"):
        staged.macros([dict(placement, outputs=["not-an-output"])])
    supplemented, _ = staged.plan(
        tech,
        {"battery": 61},
        blank,
        lambda *_: None,
        inputs=supplies,
        macros=staged.macros([chosen]),
    )
    assert supplemented["macroShortfalls"] == {"battery": 1}
    assert supplemented["inputs"]["battery"] == 1
    assert supplemented["targets"] == {"battery": 61}


@pytest.mark.parametrize("indirect", [False, True])
def test_chained_macros_export_only_the_remainder(libraries, indirect):
    tech = libraries["space-age"]
    blank = dict(radius=384, resources={}, water=[], cliffs=[], nests=[])

    def module(x, item, rate, inputs):
        return dict(
            x=x,
            y=0,
            width=10,
            height=10,
            inputs=inputs,
            inlets={k: (x, i) for i, k in enumerate(inputs)},
            outputs={item: rate},
            outlets={item: (x + 9, 0)},
        )

    if indirect:
        source = module(-90, "iron-plate", 240, {"iron-ore": 240})
        supply = "iron-ore"
    else:
        source = module(-90, "iron-gear-wheel", 120, {"iron-plate": 240})
        supply = "iron-plate"
    pack = module(-60, "automation-science-pack", 60, {"iron-gear-wheel": 60, "copper-plate": 60})
    targets = {"copper-cable": 120}
    f = compose(tech, blank, targets, {supply: None, "copper-plate": None}, [source, pack], None)
    assert f.macro_outputs == {
        "automation-science-pack": 60,
        source["product"]: source["capacity"] / 2,
    }
    assert f.targets == {"copper-cable": 120, **f.macro_outputs}
    assert targets == {"copper-cable": 120}
    assert f.inputs == {supply: 240, "copper-plate": 120}
    assert source["rate"] == source["capacity"]


def test_pipe_cannot_surface_under_a_macro_inlet(libraries):
    blank = dict(radius=384, resources={}, water=[], cliffs=[], nests=[])
    f = Factory(libraries["space-age"], blank, 60, targets={"battery": 60})
    # The shortest buried route from the east used to overshoot the inlet,
    # then double back into the space needed for its own underground mouth.
    f.blocked.update((x, y) for x in range(1, 4) for y in range(-2, 3))
    f.place("pipe", 5, 0, fluid="sulfuric-acid")
    _join(f, "sulfuric-acid", (0, 0), *_taps(f, "sulfuric-acid"))
    assert (0, 0) in _taps(f, "sulfuric-acid")[0]
