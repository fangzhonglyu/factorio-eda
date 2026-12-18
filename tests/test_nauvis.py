from dataclasses import replace
from fractions import Fraction

import pytest

from factorio_eda.nauvis.plan import SCIENCES, requirements
from factorio_eda.nauvis.view import summary


def test_nauvis_material_balance(libraries):
    tech = libraries["space-age"]
    available = {
        name
        for name, recipe in tech.recipes.items()
        if name.endswith("science-pack") and not recipe.get("surface_conditions")
    }
    assert set(SCIENCES) == available
    cycles, raw, counts, _ = requirements(tech, 60, 384)
    for key in SCIENCES:
        assert cycles[key] * tech.recipes[key]["results"][0]["amount"] == 60
    assert raw["iron-ore"] == 6665 and raw["copper-ore"] == 4770
    assert raw["crude-oil"] == Fraction(500000, 39)
    assert raw["water"] == Fraction(799000, 39)
    assert counts["advanced-oil-processing"] == 13


def test_sample_windows_do_not_overlap():
    plan = dict(
        seed=77,
        rate=60,
        entities=[{"name": "roboport"}],
        cycles={},
        sinks=[{"name": k} for k in SCIENCES],
    )
    rows = [
        dict(second=sec, totals=[60 if sec % 60 == 0 else 0] * 6, robots=1, cells=1, uncovered=0)
        for sec in range(30, 721, 30)
    ]
    result = summary(plan, rows)
    assert result["passed"] and all(t["counts"] == [60] * 4 for t in result["outputs"])
    rows[-1]["totals"][3] = 59
    assert not summary(plan, rows)["passed"]
    assert not summary(plan, rows[:-1])["passed"]


def test_packed_nauvis_on_survey(libraries):
    import json
    from collections import Counter
    from pathlib import Path

    from factorio_eda.nauvis.area import regions
    from factorio_eda.nauvis.optimize import PACKED
    from factorio_eda.nauvis.run import layout
    from factorio_eda.optimization import measure

    survey = Path("build/nauvis-science/terrain.json")
    if not survey.is_file():
        pytest.skip("Run make nauvis to generate the peaceful survey")
    tech = libraries["space-age"]
    terrain = json.loads(survey.read_text())
    original = layout(
        tech, terrain, tuning=replace(PACKED, compact=False, origin=-60, pack_bounds=True)
    )
    packed = layout(tech, terrain, tuning=PACKED)
    assert original.sinks == packed.sinks
    assert original.cycles == packed.cycles
    assert Counter(e["recipe"] for e in packed.entities if "recipe" in e) == packed.count

    def sources(f):
        return [
            (e["name"], e["x"], e["y"], e["direction"])
            for e in f.entities
            if e["name"] in {"offshore-pump", "big-mining-drill", "pumpjack"}
        ]

    assert sources(original) == sources(packed)
    previous = regions(tech, original.entities)
    actual = regions(tech, packed.entities)
    assert actual["core"]["area"] < previous["core"]["area"] * 0.35
    assert actual["core"]["fill"] > 0.55
    assert actual["routed"]["area"] < previous["routed"]["area"] * 0.45
    assert actual["site"]["area"] < previous["site"]["area"]
    assert not packed.occupied & packed.blocked
    assert len(packed.occupied) == measure(tech, packed.entities, 0)["occupied"]
    for pin in packed.sinks:
        line = {
            (int(e["x"] - 0.5), int(e["y"] - 0.5)): e["direction"]
            for e in packed.entities
            if e["group"] == pin["name"] and e["name"] == "transport-belt"
        }
        pos = min(line)
        while pos != (pin["x"], pin["y"]):
            direction = line.pop(pos)
            assert direction in (4, 8)
            pos = (pos[0] + (direction == 4), pos[1] + (direction == 8))
        assert line == {pos: 4}


@pytest.mark.parametrize(("height", "port"), [(10, False), (12, True)])
def test_interleaved_cell_coverage_and_area(height, port):
    from factorio_eda.nauvis.cell import synthesize_cell

    cell = synthesize_cell(height, port)
    occupied = set()
    beacons = []

    def claim(x, y, width):
        for i in range(x - width // 2, x - width // 2 + width):
            for j in range(y - width // 2, y - width // 2 + width):
                assert 0 <= i < 18 and 0 <= j < height
                assert (i, j) not in occupied
                occupied.add((i, j))

    for name, x, y in cell.supports:
        claim(x, y, {"beacon": 3, "substation": 2, "roboport": 4}[name])
        if name == "beacon":
            beacons.append((x, y))
    assert len(beacons) == 2 and len(cell.machines) == 12
    positions = set()
    for x, y, access in cell.machines:
        claim(x, y, 3)
        positions.add((x, y))
        assert any(max(abs(x - u), abs(y - v)) <= 5 for u, v in beacons)
        assert len(access) == 2
        for dx, dy in access:
            assert max(abs(dx), abs(dy)) == 3 and min(abs(dx), abs(dy)) <= 1
            claim(x + dx, y + dy, 1)
            claim(x + dx - int(dx / 3), y + dy - int(dy / 3), 1)
    assert positions == {(17 - x, y) for x, y in positions}
    assert len(occupied) == 178 + 16 * port


def test_interleaved_plan_preserves_machine_counts_and_pins(libraries):
    import json
    from collections import Counter
    from pathlib import Path

    from factorio_eda.nauvis.area import regions
    from factorio_eda.nauvis.optimize import INTERLEAVED, PACKED
    from factorio_eda.nauvis.run import layout

    survey = Path("build/nauvis-science/terrain.json")
    if not survey.is_file():
        pytest.skip("Run make nauvis to generate the peaceful survey")
    tech = libraries["space-age"]
    terrain = json.loads(survey.read_text())
    reference = layout(tech, terrain, tuning=PACKED)
    dense = layout(tech, terrain, tuning=INTERLEAVED)
    assert dense.sinks == reference.sinks
    assert dense.count == reference.count
    assert Counter(e["recipe"] for e in dense.entities if "recipe" in e) == reference.count
    assert not dense.occupied & dense.blocked
    before = regions(tech, reference.entities)
    after = regions(tech, dense.entities)
    assert after["core"]["area"] < 0.82 * before["core"]["area"]
    assert after["routed"]["area"] < before["routed"]["area"]
    assert after["site"]["area"] <= before["site"]["area"]
    assert sum(e["name"] == "beacon" for e in dense.entities) == sum(
        e["name"] == "beacon" for e in reference.entities
    )
    for i, provider in enumerate(dense.entities):
        if "regulator" not in provider:
            continue
        # A provider controls intake. Check the pickup and drop ends
        # separately, since these arms need not face the same direction.
        inbound = dense.entities[provider["regulator"]["arm"] - 1]
        outbound = dense.entities[i - 1]
        requester = dense.entities[i - 3]
        assert requester["name"] == "requester-chest"
        for arm, chest, sign in ((inbound, requester, 1), (outbound, provider, -1)):
            assert arm["name"] in ("fast-inserter", "bulk-inserter")
            dx, dy = ((0, -1), (1, 0), (0, 1), (-1, 0))[arm["direction"] // 4]
            assert (arm["x"] + sign * dx, arm["y"] + sign * dy) == (chest["x"], chest["y"])
