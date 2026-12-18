"""Sites already used by a player stay reserved throughout extraction."""

import pytest

from factorio_eda.coverage import existing_claims
from factorio_eda.nauvis import checkpoint
from factorio_eda.nauvis.belts.extraction import analyze_patches
from factorio_eda.nauvis.belts.fluids import discover_oil
from factorio_eda.nauvis.belts.mosaic import prepare
from factorio_eda.nauvis.plan import Factory
from factorio_eda.visualization.design import check_collectors
from factorio_eda.vulcanus.extraction import extraction


def terrain(**options):
    return (
        dict(
            seed=0,
            radius=96,
            water=[],
            cliffs=[],
            nests=[],
            resources={},
            buildings=[],
            obstacles=dict(lava=[], cliffs=[], territory=[]),
        )
        | options
    )


def test_existing_drill_reach_uses_compatibility_and_real_centers(libraries):
    tech = libraries["space-age"]
    data = terrain(
        buildings=[
            [-2, -2, 3, 3, "electric-mining-drill"],
            [10, 10, 2, 2, "burner-mining-drill"],
            [28, -2, 5, 5, "big-mining-drill"],
            [-11, 4, 3, 3, "pumpjack"],
        ],
        resources={
            "iron-ore": [[-3, 1, 5], [2, 1, 5], [10, 11, 5], [9, 11, 5], [95, 0, 5]],
            "crude-oil": [[-10, 5, 100], [-9, 5, 100], [1, 1, 100]],
            "tungsten-ore": [[-2, -2, 5], [24, -6, 5], [37, 4, 5]],
        },
    )
    assert existing_claims(tech, data, drills=[["big-mining-drill", 101.5, 0.5]]) == {
        "iron-ore": {(-3, 1), (10, 11), (95, 0)},
        "crude-oil": {(-10, 5)},
        "tungsten-ore": {(24, -6)},
    }


def test_claims_keep_partial_ore_usable_but_out_of_shared_reach(libraries):
    tech = libraries["space-age"]
    ore = [[x, y, 120] for x in range(10, 55) for y in range(20, 51)]
    taken = [[x, y] for x in range(30, 37) for y in range(20, 51)]
    data = terrain(resources={"iron-ore": ore}, occupiedResources={"iron-ore": taken})
    patches = analyze_patches(tech, data, resources=["iron-ore"])["patches"]
    assert len(patches) == 2
    assert sum(p["tiles"] for p in patches) == len(ore) - len(taken)
    for patch in patches:
        for layout, width in ((patch, 5), (patch["electricLayout"], 3), (patch["mixedLayout"], 0)):
            assert layout["drills"]
            for x, _y, _d, *size in layout["drills"]:
                reach = 6 if (width or size[0]) == 5 else 2
                assert x + reach < 30 or x - reach > 36

    f, _, _ = prepare(tech, data, targets={"iron-plate": 60}, floorplan=dict(width=48, height=32))
    assert len(f.resources["iron-ore"]) == len(ore) - len(taken)
    assert f.extraction["drills"]


def test_claimed_ore_rejected_when_planning_placing_or_restoring(libraries):
    tech = libraries["space-age"]
    resources = {"iron-ore": [[x, 0, 50] for x in range(5)]}
    clear = terrain(resources=resources)
    used = terrain(resources=resources, buildings=[[1, -1, 3, 3, "electric-mining-drill"]])
    with pytest.raises(ValueError, match="Existing miners already use 5 tiles"):
        check_collectors(tech, {"iron-plate": 10}, used)

    def board(data):
        f = Factory(tech, data, 1, targets={"iron-plate": 1}, solution=({}, {}, {}, {}))
        f.banks = {}
        return f

    # The new drill's 5×5 body fits, but its reach overlaps one claimed tile.
    f = board(used)
    assert f.free(8, -2, 5, 5)
    with pytest.raises(ValueError, match="already in use"):
        f.place("big-mining-drill", 10, 0)
    assert not f.occupied
    saved = board(clear)
    saved.place("big-mining-drill", 10, 0)
    with pytest.raises(ValueError, match="already in use"):
        checkpoint.restore(checkpoint.dump(saved), tech, used)


def test_claimed_wells_excluded_even_without_building_footprints(libraries):
    tech = libraries["space-age"]
    data = terrain(
        resources={"crude-oil": [[10, 0, 1200000], [30, 0, 1200000]]},
        occupiedResources={"crude-oil": [[10, 0], [200, 0]]},
    )
    f = Factory(tech, data, 1, targets={"iron-plate": 1}, solution=({}, {"crude-oil": 1}, {}, {}))
    assert f.claims == {"crude-oil": {(10, 0)}}
    assert [(x, y) for x, y, _ in discover_oil(f)["wells"]] == [(30, 0)]
    with pytest.raises(ValueError, match="crude-oil already in use"):
        f.place("pumpjack", 10, 0)


def test_vulcanus_extractor_availability_accounts_for_occupied_sites(libraries):
    tech = libraries["space-age"]
    normal = tech.resources["sulfuric-acid-geyser"]["normal"]
    data = terrain(
        buildings=[
            [-2, -2, 5, 5, "big-mining-drill"],
            [-31, -1, 3, 3, "pumpjack"],
            [-41, -2, 1, 1, "wooden-chest"],  # Pipe position of a second pumpjack.
        ],
        resources={
            "sulfuric-acid-geyser": [[-30, 0, normal], [-42, 0, normal], [-55, 0, normal // 2]],
            "tungsten-ore": [[x, 0, 100] for x in range(-5, 32)],
        },
        obstacles=dict(lava=[[10, 40, 2]], cliffs=[[10, 41, 1]], territory=[]),
    )
    local = {"tungsten-ore": 60, "sulfuric-acid": 600, "lava": 100}
    rows = {p["name"]: p for p in extraction(tech, local, terrain=data)}
    acid = rows["sulfuric-acid"]
    assert acid["sites"] == [[-55, 0, 300]]
    assert acid["claimedTiles"] == 1
    assert acid["siteCapacity"] < acid["rate"]
    assert "Load more chunks" in acid["description"]
    ore = rows["tungsten-ore"]
    assert ore["claimedTiles"] == 12
    assert ore["sites"] and all(x > 12 for x, y, _ in ore["sites"])
    assert rows["lava"]["sites"] == [[11, 41, 72000]]
    # A floorplan envelope reserves sites even when it contains empty spaces.
    acid = extraction(
        tech,
        {"sulfuric-acid": 600},
        terrain=data,
        bounds=dict(x=-60, y=-5, width=10, height=10),
    )[0]
    assert acid["sites"] == []
    assert acid["siteCapacity"] == 0
