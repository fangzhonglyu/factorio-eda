"""Factory assignments from planning survive synthesis, refinement and blueprint export."""

import base64
import json
import zlib
from collections import Counter

import pytest

from factorio_eda.nauvis import checkpoint, policy
from factorio_eda.nauvis.plan import Factory
from factorio_eda.optimization import module_bill
from factorio_eda.visualization import staged, studio
from factorio_eda.visualization.design import catalog


def blank(surface="nauvis"):
    return dict(
        seed=17,
        blank=True,
        radius=128,
        surface=surface,
        resources={},
        water=[],
        nests=[],
        cliffs=[],
        peaceful=True,
    )


def test_template_fills_only_compatible_slots_and_explicit_empty_wins(libraries):
    tech = libraries["space-age"]
    factory = Factory(tech, blank(), 60, targets={"transport-belt": 120})
    data = policy.synthesize(
        factory,
        dict(
            assembler=2,
            template=["productivity-module-2", "speed-module", "efficiency-module"],
            overrides={"iron-gear-wheel": {"building": "assembling-machine-3", "modules": []}},
        ),
    )
    records = {r["recipe"]: r for r in data["recipes"]}
    assert records["iron-gear-wheel"]["building"] == "assembling-machine-3"
    assert records["iron-gear-wheel"]["modules"] == {}
    assert records["transport-belt"]["building"] == "assembling-machine-2"
    assert records["transport-belt"]["loadout"] == ["speed-module", "efficiency-module"]
    assert records["iron-plate"]["loadout"] == ["productivity-module-2", "speed-module"]
    resumed = checkpoint.restore(json.loads(json.dumps(checkpoint.dump(factory))), tech, blank())
    assert (
        module_bill(
            e for b in resumed.banks.values() if b.n for e in policy.realize_row(resumed, b)
        )
        == data["modules"]
    )


@pytest.mark.parametrize(
    "rule, message",
    [
        (dict(building="oil-refinery"), "cannot make"),
        (dict(building="assembling-machine-1", modules=["speed-module"]), "only 0"),
        (dict(modules=["productivity-module"]), "incompatible"),
        (dict(modules=["speed-module-3"]), "locked"),
        (dict(modules=["iron-plate"]), "speed, productivity or efficiency"),
    ],
)
def test_invalid_per_recipe_equipment(libraries, rule, message):
    factory = Factory(libraries["space-age"], blank(), 60, targets={"transport-belt": 120})
    with pytest.raises(ValueError, match=message):
        policy.synthesize(
            factory, dict(locked=["speed-module-3"], overrides={"transport-belt": rule})
        )


@pytest.mark.parametrize("surface", ["nauvis", "vulcanus"])
def test_studio_factory_settings_reach_blueprint(libraries, tmp_path, monkeypatch, surface):
    monkeypatch.setattr(staged, "DESIGNS", tmp_path)
    tech = libraries["space-age"]
    products = catalog(tech)
    vulcanus = surface == "vulcanus"
    target = "metallurgic-science-pack" if vulcanus else "iron-gear-wheel"
    recipe = "tungsten-carbide" if vulcanus else target
    loadout = ["speed-module-2", "efficiency-module"]
    choices = {recipe: dict(building="assembling-machine-2", modules=loadout)}
    if vulcanus:
        choices[target] = dict(modules=["productivity-module-3"])
    first = staged.create(
        dict(
            stage="map",
            until="planning",
            settings=dict(
                map=dict(surface=surface, terrain=blank(surface)),
                planning=dict(
                    targets={target: 120}, inputs={} if vulcanus else {"iron-plate": None}
                ),
                synthesis=dict(overrides=choices),
                placement=dict(iterations=1000),
                refinement=dict(downgrade=True),
            ),
        ),
        products,
        tech=tech,
    )
    staged.run(staged.directory(first), None)
    k = staged.create(dict(parent=first, stage="synthesis", until="export"), products, tech=tech)
    folder = staged.directory(k)
    staged.run(folder, None)
    saved = staged.status(k)
    assert saved["state"] == "complete", saved.get("message")
    assert saved["settings"]["synthesis"]["overrides"] == choices
    data = saved["results"]["synthesis"]
    assignment = next(r for r in data["recipes"] if r["recipe"] == recipe)
    assert assignment["loadout"] == loadout
    assert assignment["modules"] == {k: assignment["count"] for k in loadout}
    if vulcanus:
        assert data["flow"]["demand"]["lava"] < saved["results"]["planning"]["demand"]["lava"]
    code = (folder / "blueprint.txt").read_text()
    blueprint = json.loads(zlib.decompress(base64.b64decode(code[1:])))["blueprint"]
    machines = [e for e in blueprint["entities"] if e.get("recipe") == recipe]
    assert len(machines) == assignment["count"] > 0
    for e in machines:
        assert e["name"] == "assembling-machine-2"
        assert Counter(m["id"]["name"] for m in e["items"]) == Counter(loadout)


def test_studio_includes_equipment_editor(libraries):
    rendered = studio.workspace_page({})
    assert b"equipmentUI.flow(node)" in rendered
    assert b"Apply to all" in rendered
    assert b"/*synthesis.js*/" not in rendered
    assert b"/*synthesis.css*/" not in rendered
    choices = policy.catalog(libraries["space-age"])["equipment"]
    assert choices["slots"]["assembling-machine-3"] == 4
    assert "assembling-machine-1" not in choices["assemblers"]["nauvis"]["processing-unit"]
    assert "efficiency-module-3" in choices["modules"]
