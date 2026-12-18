"""Decode the actual extraction blueprints and check all physical contacts."""

import base64
import json
import zlib

import pytest

from factorio_eda.blueprint import version_number
from factorio_eda.optimization import footprint
from factorio_eda.vulcanus.extraction import extraction
from factorio_eda.vulcanus.plan import plan


def decode(entry):
    assert entry["blueprint"].startswith("0")
    return json.loads(zlib.decompress(base64.b64decode(entry["blueprint"][1:])))["blueprint"]


def test_repeatable_sources_size_the_science_chain(libraries):
    tech = libraries["space-age"]
    supply = plan(tech, {"metallurgic-science-pack": 60})["local"]
    rows = {r["name"]: r for r in extraction(tech, supply)}
    assert rows.keys() == supply.keys()
    assert {k: r["count"] for k, r in rows.items()} == {
        "tungsten-ore": 16,
        "calcite": 1,
        "coal": 2,
        "lava": 1,
        "sulfuric-acid": 6,
    }
    for name, row in rows.items():
        assert row["rate"] == supply[name]
        assert row["capacity"] >= row["rate"]
        assert row["capacity"] * (row["count"] - 1) / row["count"] < row["rate"]
        bp = decode(row)
        assert bp["description"] == row["description"]
        assert bp["version"] == version_number(tech.version)
        entities = bp["entities"]
        assert [e["entity_number"] for e in entities] == list(range(1, len(entities) + 1))
        assert entities[0]["name"] == row["machine"]
        occupied = set()
        for e in entities:
            w, h = footprint(tech, e["name"], e.get("direction", 0))
            x = e["position"]["x"] - w / 2
            y = e["position"]["y"] - h / 2
            assert x.is_integer() and y.is_integer()
            tiles = {(x + i, y + j) for i in range(w) for j in range(h)}
            assert occupied.isdisjoint(tiles)
            occupied.update(tiles)
        if name == "lava":
            assert row["capacity"] == 72000
            assert (0, -1) not in occupied
            assert len(entities) == 2
            assert entities[1]["name"] == "pipe"
            assert entities[1]["position"] == {"x": 0.5, "y": 1.5}
        else:
            assert entities[2]["name"] == "medium-electric-pole"
            if name == "sulfuric-acid":
                assert "100%" in row["description"]
                assert entities[1]["name"] == "pipe"
                assert entities[1]["position"] == {"x": 1.5, "y": -1.5}
            else:
                assert entities[1]["name"] == "transport-belt"
                assert entities[1].get("direction", 0) == 0
                assert "robot" not in row["description"]
                assert entities[1]["position"] == {"x": 0.5, "y": -2.5}


def test_logistic_provider_requires_robot_opt_in(libraries):
    tech = libraries["space-age"]
    supply = {"tungsten-ore": 30}
    (unit,) = extraction(tech, supply, transport="robots")
    assert decode(unit)["entities"][1]["name"] == "passive-provider-chest"
    assert "robot coverage" in unit["description"]
    with pytest.raises(ValueError, match="belts or robots"):
        extraction(tech, supply, transport="auto")


def test_repeatable_source_bounds(libraries):
    tech = libraries["space-age"]
    assert extraction(tech, {}) == []
    assert extraction(tech, {"lava": 72000.1})[0]["count"] == 2
    assert extraction(tech, {"sulfuric-acid": 600})[0]["count"] == 1
    for invalid in ({"water": 1}, {"coal": False}, {"lava": -2}, {"tungsten-ore": float("nan")}):
        with pytest.raises(ValueError):
            extraction(tech, invalid)
