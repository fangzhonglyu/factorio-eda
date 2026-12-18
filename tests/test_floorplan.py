"""End-to-end parent conservation, physical routes and placement search limits."""

import json
from collections import Counter
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import networkx as nx
import pytest

from benchmarks.factory import EQUIPMENT
from factorio_eda.blueprint import blueprint
from factorio_eda.database import Design, DesignError
from factorio_eda.floorplan import Options, solve
from factorio_eda.floorplan.model import End, Flow, Net, Pin
from factorio_eda.floorplan.router import astar, branch_groups, route
from factorio_eda.problem import Problem, Rect
from factorio_eda.structures import discover
from factorio_eda.structures.search import tiles
from factorio_eda.synthesis import Options as Policy
from factorio_eda.synthesis import synthesize


def test_directional_tunnel_reservations():
    p = Problem("nauvis", 10, 3, (), (), ())
    wall = {(5, y) for y in range(3)}
    a, b = Pin((0, 1), 1), Pin((9, 1), 1)
    assert astar(p, a, b, wall, set(), set(), 0) is None
    assert astar(p, a, b, wall, wall, set(), 5) is None
    path, _ = astar(p, a, b, wall, set(), set(), 5)
    assert [s.role for s in path if s.role] == ["input", "output"]
    assert not {s.tile for s in path} & wall
    buried = {((5, y), 1) for y in range(3)}
    assert astar(p, Pin(b.tile, 3), Pin(a.tile, 3), wall, set(), buried, 5) is None
    assert astar(p, a, b, wall, set(), {((5, y), 0) for y in range(3)}, 5)


def test_splitter_checks_each_lane_and_balances():
    a, b, c = [End(None, Pin(p, -1)) for p in ((0, 4), (15, 1), (15, 7))]
    f = Flow("x", Fraction(45), "left", (), ())
    one, two = Net(a, b, [f]), Net(a, c, [f])
    assert branch_groups([one, two]) == [(a, (0, 1), False)]
    for bad in (replace(f, rate=46), replace(f, lane="right")):
        with pytest.raises(ValueError, match="equal per-lane"):
            branch_groups([one, Net(a, c, [bad])])
    assert branch_groups([one, Net(c, b, [f])]) == [(b, (0, 1), True)]
    p = Problem("nauvis", 16, 10, (Rect(6, 0, 2, 10),), (), ())
    assert route(p, (), (), [one, two], 5) is None


@pytest.fixture(scope="module")
def two_outputs(libraries):
    tech = libraries["base"]
    source = synthesize(
        Problem.load(Path("examples/two-outputs.json"), tech), tech, Policy(machines=EQUIPMENT)
    )
    cells = discover(source, tech).candidates
    options = Options(covers=1, variants=1)
    return tech, source, cells, options, solve(source, tech, cells, options)


def test_full_layout_preserves_the_parent_and_connects_power(two_outputs, tmp_path):
    tech, source, cells, opts, result = two_outputs
    d = result.design
    assert d.problem == source.problem
    assert d.production == source.production and d.implementation == source.implementation
    assert d.seed == opts.seed
    a = d.validate(tech)
    assert len(d.implementation.machines) == 33
    assert len(d.problem.supplies) == 0
    assert result.report["selected"]["splitters"] == 3
    assert result.report["selected"]["tunnels"] > 0
    assert result.report["selected"]["cost"] < result.report["greedy_cost"]
    assert len([g for g in d.layout.groups if not g.parent]) == 5
    assert any(g.parent for g in d.layout.groups)
    delivered = Counter()
    for e in d.implementation.transfers:
        if e.destination in {"north", "south"}:
            delivered[e.destination] += e.per_minute
    assert delivered == {"north": 90, "south": 90}
    power = nx.Graph()
    power.add_nodes_from(k for k, v in a.space.prototypes.items() if v == "medium-electric-pole")
    power.add_edges_from((w.a, w.b) for w in d.routing.wires)
    assert nx.is_connected(power)
    assert all(a.channel_loads[c.id] <= c.capacity_per_minute for c in d.routing.channels)
    greedy = solve(source, tech, cells, replace(opts, iterations=0))
    assert result.report["greedy_cost"] == greedy.report["selected"]["cost"]
    again = solve(source, tech, cells, opts)
    assert again.design == d and again.report == result.report
    result.write(tmp_path, tech)
    assert Design.load(tmp_path / "factory.json", tech) == d
    assert json.loads((tmp_path / "report.json").read_text())["status"] == "routed"
    assert (tmp_path / "blueprint.txt").read_text().startswith("0e")


def test_wrong_splitter_orientation_fails(two_outputs):
    tech, _, _, _, result = two_outputs
    d = result.design
    p = next(p for p in d.layout.placements if p.prototype == "splitter")
    changed = replace(p, pose=replace(p.pose, turns=(p.pose.turns + 2) % 4))
    layout = replace(
        d.layout, placements=tuple(changed if q == p else q for q in d.layout.placements)
    )
    with pytest.raises(DesignError, match="splitter"):
        replace(d, layout=layout).validate(tech)


def test_valley_routes_through_gap(libraries):
    tech = libraries["base"]
    source = synthesize(
        Problem.load(Path("examples/valley.json"), tech), tech, Policy(machines=EQUIPMENT)
    )
    cells = discover(source, tech).candidates
    result = solve(source, tech, cells, Options(covers=1, variants=2))
    a = result.design.validate(tech)
    for b in source.problem.blocked:
        assert not set(tiles(b)).intersection(a.space.occupancy)
    for x in range(42, 54):
        assert any((x, y) in a.space.occupancy for y in range(29, 35))
    assert result.report["greedy_cost"] is None


@pytest.mark.parametrize("rare", [False, True])
def test_fixed_terminals_merge_and_grade(libraries, rare):
    tech = libraries["space-age" if rare else "base"]
    if rare:
        p = Problem.load(Path("examples/space-age/rare-circuits.json"), tech)
        policy = Policy(
            recipes=("copper-cable", "electronic-circuit"), machines=("assembling-machine-2",)
        )
    else:
        p = Problem.load(Path("examples/composition/merge.json"), tech)
        policy = Policy(recipes=("iron-plate",), machines=("electric-furnace",))
    source = synthesize(p, tech, policy)
    cells = discover(source, tech).candidates
    result = solve(source, tech, cells, Options(max_cells=1))
    assert result.report["selected"]["splitters"] == (2 if rare else 1)
    a = result.design.validate(tech)
    assert all(t.tile in a.space.occupancy for t in (*p.supplies, *p.targets))
    if rare:
        entities = blueprint(a, tech)["blueprint"]["entities"]
        assert all(e["recipe_quality"] == "rare" for e in entities if "recipe" in e)
        assert all(e.material.quality == "rare" for e in result.design.implementation.transfers)
    else:
        broken = replace(source, problem=replace(p, blocked=(Rect(10, 0, 3, p.height),)))
        failed = solve(broken, tech, cells, Options(max_cells=1, iterations=40, retries=1))
        assert failed.design is None and failed.report["status"] == "search exhausted"
