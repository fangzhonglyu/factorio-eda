"""Shared output ingredients need a real pickup limit inside the exported factory."""

import base64
import json
import os
import zlib
from pathlib import Path

import pytest

from factorio_eda.nauvis.stages import DEFAULT_SETTINGS
from factorio_eda.vulcanus import stages
from factorio_eda.vulcanus.layout import compile_factory
from factorio_eda.vulcanus.survey import generate
from factorio_eda.vulcanus.verify import verify

TARGETS = {
    "metallurgic-science-pack": 60,
    "tungsten-plate": 60,
    "tungsten-carbide": 60,
}


def build(tech, terrain):
    settings = dict(
        DEFAULT_SETTINGS,
        planning=dict(targets=TARGETS),
        synthesis=dict(DEFAULT_SETTINGS["synthesis"], transport="belts"),
        refinement=dict(
            DEFAULT_SETTINGS["refinement"],
            cleanup=True,
            aesthetic=True,
            downgrade=True,
            generation=True,
        ),
    )
    record = None
    for stage in ("planning", "synthesis", "floorplan", "placement", "routing", "refinement"):
        _, record = stages.advance(tech, terrain, settings, stage, record, lambda *_: None)
    record["blueprint"] = stages.blueprint(tech, record)
    return record


def test_plate_pickup_limits_survive_refinement_and_blueprint(libraries):
    terrain = stages.terrain(
        dict(surface="vulcanus", seed=78, blank=True, radius=128, resources={})
    )
    result = build(libraries["space-age"], terrain)
    bp = json.loads(zlib.decompress(base64.b64decode(result["blueprint"][1:])))["blueprint"]
    entities = {e["entity_number"]: e for e in bp["entities"]}
    arms = [
        i
        for i, e in enumerate(result["entities"], 1)
        if e["name"].endswith("-inserter")
        and e.get("group") == "metallurgic-science-pack"
        and e.get("item") == "tungsten-plate"
    ]
    assert len(arms) == 2
    # Two foundries share 80 plates/min while 60 must reach the output.
    for arm in arms:
        control = entities[arm]["control_behavior"]
        assert control["circuit_enabled"] and control["circuit_read_hand_contents"]
        assert control["circuit_hand_read_mode"] == 0
        (mul,) = [b for a, src, b, dst in bp["wires"] if a == arm and src == dst == 1]
        (total,) = [a for a, src, b, dst in bp["wires"] if b == arm and (src, dst) == (4, 2)]
        assert [mul, 3, total, 1] in bp["wires"]
        assert [total, 4, total, 2] in bp["wires"]
        multiplier = entities[mul]["control_behavior"]["arithmetic_conditions"]
        cost = entities[total]["control_behavior"]["arithmetic_conditions"]
        assert multiplier["first_signal"] == {"name": "tungsten-plate"}
        assert multiplier["second_constant"] == 3600
        assert cost["operation"] == "-" and cost["second_constant"] == 40
    assert result["bill"]["decider-combinator"] == 2
    assert result["floorplan"]["width"] * result["floorplan"]["height"] <= 1250


@pytest.mark.parametrize("plate_export", [0, 10])
def test_spare_plate_capacity_needs_no_quota(libraries, plate_export):
    # Three foundries can supply 108 plates/min. Even a full-speed science
    # row only draws 96, leaving room to export 10 without a pickup limit.
    targets = {"metallurgic-science-pack": 60}
    if plate_export:
        targets["tungsten-plate"] = plate_export
    result = compile_factory(libraries["space-age"], targets)
    assert "decider-combinator" not in result["bill"]


@pytest.mark.skipif(not os.environ.get("EDA_TEST_ENGINE"), reason="Requires Factorio Space Age")
def test_three_simultaneous_exports_on_vulcanus(libraries):
    tech = libraries["space-age"]
    engine = Path(os.environ["EDA_TEST_ENGINE"])
    terrain = stages.terrain(generate(tech, engine, 78))
    result = build(tech, terrain)
    report = verify(result, engine, tech=tech, terrain=terrain)
    assert report["passed"], report["outputs"]
    assert report["robots"] == 0 and report["power"]["mode"] == "solar"
    rates = {row["name"]: row["average"] for row in report["outputs"]}
    assert rates.keys() == TARGETS.keys()
    assert all(rates[k] >= v for k, v in TARGETS.items())
