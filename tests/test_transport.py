"""Compare the same machine graphs across the surface and extended searches."""

import json
from collections import Counter
from dataclasses import replace
from fractions import Fraction
from itertools import product

import pytest

from benchmarks.transport import ADVANCED, circuits, complete, science
from factorio_eda.blueprint import blueprint
from factorio_eda.database import Design, DesignError, Material
from factorio_eda.problem import Problem, Target
from factorio_eda.structures import Options, discover
from factorio_eda.structures.search import Tap
from factorio_eda.structures.transport import assign_lanes, tunnel_path
from factorio_eda.synthesis import Options as Policy
from factorio_eda.synthesis import synthesize
from factorio_eda.visualization import scene


def test_smallest_dedicated_arm_cell(libraries):
    tech = libraries["base"]
    source = science(tech, 1)
    sizes = []
    for options in [Options(), Options(long_handed=True), Options(dual_lane=True), ADVANCED]:
        first = complete(discover(source, tech, options))[0]
        assert first.design.problem.targets[0].per_minute == 9
        sizes.append(first.info["area"])
    assert sizes == [35, 24, 21, 18]
    # Independent lower bound for this instance. One dimension needs the 3x3
    # machine, one adjacent arm, and a belt. The only smaller possible rectangle
    # is 3x5. Its three arm positions and three distinct belt tiles fill it
    # completely, leaving nowhere to put the required pole.
    assert [
        (x, y) for x, y in product(range(3, 7), repeat=2) if x <= y and y >= 5 and x * y < sizes[-1]
    ] == [(3, 5)]
    assert 9 + 3 + 3 + 1 > 3 * 5
    assert first.info["long_inserters"] and first.info["shared_belts"]
    d = first.design
    long = {p.id for p in d.layout.placements if p.prototype == "long-handed-inserter"}
    assert len(long) == 2
    assert all(c.capacity_per_minute == 60 for c in d.routing.channels if c.entity in long)
    # A short replacement cannot reach through the intervening live belt.
    altered = tuple(
        replace(p, prototype="fast-inserter") if p.id in long else p for p in d.layout.placements
    )
    with pytest.raises(DesignError, match="pickup or drop"):
        replace(d, layout=replace(d.layout, placements=altered)).validate(tech)


def test_two_inputs_on_the_same_tile_and_filters(libraries, tmp_path):
    tech = libraries["base"]
    c = complete(discover(science(tech, 1), tech, Options(dual_lane=True)))[0]
    a, b = c.design.problem.supplies
    assert a.tile == b.tile and a.name != b.name and {a.lane, b.lane} == {"left", "right"}
    for lane in (None, a.lane):
        with pytest.raises(ValueError, match="already assigned"):
            replace(c.design.problem, supplies=(a, replace(b, lane=lane))).validate(tech)
    wrong = replace(c.design.problem, supplies=(replace(a, lane=b.lane), replace(b, lane=a.lane)))
    with pytest.raises(DesignError, match="terminal lane"):
        replace(c.design, problem=wrong).validate(tech)
    path = tmp_path / "cell.json"
    c.design.write(path, tech)
    assert Design.load(path, tech) == c.design
    analysis = c.design.validate(tech)
    bp = blueprint(analysis, tech)["blueprint"]
    assert {e["filters"][0]["name"] for e in bp["entities"] if "filters" in e} == {a.name, b.name}
    mixed = next(
        e for e in scene(analysis, tech, "dual")["entities"] if len(e.get("lanes", {})) == 2
    )
    for port in (a, b):
        assert mixed["lanes"][port.lane]["name"] == port.name


def test_shared_pickup_reserves_one_arm_and_two_exact_filters(libraries):
    tech = libraries["base"]
    source = science(tech, 1)
    options = Options(shared_pickups=True, arm_rate=18)
    cell = complete(discover(source, tech, options))[0]
    d = cell.design
    assert cell.info["area"] == 15 and cell.info["shared_pickups"] == 1
    assert len({t.tile for t in d.problem.supplies}) == 1
    assert {t.lane for t in d.problem.supplies} == {"left", "right"}
    inputs = {
        e.id for e in d.implementation.transfers if e.destination == d.implementation.machines[0].id
    }
    routes = [p for p in d.routing.paths if p.transfer in inputs]
    assert len(routes) == 2 and routes[0].channels[-1] == routes[1].channels[-1]
    hand = routes[0].channels[-1]
    channel = next(c for c in d.routing.channels if c.id == hand)
    assert sum(p.per_minute for p in routes) == channel.capacity_per_minute == 18
    exported = blueprint(d.validate(tech), tech)["blueprint"]["entities"]
    assert sum(e["name"] == "fast-inserter" for e in exported) == 2
    (pickup,) = [e for e in exported if e.get("use_filters")]
    assert {(f["name"], f["quality"], f["comparator"]) for f in pickup["filters"]} == {
        (p.name, p.quality, "=") for p in d.problem.supplies
    }
    slower = complete(discover(source, tech, replace(options, arm_rate=17)))
    assert slower and all(c.info["shared_pickups"] == 0 for c in slower)


