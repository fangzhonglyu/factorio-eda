"""Offline checks for the survey-to-collector handoff."""

import numpy as np
import pytest

from factorio_eda.nauvis.belts.extraction import (
    BIG,
    ELECTRIC,
    Drill,
    _parallel,
    _strips,
    analyze_patches,
    bind_mines,
)
from factorio_eda.nauvis.belts.mosaic import Site, pins, prepare
from factorio_eda.nauvis.belts.rates import lane_rate


def survey():
    return dict(
        seed=0,
        radius=96,
        water=[],
        cliffs=[],
        nests=[],
        resources={"iron-ore": [[x, y, 120] for x in range(10, 55) for y in range(20, 51)]},
    )


def test_track_saturates_both_lanes(libraries):
    tech = libraries["space-age"]
    drill = Drill.read(tech, BIG, "iron-ore")
    # Four drill pairs and the three-tile launch fit exactly on one 11×23 strip.
    ore = np.ones((11, 23), dtype=np.int64)
    blocked = np.zeros_like(ore)
    rows = _strips(ore, blocked, drill, False, (0, 0), (30, 0))
    assert len(rows) == 1 and rows[0].pairs == 4
    assert rows[0].pairs * drill.rate == lane_rate(tech)
    blocked[:, 10] = 1
    fewer = _strips(ore, blocked, drill, False, (0, 0), (30, 0))
    assert sum(row.pairs for row in fewer) < rows[0].pairs


@pytest.mark.parametrize("shape,expected", [((11, 30), 3750), ((19, 23), 4500)])
def test_mixed_strip_optima(libraries, shape, expected):
    # 11×30 fits a lane-saturating big run and one electric pair end to end.
    # 19×23 fits the big run and six electric pairs on a parallel centerline.
    tech = libraries["space-age"]
    drills = {name: Drill.read(tech, name, "iron-ore") for name in (BIG, ELECTRIC)}
    ore = np.ones(shape, dtype=np.int64)
    rows = _parallel({d: ore for d in drills.values()}, np.zeros_like(ore), False, (0, 0), (40, 0))
    assert {row.drill for row in rows} == {BIG, ELECTRIC}
    assert sum(2 * row.pairs * drills[row.drill].rate for row in rows) == expected
    assert all(row.pairs * drills[row.drill].rate <= lane_rate(tech) for row in rows)
    assert len({row.y for row in rows}) == (1 if shape[0] == 11 else 2)


def test_connected_deposits_and_mixed_ore_clearance(libraries):
    tech = libraries["space-age"]
    data = survey()
    data["resources"]["iron-ore"] += [[-x, -y, 200] for x in range(10, 26) for y in range(20, 36)]
    data["resources"]["copper-ore"] = [[9, 25, 500]]
    data["water"] = [[25, 30]]
    patches = analyze_patches(tech, data, resources=["iron-ore"])["patches"]
    assert len(patches) == 2
    assert sum(p["amount"] for p in patches) == 45 * 31 * 120 + 16 * 16 * 200
    for p in patches:
        assert 0 < p["coverage"] <= 1
        assert p["capacity"] > 0 and p["electricCapacity"] > 0
        assert p["electricDrills"] == len(p["electricLayout"]["drills"])
        for x, y, _ in p["drills"]:
            assert max(abs(x - 9), abs(y - 25)) > 6
            assert max(abs(x - 25), abs(y - 30)) > 2


