"""Cross-recipe planning does not transfer items across quality grades or worlds."""

import json

import pytest

from factorio_eda.visualization import space_age, studio
from factorio_eda.visualization.design import LIBRARY


def test_space_age_studio_catalog(libraries):
    data = space_age.catalog(libraries["space-age"], LIBRARY.with_name("prototypes.json"))
    assert data["profile"] == "space-age"
    assert "cryogenic-science-pack" in data["unlocks"]["cryogenic-science-pack"]
    assert data["locations"]["aquilo"]["heating"]
    if LIBRARY.with_name("prototypes.json").exists():
        assert "tungsten-ore" in data["locations"]["vulcanus"]["resources"]
        assert any(r["to"] == "aquilo" and r["length"] > 0 for r in data["routes"])
    json.dumps(data, allow_nan=False)
    html = studio.workspace_page({})
    assert b'id="space-age"' in html
    assert b"/api/space-age/plan" in html
    assert b"/*space_age." not in html


def test_plan_balances_intermediates_per_surface_and_grade(libraries):
    tech = libraries["space-age"]
    gear = dict(
        recipe="iron-gear-wheel",
        product="iron-gear-wheel",
        rate=60,
        surface="nauvis",
        machine="assembling-machine-3",
    )
    science = dict(
        gear, recipe="automation-science-pack", product="automation-science-pack", rate=45
    )
    result = space_age.plan(tech, [gear, science])
    assert result["machines"] == sum(s["result"]["count"] for s in result["steps"])
    nauvis = result["balance"]["nauvis"]
    assert {row["name"]: row["rate"] for row in nauvis["inputs"]} == {
        "copper-plate": 45,
        "iron-plate": 120,
    }
    assert {row["name"]: row["rate"] for row in nauvis["outputs"]} == {
        "iron-gear-wheel": 15,
        "automation-science-pack": 45,
    }
    separate = space_age.plan(
        tech,
        [
            gear,
            dict(science, surface="gleba"),
            dict(science, recipeQuality="rare", productQuality="rare"),
        ],
    )
    assert separate["balance"]["nauvis"]["outputs"][-1]["rate"] == 60
    for world, grade in (("gleba", "normal"), ("nauvis", "rare")):
        inputs = separate["balance"][world]["inputs"]
        assert any(
            m["name"] == "iron-gear-wheel" and m["quality"] == grade and m["rate"] == 45
            for m in inputs
        )
    json.dumps(separate, allow_nan=False)


def test_reject_malformed_plan(libraries):
    tech = libraries["space-age"]
    for invalid in (None, [None], [{}] * 257):
        with pytest.raises(ValueError):
            space_age.plan(tech, invalid)


def test_21_recipe_prices_and_categories(libraries, tmp_path):
    tech = libraries["space-age"]
    data = space_age.catalog(tech, tmp_path / "prototypes.json")
    assert set(data["recipes"]["electronic-circuit"]["categories"]) == {
        "crafting",
        "electromagnetics",
    }
    assert "iron-ore-melting" in data["recipes"]
    steps = [
        dict(recipe="scrap-recycling", machine="recycler", product="solid-fuel", rate=7),
        dict(recipe="iron-gear-wheel-recycling", machine="recycler", product="iron-plate", rate=10),
    ]
    result = space_age.plan(tech, steps)
    assert [row["result"]["cyclesPerMinute"] for row in result["steps"]] == [100, 20]
    # Scrap processing produces exactly the 20 gears used by the second step.
    assert result["balance"]["nauvis"]["inputs"] == [
        dict(name="scrap", type="item", rate=100, quality="normal")
    ]