def test_only_compatible_taps_can_share():
    tap = Tap("a", "in", Material("a"), Fraction(9), 0, (0, 0))
    other = replace(tap, material=Material("b"))
    assert tap.can_share(other, 18)
    assert tap.can_share(replace(tap, material=Material("a", quality="rare")), 18)
    assert not tap.can_share(tap, 18)
    for change in (
        dict(owner="b"),
        dict(side="out"),
        dict(face=2),
        dict(arm=(0, 1)),
        dict(reach=2),
    ):
        assert not tap.can_share(replace(other, **change), 18)


def test_rare_ingredients_share_one_filtered_arm_per_machine(libraries):
    tech = libraries["space-age"]
    source = science(tech, 4, quality="rare")
    first = complete(discover(source, tech, Options(shared_pickups=True)))[0]
    assert first.info["shared_pickups"] == 4
    d = first.design
    assert all(p.quality == "rare" for p in (*d.problem.supplies, *d.problem.targets))
    entities = blueprint(d.validate(tech), tech)["blueprint"]["entities"]
    arms = [e["filters"] for e in entities if e.get("use_filters")]
    assert len(arms) == 4
    for filters in arms:
        assert {(f["name"], f["quality"], f["comparator"]) for f in filters} == {
            ("copper-plate", "rare", "="),
            ("iron-gear-wheel", "rare", "="),
        }


def test_mirrored_pairs_and_boundary_tradeoffs(libraries):
    tech = libraries["base"]
    source = science(tech, 4)
    choices = complete(discover(source, tech, Options(shared_pickups=True)))
    assert [(c.info["area"], c.info["terminal_tiles"]) for c in choices] == [
        (54, 4),
        (78, 3),
        (84, 2),
    ]
    best = choices[0]
    assert best.info["pitch"] == (None, 3)
    assert best.info["unit_origins"] == [(0, 0), (6, 0), (9, 0), (15, 0)]
    assert best.info["poles"] == 2 and len(best.design.routing.wires) == 1
    assert best.info["shared_pickups"] == 4
    for cell in choices:
        d = cell.design
        assert (
            len({t.tile for t in (*d.problem.targets, *d.problem.supplies)})
            == cell.info["terminal_tiles"]
        )
        assert sum(t.per_minute for t in d.problem.targets) == 36
        assert all(t.quality == "normal" for t in d.problem.supplies)
        d.validate(tech)


def test_old_whole_tile_checkpoint_migrates(libraries, tmp_path):
    tech = libraries["base"]
    d = complete(discover(science(tech, 1), tech))[0].design
    f = tmp_path / "old.json"
    d.write(f, tech)
    raw = json.loads(f.read_text())
    raw["schema"] = 2
    for t in raw["problem"]["targets"] + raw["problem"]["supplies"]:
        del t["lane"]
    f.write_text(json.dumps(raw))
    assert Design.load(f, tech) == d


def test_reflection_changes_drop_lane_and_keeps_quality(libraries):
    a = Tap("source", "out", Material("item"), Fraction(10), 0, (0, 0))
    b = replace(a, owner="other", material=Material("item", quality="rare"))
    assert assign_lanes([a, b], 1) is None
    b = replace(b, face=2)
    assert assign_lanes([a, b], 1) == {a: "left", b: "right"}
    assert assign_lanes([a, b], 3) == {a: "right", b: "left"}
    assert assign_lanes([a, b, replace(a, side="in")], 1) is None


def test_tunnel_reach_and_visible_stops():
    path = [(i, 0) for i in range(10)]
    blocks = set(path[3:7])
    assert tunnel_path(path, blocks, set(), 4) is None
    exposed, ends = tunnel_path(path, blocks, set(), 5)
    assert ends == {(2, 0): "input", (7, 0): "output"}
    assert exposed == path[:3] + path[7:]
    assert tunnel_path(path, blocks, {(2, 0)}, 5) is None
    assert tunnel_path(path, blocks, {(4, 0)}, 5) is None
    assert tunnel_path(path, {path[1]}, set(), 5) is None
    assert tunnel_path(path, {path[3], path[5]}, set(), 5)[1] == {
        path[2]: "input",
        path[6]: "output",
    }