@pytest.mark.parametrize("objective", ["capacity", "efficiency"])
def test_activates_subset_and_preserves_fixed_pin(libraries, objective):
    events = []
    f, bs, mines = prepare(
        libraries["space-age"],
        survey(),
        targets={"iron-plate": 60},
        floorplan=dict(pins={"iron-plate": [0, -30]}, width=48, height=32, objective=objective),
        progress=lambda kind, data: events.append((kind, data)),
    )
    assert [kind for kind, _ in events] == ["patch", "extraction"]
    layout = events[0][1]
    assert f.extraction["fullPatches"] == [layout]
    assert layout["electricLayout"]["drills"]
    area = f.extraction["bounds"]
    assert (area["width"], area["height"]) == (48, 32)
    assert not (area["x"] <= 0 < area["x"] + 48 and area["y"] <= -30 < area["y"] + 32)
    assert len(f.extraction["drills"]) == 1
    assert f.extraction["drill"] == "mixed"
    assert f.extraction["drills"][0] in layout["mixedLayout"]["drills"]
    assert f.discovery[0]["modules"] == 0
    assert f.discovery[0]["capacity"] >= 60 * 1.18
    assert f.extraction["selectedCost"] < layout["cost"]
    west, bottom = f.origin
    nets = pins(f, bs, mines, {"iron-plate/0": Site(west + 5, bottom - 5)}, west)
    assert next(n for n in nets if n.item == "iron-plate").end == (0, -30, 1)


def test_blocked_pin_is_never_silently_relocated(libraries):
    data = survey()
    data["water"] = [[4, 2]]
    with pytest.raises(ValueError, match="obstructed"):
        prepare(
            libraries["space-age"],
            data,
            targets={"iron-plate": 60},
            floorplan=dict(pins={"iron-plate": [4, 2]}),
        )


def test_automatic_electric_layout_and_cost(libraries):
    factory, _, _ = prepare(
        libraries["space-age"],
        survey(),
        targets={"iron-plate": 60},
        floorplan={"width": 48, "drill": "auto", "objective": "efficiency"},
    )
    result = factory.extraction
    assert result["drill"] == "electric" and result["drillSize"] == 3
    assert (
        result["selectedCost"] == result["alternatives"]["electric"] < result["alternatives"]["big"]
    )
    # Two lightly boosted drills cost less than one with three speed-3 modules.
    assert len(result["drills"]) == 2
    assert result["selectedCapacity"]["iron-ore"] >= 60 * 1.18
    slots = result["fullPatches"][0]["electricLayout"]["drills"]
    assert all(drill in slots for drill in result["drills"])
    belts = {(x, y) for x, y, _ in result["belts"]}
    for x, y, d in result["drills"]:
        dx, dy = ((0, -1), (1, 0), (0, 1), (-1, 0))[d]
        assert (x + 2 * dx, y + 2 * dy) in belts


def test_forced_electric_capacity_prefers_one_drill(libraries):
    f, _, _ = prepare(
        libraries["space-age"],
        survey(),
        targets={"iron-plate": 60},
        floorplan={"width": 48, "drill": "electric", "objective": "capacity"},
    )
    assert f.extraction["drill"] == "electric"
    assert len(f.extraction["drills"]) == 1
    assert f.extraction["selectedCapacity"]["iron-ore"] == 75


def test_demand_independent_peak_and_split_feed(libraries):
    tech = libraries["space-age"]
    data = survey()
    products = {"iron-plate": 1000, "iron-gear-wheel": 500}
    settings = dict(width=80, height=50, center=[0, -30])
    light, *_ = prepare(tech, data, targets={"iron-plate": 60}, floorplan=settings)
    heavy, banks, mines = prepare(tech, data, targets=products, floorplan=settings)
    compact, *_ = prepare(
        tech, data, targets=products, floorplan=dict(settings, objective="capacity")
    )
    assert (
        light.extraction["fullPatches"]
        == heavy.extraction["fullPatches"]
        == compact.extraction["fullPatches"]
    )
    assert len(mines) == 2
    assert sum(banks[key].rate for key in mines) == 2000
    assert heavy.extraction["selectedCost"] < compact.extraction["selectedCost"]
    assert len(compact.extraction["drills"]) == 6
    assert all(
        m in heavy.extraction["fullPatches"][0]["mixedLayout"]["drills"]
        for m in heavy.extraction["drills"]
    )


