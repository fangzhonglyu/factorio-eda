"""Physical transport requirements for the seed-77 belt benchmark."""

import json
from pathlib import Path

import pytest

from factorio_eda.nauvis.belts import layout
from factorio_eda.nauvis.belts.audit import check_export, measured_rows, trace
from factorio_eda.nauvis.belts.plan import MARGIN, mapping
from factorio_eda.nauvis.belts.rates import lane_rate, multipliers
from factorio_eda.nauvis.plan import SCIENCES, Factory
from factorio_eda.nauvis.view import summary


def test_parallel_rows_respect_upstream_capacity(libraries):
    tech = libraries["space-age"]
    targets = dict.fromkeys((*SCIENCES[:5], "speed-module-2"), 60)
    terrain = dict(radius=384, water=[], cliffs=[], nests=[], resources={})
    banks = mapping(Factory(tech, terrain, 60, targets=targets))
    rows = [b for b in banks.values() if b.key == "speed-module-2"]
    assert len(rows) == 6
    assert sum(b.consumers["sink"] for b in rows) == 60
    assert sum(b.needs["processing-unit"] for b in rows) == 300
    for b in banks.values():
        for item, demand in b.needs.items():
            assert demand <= lane_rate(tech) * 5 / 6
            assert banks[b.sources[item]].consumers[b.id] == demand


def test_machine_coverage_and_lane_budget(libraries):
    tech = libraries["space-age"]
    f = Factory(tech, dict(radius=384, water=[], cliffs=[], nests=[], resources={}), 60)
    bs = mapping(f)
    lane = lane_rate(tech)
    assert lane == 1800
    strengths = multipliers(tech, 3)
    for b in bs.values():
        if b.hits:
            recipe = tech.recipes[b.key]
            speed = tech.entities["electric-furnace"]["crafting_speed"]
            crafts = sum(strengths[i] * speed * 60 / recipe["energy_required"] for i in b.hits)
            assert crafts * recipe["ingredients"][0]["amount"] <= 2 * lane
            assert MARGIN * b.rate <= crafts * recipe["results"][0]["amount"] <= lane
    assert bs["iron-plate/0"].n < 14
    assert bs["electronic-circuit/0"].coupled == "copper-cable"
    assert bs["steel-plate/0"].coupled == "iron-plate"


@pytest.fixture(scope="module")
def belt_factory(libraries):
    options = [
        Path(f"build/{folder}/terrain.json") for folder in ["nauvis-belts", "nauvis-science"]
    ]
    if not any(path.is_file() for path in options):
        pytest.skip("Generate the seed-77 survey")
    data = json.loads(next(path for path in options if path.is_file()).read_text())
    return layout(libraries["space-age"], data)


def test_physical_material_paths(belt_factory):
    f = belt_factory
    report = trace(f)
    assert report["recipes"] == len(f.cycles)
    assert report["underground_pairs"] > 0
    assert not any(
        e.get("requests") or "chest" in e["name"] or "robot" in e["name"] or e["name"] == "roboport"
        for e in f.entities
    )
    assert [s["name"] for s in f.sinks] == list(SCIENCES)
    assert not f.occupied & f.blocked
    row = [e for e in f.entities if e.get("recipe") == "plastic-bar"]
    assert len({e["y"] for e in row}) == 1 and len(row) >= 2
    assert max(e["x"] for e in row) - min(e["x"] for e in row) == 3 * (len(row) - 1)
    assert any(e["name"] == "pipe-to-ground" and e["group"] == "plastic-bar" for e in f.entities)


def test_trace_rejects_broken_tunnel(belt_factory):
    mouth = next(e for e in belt_factory.entities if e.get("underground") == "input")
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(mouth, "direction", (mouth["direction"] + 4) % 16)
        with pytest.raises(ValueError):
            trace(belt_factory)


def test_export_and_observed_coverage(belt_factory):
    folder = Path("build/nauvis-belts")
    if not (folder / "audit.jsonl").is_file():
        pytest.skip("Run make verify-bus-reference")
    plan = json.loads((folder / "plan.json").read_text())
    logs = [json.loads(line) for line in (folder / "audit.jsonl").read_text().splitlines()]
    assert check_export(plan, (folder / "blueprint.txt").read_text()) == len(belt_factory.entities)
    if logs[-1]["second"] < 720:
        pytest.skip("Startup test only")
    assert summary(plan, logs)["passed"] and all(r["robots"] == 0 for r in logs)
    assert plan["entities"] == belt_factory.entities
    measured = measured_rows(belt_factory, logs)
    assert len(measured) == 6
    for v in measured.values():
        assert v["output_at_full_speed"] <= v["output_capacity"]
        assert v["produced_per_min"] >= v["target"]
        assert v["machines"][-1]["crafts_per_min"] > 0


def test_compact_factory_uses_local_routes(libraries):
    from factorio_eda.nauvis.area import regions
    from factorio_eda.nauvis.run import layout

    folder = Path("build/nauvis-resource")
    if not (folder / "audit.jsonl").is_file():
        pytest.skip("Run make verify-nauvis")
    plan = json.loads((folder / "plan.json").read_text())
    terrain = json.loads((folder / "terrain.json").read_text())
    design = layout(libraries["space-age"], terrain)
    assert design.entities == plan["entities"]
    assert len(design.connections) == sum(len(b.needs) for b in design.banks.values()) + len(
        SCIENCES
    )
    assert check_export(plan, (folder / "blueprint.txt").read_text()) == len(design.entities)
    assert trace(design)["belt_entities"] < 5000
    assert regions(design.tech, design.entities)["core"]["area"] < 15000
    assert all(e["name"] != "substation" for e in design.entities)
    logs = [json.loads(line) for line in (folder / "audit.jsonl").read_text().splitlines()]
    assert summary(plan, logs)["passed"]
    # Productivity lowers the realized ingredient demand below the
    # nominal allocation. Verify reserved capacity and actual delivery.
    for row in measured_rows(design, logs).values():
        assert row["target"] <= row["output_at_full_speed"] <= row["output_capacity"]
        assert row["machines"][-1]["crafts_per_min"] > 0


def test_remote_oil_line_is_split_and_directed_toward_refinery(libraries):
    from factorio_eda.nauvis.belts.audit import oil_connectivity
    from factorio_eda.nauvis.belts.fluids import _relays

    tech = libraries["space-age"]
    line = {(x, 0) for x in range(410)}
    relays = _relays(line, (0, 0), {(-1, 0)}, {(409, 0)})
    assert len(relays) == 1
    near, far, d = relays[0]
    assert d == 3
    entities = [
        dict(name="oil-refinery", x=0.5, y=3.5, direction=8),
        dict(name="pumpjack", x=408.5, y=2.5, direction=0),
        dict(name="pump", x=far[0], y=0.5, direction=d * 4, fluid="crude-oil"),
    ]
    entities.extend(
        dict(name="pipe", x=x + 0.5, y=0.5, direction=0, fluid="crude-oil")
        for x, _ in (line | {(-1, 0)}) - {near, far}
    )
    oil_connectivity(tech, entities)
    entities[2]["direction"] = 4
    with pytest.raises(ValueError, match="cannot reach"):
        oil_connectivity(tech, entities)