def test_generated_crossings_and_repeated_pitch(libraries):
    tech = libraries["base"]
    source = science(tech, 4)
    baseline = complete(discover(source, tech))[0]
    tunneled = complete(discover(source, tech, Options(underground=True)))[0]
    packed = complete(discover(source, tech, ADVANCED))[0]
    assert [c.info["area"] for c in [baseline, tunneled, packed]] == [125, 117, 72]
    assert all(
        sum(t.per_minute for t in c.design.problem.targets) == 36
        for c in [baseline, tunneled, packed]
    )
    assert tunneled.info["underground_pairs"] == 2
    assert Counter(p.underground for p in tunneled.design.layout.placements if p.underground) == {
        "input": 2,
        "output": 2,
    }
    assert len(packed.info["units"]) == 4
    assert packed.info["long_inserters"] == 8
    assert packed.info["shared_belts"] == 2


def test_all_features_in_one_cell(libraries):
    tech = libraries["base"]
    source = circuits(tech, 1)
    cells = complete(discover(source, tech, replace(ADVANCED, variants=12)))
    assert cells[0].info["area"] == 99
    c = next(
        c
        for c in cells
        if all(c.info[k] for k in ("long_inserters", "underground_pairs", "shared_belts"))
    )
    d = c.design
    assert sum(t.per_minute for t in d.problem.targets) == 180
    assert c.info["underground_pairs"] == 2
    assert c.info["long_inserters"] == 2
    assert c.info["shared_belts"] == 2
    assert len(d.implementation.machines) == 5
    d.validate(tech)


def test_repeated_circuits_use_separate_lanes_for_input_and_output(libraries):
    tech = libraries["base"]
    c = complete(
        discover(circuits(tech, 4), tech, Options(belt="express-transport-belt", dual_lane=True))
    )[0]
    d = c.design
    assert len(c.info["units"]) == 4
    assert c.info["area"] == 396
    (output,) = d.problem.targets
    iron = next(t for t in d.problem.supplies if t.name == "iron-plate")
    assert {output.lane, iron.lane} == {"left", "right"}
    assert output.per_minute == 720
    assert all(
        ch.capacity_per_minute == 1350 for ch in d.routing.channels if ch.kind in ("left", "right")
    )


def test_both_lanes_feed_one_high_volume_ingredient(libraries):
    tech = libraries["base"]
    fast = Options(dual_lane=True, belt="fast-transport-belt")
    cell = complete(discover(circuits(tech, 4), tech, fast))[0]
    copper = [p for p in cell.info["ports"] if p["material"] == "copper-plate"]
    assert len(copper) == 2 and copper[0]["tile"] == copper[1]["tile"]
    assert {p["lane"] for p in copper} == {"left", "right"}
    assert all(p["per_minute"] == "540" for p in copper)
    assert len({b["machine"] for p in copper for b in p["bindings"]}) == 12
    assert cell.info["area"] == 396 and cell.info["terminal_tiles"] == 3
    assert cell.design.problem.targets[0].per_minute == 720
    cell.design.validate(tech)


def test_lane_balancer_preserves_parallel_arm_binding():
    a = Tap("a", "in", Material("a"), Fraction(60), 0, (0, 0))
    b = replace(a, arm=(1, 0))
    assert assign_lanes([a, b], 1, 100) is None
    c = replace(b, owner="b")
    assert assign_lanes([a, c], 1, 100) == {a: "left", c: "right"}
    assert assign_lanes([a, c], 1, 59) is None
    # Greedy assignment yields 17 and 13. A feasible 15/15 split exists.
    taps = [
        replace(a, owner=str(r), rate=Fraction(r), arm=(j, 0))
        for j, r in enumerate((8, 7, 6, 5, 4))
    ]
    lanes = assign_lanes(taps, 1, 15)
    assert sum(t.rate for t in taps if lanes[t] == "left") == 15


def test_split_does_not_duplicate_parallel_arm_demand(libraries):
    tech = libraries["base"]
    p = Problem(
        "nauvis",
        60,
        60,
        (),
        (),
        (Target("sink", "item", "inserter", 360, (59, 0)),),
        tuple(
            Target(q["name"], "item", q["name"], 360, (0, i))
            for i, q in enumerate(tech.recipes["inserter"]["ingredients"])
        ),
    )
    d = synthesize(p, tech, Policy(recipes=("inserter",), machines=("assembling-machine-2",)))
    catalog = discover(d, tech, Options(long_handed=True))
    assert catalog.candidates
    for c in catalog.candidates:
        ids = [
            key for port in c.info["ports"] for link in port["bindings"] for key in link["original"]
        ]
        assert len(set(ids)) == len(ids)