def test_center_translates_auto_pins_but_not_fixed_pins(libraries):
    tech = libraries["space-age"]
    settings = dict(width=42, height=32, pins={"iron-plate": [-70, -50]})
    products = {"iron-plate": 60, "iron-gear-wheel": 60}
    a, *_ = prepare(tech, survey(), targets=products, floorplan=dict(settings, center=[0, -30]))
    b, *_ = prepare(tech, survey(), targets=products, floorplan=dict(settings, center=[7, -34]))
    assert b.extraction["center"] == [7, -34]
    assert b.extraction["bounds"] == dict(x=-14, y=-50, width=42, height=32)
    assert b.outlets["iron-plate"] == a.outlets["iron-plate"] == (-70, -50)
    x, y = a.outlets["iron-gear-wheel"]
    assert b.outlets["iron-gear-wheel"] == (x + 7, y - 4)
    data = survey()
    data["water"] = [[0, -30]]
    with pytest.raises(ValueError, match="Nearest clear center"):
        prepare(tech, data, targets=products, floorplan=dict(settings, center=[0, -30]))


def test_rebind_moves_provisional_drills_on_actual_block_collision(libraries):
    tech = libraries["space-age"]
    f, bs, old = prepare(
        tech, survey(), targets={"iron-plate": 60}, floorplan={"width": 48, "drill": "big"}
    )
    assert f.extraction["provisional"]
    x, y, _ = f.extraction["drills"][0]
    new = bind_mines(f, bs, {"iron-plate/0": Site(x - 1, y)})
    assert f.extraction["bindingReason"] == "collision"
    assert new != old and not f.extraction["provisional"]
    assert (x, y) not in f.occupied
    assert f.extraction["drills"][0] in f.extraction["fullPatches"][0]["drills"]
    assert f.extraction["selectedCapacity"]["iron-ore"] >= 60 * 1.18


def test_mixed_layout_activates_both_types_and_rebinds(libraries):
    data = survey()
    data["resources"]["iron-ore"] = [[x, y, 120] for x in range(5, 40) for y in range(20, 43)]
    f, bs, old = prepare(
        libraries["space-age"],
        data,
        targets={"iron-plate": 1500, "iron-gear-wheel": 40},
        floorplan=dict(width=65, height=35, center=[28, -5]),
    )
    p = f.extraction["fullPatches"][0]
    assert p["mixedCapacity"] > max(p["capacity"], p["electricCapacity"])
    assert (
        p["mixedCapacity"]
        == p["mixedLayout"]["bigDrills"] * 450 + p["mixedLayout"]["electricDrills"] * 75
    )
    assert {s["prototype"] for s in f.discovery} == {BIG, ELECTRIC}
    x, y, _, _ = next(d for d in f.extraction["drills"] if d[3] == 5)
    sites = {
        "iron-plate/0": Site(x - 1, y),
        "iron-plate/1": Site(22, -1),
        "iron-gear-wheel/0": Site(12, -1),
    }
    assert bind_mines(f, bs, sites) != old
    assert (x, y) not in f.occupied
    assert all(s["capacity"] >= 1.18 * s["demand"] for s in f.discovery)
    assert all(d in p["mixedLayout"]["drills"] for d in f.extraction["drills"])
    assert {d[3] for d in f.extraction["drills"]} == {3, 5}


def test_research_restricts_peaks_and_active_drills_with_external_input(libraries):
    from factorio_eda.nauvis import stages

    def send(*_):
        pass

    _, factory = stages.plan(
        libraries["space-age"],
        {"electronic-circuit": 120},
        survey(),
        send,
        inputs={"copper-plate": None},
    )
    stages.synthesis(factory, dict(speed=1, locked=["big-mining-drill"]), send)
    settings = dict(width=65, height=30, center=[0, 0], inputPins={"copper-plate": [-60, 2]})
    result = stages.floorplan(factory, settings, send)
    assert result["inputPins"] == settings["inputPins"]
    assert result["center"] == [0, 0]
    patch = result["fullPatches"][0]
    assert patch["capacity"] == 0
    assert patch["mixedCapacity"] == patch["electricCapacity"] == 48 * patch["electricDrills"]
    assert result["speedModule"] == "speed-module"
    assert all(d[3] == 3 for d in result["drills"])
    assert result["selectedCapacity"]["iron-ore"] >= 120 * 1.18
