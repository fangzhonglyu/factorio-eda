"""Material accounting, constrained ranking and compact physical geometry."""

from collections import Counter
from fractions import Fraction
from types import SimpleNamespace

import pytest

from factorio_eda.nauvis.optimize import select
from factorio_eda.nauvis.pipes import bury_runs
from factorio_eda.nauvis.sizing import Tuning
from factorio_eda.optimization import frontier, ingredients, measure


def test_cost_uses_crafting_yield_and_robots(libraries):
    tech = libraries["space-age"]
    assert ingredients(tech, {"transport-belt": 2}) == {"iron-ore": 3}
    assert ingredients(tech, {"pipe-to-ground": 1}) == {"iron-ore": Fraction(15, 2)}
    rows = [
        dict(name="beacon", x=1.5, y=1.5, direction=0, modules=2, module="speed-module"),
        dict(name="roboport", x=7, y=2, direction=0),
    ]
    result = measure(tech, rows, 10)
    assert result["occupied"] == 25 and result["bounds"] == [9, 4]
    assert result["envelope"] == 36 and result["build_items"] == 14
    assert result["modules"] == {"speed-module": 2}
    assert result["bill"]["logistic-robot"] == 10
    assert result["solids"] > measure(tech, rows, 0)["solids"]


def test_tradeoffs_are_ranked_only_after_qualification():
    ref = dict(
        name="original",
        passed=True,
        seed=77,
        rate=60,
        sinks=["red"],
        solids=100,
        occupied=100,
        build_items=100,
        envelope=100,
        core=100,
        entities=100,
    )
    cheap = dict(ref, name="cheap", solids=25)
    dense = dict(ref, name="dense", occupied=60)
    failed = dict(ref, name="failed", passed=False, solids=10, occupied=40)
    candidates = [ref, failed, cheap, dense]
    assert frontier([ref, cheap, dense]) == [cheap, dense]
    assert select(candidates, "solids")[0] == cheap
    assert select(candidates, "occupied")[0] == dense
    assert select(candidates)[0] == cheap
    with pytest.raises(ValueError, match="different map"):
        select([ref, dict(cheap, rate=50)])


def test_pipe_compression_spares_branches_and_remaps_connections(libraries):
    entities = [dict(name="pipe", x=x + 0.5, y=0.5, fluid="water", direction=0) for x in range(16)]
    entities.extend(
        [
            dict(name="pipe", x=12.5, y=1.5, fluid="water", direction=0),
            dict(name="bulk-inserter"),
            dict(name="passive-provider-chest", regulator={"arm": 18}),
            dict(name="substation"),
            dict(name="substation"),
        ]
    )
    f = SimpleNamespace(
        tech=libraries["space-age"],
        entities=entities,
        wires=[(20, 21)],
        occupied={(x, 0) for x in range(16)} | {(12, 1)},
    )
    bury_runs(f, 6)
    assert (12, 0) in f.occupied
    assert [e["direction"] for e in f.entities if e["name"] == "pipe-to-ground"] == [12, 4]
    assert all(f.entities[i - 1]["name"] == "substation" for i in f.wires[0])
    assert f.entities[f.entities[-3]["regulator"]["arm"] - 1]["name"] == "bulk-inserter"


def test_compact_slot_coverage_and_reflection():
    class Mock:
        count = {"iron-plate": 12}
        group = ""
        occupied = set()
        machines = []
        beacons = []

        def free(self, *_):
            return True

        def fluid(self, k):
            return False

        def machine(self, k, x, y, face):
            self.machines.append((x, y, face))

        def place(self, name, x, y, **kwargs):
            if name == "beacon":
                self.beacons.append((x, y))

    f = Mock()
    Tuning().pack(f)
    assert Counter(m[-1] for m in f.machines) == {"row": 6, "south": 6}
    for x, y, _ in f.machines:
        assert any(max(abs(x - a), abs(y - b)) <= 5 for a, b in f.beacons)


def test_negative_coordinates_keep_vertical_pipe_branches(libraries):
    water = [(-3, y) for y in range(-20, 0)] + [(-4, -12)]
    f = SimpleNamespace(
        tech=libraries["space-age"],
        entities=[
            dict(name="pipe", x=x + 0.5, y=y + 0.5, fluid="water", direction=0) for x, y in water
        ],
        occupied=set(water),
        wires=[],
    )
    bury_runs(f, 6)
    assert f.occupied == {(int(e["x"] - 0.5), int(e["y"] - 0.5)) for e in f.entities}
    assert {(-3, -12), (-4, -12)} <= f.occupied
    assert len(f.entities) < len(water)


def test_production_area_penalizes_gaps_and_keeps_fixed_pins_separate(libraries):
    from factorio_eda.nauvis.area import regions

    machine = dict(name="electric-furnace", recipe="iron-plate", group="iron-plate", direction=0)
    entities = [
        dict(machine, x=-6.5, y=-0.5),
        dict(machine, x=1.5, y=-0.5),
        dict(name="transport-belt", group="iron-plate", x=6.5, y=-0.5, direction=4),
        dict(name="roboport", group="logistics", x=-3, y=-3, direction=0),
        dict(name="pumpjack", group="crude-oil", x=-15.5, y=10.5, direction=0),
    ]
    tech = libraries["space-age"]
    before = regions(tech, entities)
    assert before["core"]["area"] == 11 * 3
    assert before["core"]["occupied"] == 18 + 4  # Only one row of the roboport is inside.
    assert before["routed"]["area"] == 15 * 3
    assert before["site"]["area"] == measure(tech, entities, 0)["envelope"]
    entities[1]["x"] = 0.5
    after = regions(tech, entities)
    assert before["site"] == after["site"]
    assert before["core"]["occupied"] == after["core"]["occupied"]
    assert before["core"]["area"] > after["core"]["area"]
    assert before["core"]["fill"] < after["core"]["fill"]


def test_core_objective_can_favor_additional_belts_but_requires_qualification():
    reference = dict(
        name="original",
        passed=True,
        seed=77,
        rate=60,
        sinks=["red"],
        solids=100,
        occupied=100,
        build_items=100,
        envelope=1000,
        entities=100,
        core=600,
    )
    packed = dict(reference, name="packed", core=320, occupied=108, build_items=108)
    rejected = dict(packed, name="overloaded", core=310, passed=False)
    assert select([reference, packed, rejected], "core")[0] == packed
    assert select([reference, packed, rejected], "occupied")[0] == reference
