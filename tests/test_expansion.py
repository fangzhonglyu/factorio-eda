"""Recipe catalog, grade-specific sizing and expected single-machine balances."""

import json

import pytest

from factorio_eda.technology.library import Technology
from factorio_eda.visualization.expansion import calculate, catalog


def test_generated_catalog_preserves_all_recipes_and_surface_constraints(libraries):
    tech = libraries["space-age"]
    data = catalog(tech)
    json.dumps(data, allow_nan=False)
    assert data["grades"] == ["normal", "uncommon", "rare", "epic", "legendary"]
    assert data["modules"] == ["quality-module", "quality-module-2", "quality-module-3"]
    assert data["machines"]["electromagnetic-plant"]["slots"] == 5
    assert not data["machines"]["oil-refinery"]["quality"]
    recipes = data["recipes"]
    assert recipes.keys() == tech.recipes.keys()
    assert recipes["iron-gear-wheel-recycling"]["hidden"]
    assert recipes["iron-gear-wheel-recycling"]["products"][0]["amount"] == 0.5
    assert not recipes["kovarex-enrichment-process"]["quality"]
    assert not recipes["casting-iron"]["gradedInputs"]
    assert recipes["metallic-asteroid-crushing"]["machines"]["nauvis"] == []
    assert recipes["metallic-asteroid-crushing"]["machines"]["space-platform"] == ["crusher"]
    assert recipes["recycler"]["conditions"][0]["property"] == "magnetic-field"
    assert not recipes["recycler"]["machines"]["nauvis"]
    assert "assembling-machine-3" in recipes["recycler"]["machines"]["fulgora"]
    for name, recipe in recipes.items():
        surface, machines = next((s, m) for s, m in recipe["machines"].items() if m)
        product = recipe["products"][0]["name"]
        request = dict(recipe=name, surface=surface, product=product, machine=machines[0], rate=1)
        plan = calculate(tech, request)
        assert next(p["rate"] for p in plan["outputs"] if p["target"]) == 1


def test_range_and_probability_use_expected_yield(sample):
    out = sample["recipe"]["sheet"]["results"][0]
    del out["amount"]
    out.update(amount_min=1, amount_max=3, probability=0.25)
    tech = Technology.from_dump(sample, "base", "test")
    entry = catalog(tech)["recipes"]["sheet"]
    assert entry["products"] == [dict(out, amount=0.5)]
    plan = calculate(tech, dict(recipe="sheet", product="sheet", machine="mill", rate=60))
    assert plan["count"] == 1 and plan["cyclesPerMinute"] == 120
    assert plan["inputs"][0]["rate"] == 240


def test_quality_distribution_and_equipment_speed(libraries):
    plan = calculate(
        libraries["space-age"],
        dict(
            recipe="electronic-circuit",
            product="electronic-circuit",
            productQuality="rare",
            recipeQuality="uncommon",
            machine="electromagnetic-plant",
            machineQuality="legendary",
            module="quality-module-3",
            moduleQuality="legendary",
            moduleCount=4,
            rate=33.75,
        ),
    )
    # A legendary tier-3 module adds 6.25%. Four modules slow
    # the plant 20% while legendary equipment multiplies its speed by 2.5.
    assert plan["upgradeChance"] == pytest.approx(0.25)
    assert plan["speedFactor"] == 2 and plan["capacity"] == 480
    assert plan["productivity"] == 0.5 and plan["cyclesPerMinute"] == 100
    assert plan["count"] == 1 and plan["utilization"] == pytest.approx(100 / 480)
    assert {p["quality"] for p in plan["inputs"]} == {"uncommon"}
    assert {p["name"]: p["rate"] for p in plan["inputs"]} == {
        "iron-plate": 100,
        "copper-cable": 300,
    }
    assert {p["quality"]: p["rate"] for p in plan["byproducts"]} == pytest.approx(
        {"uncommon": 112.5, "epic": 3.375, "legendary": 0.375}
    )
    assert sum(p["rate"] for p in plan["outputs"]) == pytest.approx(150)
    json.dumps(plan, allow_nan=False)


def test_recycling_and_uranium_probabilities(libraries):
    tech = libraries["space-age"]
    plan = calculate(
        tech,
        dict(
            recipe="processing-unit-recycling",
            product="advanced-circuit",
            machine="recycler",
            rate=60,
        ),
    )
    assert plan["cyclesPerMinute"] == 120
    assert plan["inputs"][0]["rate"] == 120
    assert plan["byproducts"][0]["name"] == "electronic-circuit"
    assert plan["byproducts"][0]["rate"] == 600
    plan = calculate(
        tech, dict(recipe="uranium-processing", product="uranium-235", machine="centrifuge", rate=7)
    )
    assert plan["count"] == 200 and plan["cyclesPerMinute"] == 1000
    assert plan["byproducts"][0]["rate"] == 993


def test_catalyst_returns_keep_gross_rates_and_ungraded_fluids(libraries):
    plan = calculate(
        libraries["space-age"],
        dict(
            recipe="pentapod-egg",
            product="pentapod-egg",
            machine="biochamber",
            surface="gleba",
            recipeQuality="rare",
            rate=25,
        ),
    )
    # One of the two eggs is returned unchanged. Only the new egg gets
    # the biochamber's productivity bonus.
    assert plan["cyclesPerMinute"] == 10
    assert {(p["name"], p["quality"]): p["rate"] for p in plan["inputs"]} == {
        ("pentapod-egg", "rare"): 10,
        ("nutrients", "rare"): 300,
        ("water", "normal"): 600,
    }
    assert any("fuel supply" in note for note in plan["limitations"])
    assert any("returned" in note for note in plan["limitations"])


@pytest.mark.parametrize(
    "change",
    [
        dict(recipe="missing"),
        dict(machine="missing"),
        dict(surface="missing"),
        dict(product="iron-plate"),
        dict(productQuality="rare"),
        dict(module="speed-module"),
        dict(module="quality-module", moduleCount=6),
        dict(module="quality-module", moduleCount=True),
        dict(module="none", moduleCount=1),
        dict(recipeQuality="missing"),
        dict(machineQuality="missing"),
        dict(moduleQuality="missing"),
        dict(rate=0),
        dict(rate=float("nan")),
        dict(rate=True),
        dict(recipe="casting-iron", product="iron-plate", machine="foundry", recipeQuality="rare"),
        dict(
            recipe="ice-melting", product="water", machine="chemical-plant", productQuality="rare"
        ),
        dict(
            recipe="ice-melting", product="water", machine="chemical-plant", module="quality-module"
        ),
        dict(recipe="metallic-asteroid-crushing", product="iron-ore", machine="crusher"),
        dict(
            recipe="kovarex-enrichment-process",
            product="uranium-235",
            machine="centrifuge",
            module="quality-module",
        ),
    ],
)
def test_reject_unreachable_or_invalid_requests(libraries, change):
    request = dict(
        recipe="electronic-circuit",
        product="electronic-circuit",
        machine="electromagnetic-plant",
        rate=10,
    )
    with pytest.raises(ValueError):
        calculate(libraries["space-age"], request | change)
