"""Check prototype selection and the complete Vulcanus balance without the game."""

from collections import Counter

import pytest

from factorio_eda.nauvis.policy import normalize
from factorio_eda.vulcanus.plan import catalog, plan, production_targets


def test_catalog_and_all_material_balances(libraries):
    assert not catalog(libraries["base"])
    tech = libraries["space-age"]
    products = catalog(tech)
    assert products["molten-iron"] == "molten-iron-from-lava"
    assert products["water"] == "steam-condensation"
    assert products["copper-cable"] == "casting-copper-cable"
    assert products["low-density-structure"] == "casting-low-density-structure"
    assert {
        "foundry",
        "tungsten-carbide",
        "tungsten-plate",
        "big-mining-drill",
        "metallurgic-science-pack",
        "turbo-transport-belt",
        "turbo-underground-belt",
        "turbo-splitter",
        "steam",
    } <= products.keys()
    for item in products:
        result = plan(tech, {item: 1})
        assert result["imports"].keys().isdisjoint(tech.fluids)
        balance = Counter(result["local"])
        balance.update(result["imports"])
        for step in result["steps"]:
            assert step["machine"] in tech.machines_for(step["recipe"], "vulcanus")
            assert 0 < step["utilization"] <= 1
            assert step["count"] >= 1
            assert len(step["inputs"].keys() & tech.fluids.keys()) <= 2
            assert len(step["outputs"].keys() & tech.fluids.keys()) <= 1
            assert len(step["outputs"].keys() & tech.items.keys()) <= 1
            balance.subtract(step["inputs"])
            balance.update(step["outputs"])
        balance.subtract(result["targets"])
        balance.subtract(result["surplus"])
        assert max(map(abs, balance.values())) < 1e-8, item


def test_metallurgy_uses_builtin_productivity_and_reuses_stone(libraries):
    tech = libraries["space-age"]
    result = plan(tech, {"metallurgic-science-pack": 60})
    assert not result["imports"]
    assert result["local"] == pytest.approx(
        {
            "tungsten-ore": 1360 / 3,
            "coal": 240,
            "sulfuric-acid": 3600,
            "calcite": 1024 / 45,
            "lava": 102400 / 9,
        }
    )
    assert result["surplus"] == pytest.approx({"stone": 1504 / 3})
    science = result["steps"][-1]
    assert science["machine"] == "foundry"
    assert science["count"] == 2
    assert science["utilization"] == pytest.approx(5 / 6)
    assert science["inputs"] == {
        "tungsten-carbide": 120,
        "tungsten-plate": 80,
        "molten-copper": 8000,
    }
    shared = plan(tech, {"molten-iron": 375, "stone-brick": 10, "iron-plate": 3})
    # One additional casting consumes 20 molten iron. The 15.8 stone from
    # the combined lava run offsets part of the brick order's 20 stone.
    assert not shared["surplus"]
    assert shared["imports"] == {"stone": 4.2}
    assert [s["recipe"] for s in shared["steps"]].count("molten-iron-from-lava") == 1


def test_science_and_shared_tungsten_exports(libraries):
    tech = libraries["space-age"]
    science, plate, carbide = "metallurgic-science-pack", "tungsten-plate", "tungsten-carbide"
    targets = {science: 60, plate: 60, carbide: 60}
    for order in (targets, dict(reversed(list(targets.items())))):
        result = plan(tech, order)
        steps = {s["recipe"]: s for s in result["steps"]}
        # Each 40 science crafts yield 60 packs, consuming 80 plates and
        # 120 carbide in addition to the 60/min of each requested at the edge.
        assert steps[science]["inputs"] == {plate: 80, carbide: 120, "molten-copper": 8000}
        assert production_targets(result) == {science: 60, plate: 140, carbide: 180}
        assert result["targets"] == targets
        assert steps[plate]["count"] == 4
        assert steps[plate]["utilization"] == pytest.approx(140 / 144)
        assert steps["carbon"]["utilization"] == 1
        assert result["local"]["tungsten-ore"] == pytest.approx(2200 / 3)
        assert result["local"]["lava"] == pytest.approx(107200 / 9)
    assert production_targets({"targets": targets}) == targets

    # The foundry bonus and installed productivity stack additively.
    # Efficiency changes power. Speed changes capacity, independently of yield.
    modules = ["productivity-module-3", "efficiency-module-3", "speed-module"]
    settings = normalize(dict(overrides={science: dict(modules=modules)}))
    upgraded = plan(tech, targets, synthesis=settings)
    assert production_targets(upgraded) == {science: 60, plate: 135, carbide: 172.5}
    row = next(r for r in upgraded["steps"] if r["recipe"] == science)
    assert row["utilization"] == pytest.approx((60 / 1.6) / (2 * 24 * 1.05))


def test_cargo_and_water_boundaries(libraries):
    tech = libraries["space-age"]
    result = plan(tech, {"tungsten-carbide": 5}, imports=["carbon", "tungsten-ore"])
    assert result["local"] == {"sulfuric-acid": 50}
    assert result["imports"] == {"tungsten-ore": 10, "carbon": 5}
    assert result["availableImports"] == ["carbon", "coal", "tungsten-ore"]
    assert len(result["steps"]) == 1
    assert plan(tech, {"water": 90})["local"] == {"calcite": 1, "sulfuric-acid": 100}
    turbo = plan(tech, {"turbo-transport-belt": 3})
    assert turbo["imports"] == {"express-transport-belt": 2}
    assert {"simple-coal-liquefaction", "lubricant"} <= {s["recipe"] for s in turbo["steps"]}


@pytest.mark.parametrize("bad", [False, -1, 0, None, 1501, float("inf"), float("nan")])
def test_rate_limits(libraries, bad):
    with pytest.raises(ValueError, match="positive"):
        plan(libraries["space-age"], {"iron-plate": bad})


def test_boundary_validation(libraries):
    tech = libraries["space-age"]
    with pytest.raises(ValueError, match="Space Age"):
        plan(libraries["base"], {"iron-plate": 1})
    with pytest.raises(ValueError, match="solid"):
        plan(tech, {"iron-plate": 1}, ["lava"])
    with pytest.raises(ValueError, match="target"):
        plan(tech, {"iron-plate": 1}, ["iron-plate"])
    with pytest.raises(ValueError, match="Unsupported"):
        plan(tech, {"iron-plate": 1}, ["tungsten-ore"])
    with pytest.raises(ValueError, match="machines"):
        plan(tech, {"foundry": 1500})
