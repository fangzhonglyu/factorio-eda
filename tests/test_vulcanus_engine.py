"""Vulcanus throughput accounting and optional in-engine blueprint tests."""

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from factorio_eda.vulcanus.layout import compile_factory
from factorio_eda.vulcanus.verify import _report, _shared_rates, _supplies, verify


def test_batched_outputs_require_production_and_actual_delivery():
    tech = SimpleNamespace(version="2.1.25", fluids={"molten-iron"})
    result = dict(entities=[{}], targets={"molten-iron": 600})
    measurements = dict(
        surface="vulcanus",
        built=1,
        production={"molten-iron": 625},
        samples=[{"molten-iron": n} for n in (750, 250, 750, 750)],
    )
    report = _report(result, measurements, tech)
    assert report["passed"] and report["minutes"] == [9, 10, 11, 12]
    assert report["outputs"][0]["counts"] == [750, 250, 750, 750]
    assert report["outputs"][0]["average"] == 625
    assert not _report(result, dict(measurements, production={}), tech)["passed"]
    measurements["samples"][0]["molten-iron"] = 0
    assert not _report(result, measurements, tech)["passed"]
    with pytest.raises(RuntimeError, match="full blueprint"):
        _report(result, dict(measurements, built=0), tech)
    with pytest.raises(RuntimeError, match="Incomplete"):
        _report(result, dict(measurements, samples=[{}]), tech)


def test_only_meter_products_used_inside_the_factory():
    result = dict(
        steps=[dict(inputs={"stone": 20, "tungsten-plate": 80, "molten-copper": 8000})],
        targets={"metallurgic-science-pack": 60, "tungsten-plate": 10, "molten-copper": 30},
        surplus={"stone": 14.5},
    )
    assert _shared_rates(result) == {"stone": 14.5, "tungsten-plate": 10, "molten-copper": 30}


def test_delivery_is_not_inferred_from_production_and_consumption():
    tech = SimpleNamespace(version="2.1.25", fluids={})
    record = dict(
        targets={"tungsten-plate": 60},
        steps=[dict(outputs={"tungsten-plate": 140})],
        entities=[{}],
    )
    measurements = dict(
        surface="vulcanus",
        built=1,
        production={"tungsten-plate": 121},
        consumption={"tungsten-plate": 84.5},
        samples=[{"tungsten-plate": n} for n in (44, 34, 16, 48)],
    )
    report = _report(record, measurements, tech)
    plate = report["outputs"][0]
    assert plate["productionTarget"] == 140
    assert plate["consumed"] == 84.5
    assert plate["average"] == 35.5 and not report["passed"]
    # Buffered product may make up a deficit. Pass criteria are based on
    # the export commitment, not the larger gross planning target.
    measurements["samples"] = [{"tungsten-plate": 60} for _ in range(4)]
    assert _report(record, measurements, tech)["passed"]


def test_split_inlets_share_one_local_supply():
    result = dict(
        local={"coal": 240, "lava": 400},
        supplies=[dict(name="coal", x=1, y=4), dict(name="coal", x=2, y=4)],
    )
    assert [p["rate"] for p in _supplies(result)] == [120, 120]
    result["supplies"][0]["rate"] = 180
    with pytest.raises(ValueError, match="planned supply for coal"):
        _supplies(result)
    result["supplies"][1]["rate"] = 60
    assert [p["rate"] for p in _supplies(result)] == [180, 60]


@pytest.mark.parametrize("production", [[], {}, None])
def test_empty_lua_statistics_report_a_shortfall(production):
    tech = SimpleNamespace(version="2.1.25", fluids={})
    result = dict(entities=[{}], targets={"tungsten-plate": 10})
    data = dict(surface="vulcanus", built=1, production=production, samples=[[], {}, {}, []])
    report = _report(result, data, tech)
    assert not report["passed"]
    assert report["production"] == {}
    assert report["outputs"][0]["counts"] == [0, 0, 0, 0]
    missing = _report(result, dict(data, samples=[]), tech)
    assert not missing["passed"] and not missing["minutes"]
    data["samples"] = [{"tungsten-plate": 9} for _ in range(4)]
    data["production"] = {"tungsten-plate": 100}
    assert not _report(result, data, tech)["passed"]


@pytest.mark.skipif(not os.environ.get("EDA_TEST_ENGINE"), reason="Requires Factorio Space Age")
@pytest.mark.parametrize(
    "name,rate",
    [("metallurgic-science-pack", 60), ("turbo-transport-belt", 60), ("molten-iron", 600)],
)
def test_compiled_vulcanus_blueprints_in_factorio(libraries, name, rate):
    tech = libraries["space-age"]
    result = compile_factory(tech, {name: rate})
    if name == "turbo-transport-belt":
        assert "express-transport-belt" in result["imports"]
        assert result["bill"]["cargo-landing-pad"] == 1
    report = verify(result, Path(os.environ["EDA_TEST_ENGINE"]), tech=tech)
    assert report["surface"] == "vulcanus"
    assert report["built"] == len(result["entities"])
    assert report["robots"] == 0
    assert "roboport" not in result["bill"]
    assert set(report["initial"]) == set(result["local"]) | set(result["imports"])
    assert report["passed"], report
    assert report["production"][name] >= rate
    assert report["outputs"][0]["average"] >= rate
    assert report["outputs"][0]["consumed"] == 0


@pytest.mark.skipif(not os.environ.get("EDA_TEST_ENGINE"), reason="Requires Factorio Space Age")
@pytest.mark.parametrize("transport", ["belts", "robots"])
def test_export_and_internal_use_share_plate_supply(libraries, transport):
    tech = libraries["space-age"]
    result = compile_factory(
        tech, {"metallurgic-science-pack": 60, "tungsten-plate": 10}, transport=transport
    )
    samples = []
    report = verify(
        result, Path(os.environ["EDA_TEST_ENGINE"]), tech=tech, on_sample=samples.append
    )
    assert bool(report["robots"]) == (transport == "robots")
    rows = {r["name"]: r for r in report["outputs"]}
    plate = rows["tungsten-plate"]
    science = rows["metallurgic-science-pack"]
    assert plate["counts"] == [10, 10, 10, 10]
    assert plate["produced"] > plate["average"]
    assert plate["productionTarget"] == 90 and plate["consumed"] > 0
    assert science["productionTarget"] == 60 and science["consumed"] == 0
    used = [s["consumed"]["tungsten-plate"] for s in samples if s["second"] in (540, 600, 660, 720)]
    assert len(used) == 4 and sum(used) / 4 == pytest.approx(plate["consumed"])
    assert all(n > 0 for n in science["counts"])
    assert report["passed"] == (min(science["average"], science["produced"]) >= 60)
