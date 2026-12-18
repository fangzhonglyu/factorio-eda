"""Shared refinery accounting for one-time construction bills."""

from types import SimpleNamespace

from factorio_eda.nauvis.belts.raw import raw_bill


def test_coproducts_and_existing_water(libraries):
    tech = libraries["space-age"]
    # One refinery batch covers all three demands, including lubricant.
    bill = {"lubricant": 25, "light-oil": 45, "petroleum-gas": 55, "water": 5}
    assert raw_bill(tech, bill) == {"crude-oil": 100, "water": 55}
    # Heavy-only demand leaves the other products unused. No cracking is needed.
    assert raw_bill(tech, {"lubricant": 25}) == {"crude-oil": 100, "water": 50}


def test_partial_and_full_cracking(libraries):
    tech = libraries["base"]
    # Four refinery batches provide 100 heavy, 180 light and 220 gas.
    # Cracking 80 heavy into 60 light costs 60 water.
    assert raw_bill(tech, {"heavy-oil": 20, "light-oil": 240}) == {"crude-oil": 400, "water": 260}
    # Two batches, all heavy and light cracked, yield 195 gas.
    assert raw_bill(tech, {"petroleum-gas": 195}) == {"crude-oil": 200, "water": 265}


def test_mixed_module_and_infrastructure_bill(libraries):
    tech = libraries["space-age"]
    result = raw_bill(tech, {"speed-module-3": 1, "turbo-transport-belt": 1})
    assert result["copper-ore"] == 1645
    assert result["tungsten-ore"] == 22
    assert result["calcite"] == 0.1
    assert result["crude-oil"] > 0
    assert result.keys().isdisjoint({"heavy-oil", "light-oil", "petroleum-gas"})


def test_unresolved_imports_are_visible():
    bill = {"external-part": 2, "heavy-oil": 3}
    assert raw_bill(SimpleNamespace(recipes={}), bill) == bill
