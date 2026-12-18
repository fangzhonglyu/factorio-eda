"""Check parent identity, physical connection legality and reopening of composed blocks."""

import json
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import networkx as nx
import pytest

from factorio_eda.composition import (
    Options,
    compose,
    exact_covers,
    index_cells,
    interface,
    load_cells,
)
from factorio_eda.database import Material
from factorio_eda.problem import Problem
from factorio_eda.structures import Options as Search
from factorio_eda.structures import discover
from factorio_eda.structures.groups import Network
from factorio_eda.structures.seams import Link, reserve
from factorio_eda.structures.search import Tap
from factorio_eda.synthesis import Options as Policy
from factorio_eda.synthesis import synthesize

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
SMALL = Options(variants=1, beam=1, budget=200)


def inserter(tech, grade="normal"):
    p = Problem.load(EXAMPLES / "composition/inserter.json", tech)
    if grade != "normal":
        p = replace(
            p,
            quality_cap=grade,
            targets=tuple(replace(t, quality=grade) for t in p.targets),
            supplies=tuple(replace(t, quality=grade) for t in p.supplies),
        )
    d = synthesize(
        p,
        tech,
        Policy(
            recipes=(
                "copper-plate",
                "copper-cable",
                "electronic-circuit",
                "iron-gear-wheel",
                "inserter",
            ),
            machines=("electric-furnace", "assembling-machine-2"),
        ),
    )
    return discover(d, tech, Search(max_machines=1))


def check_parent(cell, parent, tech):
    d = cell.design
    analysis = d.validate(tech)
    selected = Counter(m.id for m in d.implementation.machines)
    assert selected == Counter(m for group in cell.info["units"] for m in group)
    original = {e.id: e for e in parent.implementation.transfers}
    inner = {k for k, e in original.items() if e.source in selected and e.destination in selected}
    cut = {k for k, e in original.items() if (e.source in selected) != (e.destination in selected)}
    local = {e.id: e for e in d.implementation.transfers}
    assert all(local[k] == original[k] for k in inner)
    assert inner == set(cell.info["direct"]) | set(cell.info["block"]["belt_transfers"])
    pins = cell.info["ports"]
    assert Counter(k for p in pins for link in p["bindings"] for k in link["original"]) == Counter(
        cut
    )
    for p in pins:
        x, y = p["approach"]
        assert not (0 <= x < d.problem.width and 0 <= y < d.problem.height)
        assert sum(Fraction(v) for v in p["lane_loads"].values()) == Fraction(p["per_minute"])
        assert max(Fraction(v) for v in p["lane_loads"].values()) <= Fraction(p["lane_capacity"])
    assert all(analysis.channel_loads[c.id] <= c.capacity_per_minute for c in d.routing.channels)
    power = nx.Graph()
    power.add_nodes_from(
        k for k, v in analysis.space.prototypes.items() if v == "medium-electric-pole"
    )
    power.add_edges_from((w.a, w.b) for w in d.routing.wires)
    assert nx.is_connected(power)


def test_cover_excludes_overlap_and_reports_missing_cells(libraries):
    tech = libraries["base"]
    catalog = inserter(tech)
    net = Network(catalog.source.validate(tech), tech)
    members = set(net.graph)
    lib = index_cells(net, catalog.candidates, members)
    assert len(lib) == 5
    assert not exact_covers(lib, members, replace(SMALL, max_cells=4))
    (cover,) = exact_covers(lib, members, SMALL)
    assert Counter(k for group in cover.groups for k in group) == Counter(members)
    with pytest.raises(ValueError, match="No cell covers"):
        exact_covers({}, members, SMALL)
    damaged = deepcopy(catalog.candidates[0])
    damaged.info["ports"][0]["bindings"][0]["original"] = ["invalid"]
    with pytest.raises(ValueError, match="Incorrect parent binding"):
        interface(net, damaged, "corrupt")


@pytest.mark.parametrize("profile,quality", [("base", "normal"), ("space-age", "rare")])
def test_five_leaf_cells_with_direct_and_shared_connections(libraries, profile, quality):
    tech = libraries[profile]
    catalog = inserter(tech, quality)
    result = compose(catalog.source, tech, catalog.candidates, SMALL)
    first = result.candidates[0]
    assert len(first.info["units"]) == 5
    assert {j["method"] for j in first.info["block"]["joins"]} == {"belt", "direct"}
    assert all(t.material.quality == quality for t in first.design.implementation.transfers)
    assert first.design.problem.targets[0].per_minute == 5
    check_parent(first, catalog.source, tech)


def test_exact_partition_and_recursive_stitch(libraries, tmp_path):
    tech = libraries["base"]
    policy = Policy(machines=("electric-mining-drill", "electric-furnace", "assembling-machine-2"))
    d = synthesize(Problem.load(EXAMPLES / "two-outputs.json", tech), tech, policy)
    cat = discover(d, tech)
    net = Network(d.validate(tech), tech)
    lib = index_cells(net, cat.candidates, set(net.graph))
    covers = exact_covers(lib, set(net.graph), SMALL)
    assert len(covers) >= 2
    assert len({c.groups for c in covers}) == len(covers)
    assert all(
        Counter(mid for group in c.groups for mid in group) == Counter(set(net.graph))
        for c in covers
    )
    ids = [k for k in net.graph if net.machines[k].operation != "copper-plate"]
    opts = Options(max_cells=2, beam=2)
    first = compose(d, tech, cat.candidates, opts, members=ids)
    first.write(tmp_path, tech)
    assert (tmp_path / "block-001.txt").read_text().startswith("0e")
    assert "Internal connections" in (tmp_path / "index.html").read_text()
    partial = load_cells(tmp_path, d, tech)
    assert partial[0].design == first.candidates[0].design
    check_parent(partial[0], d, tech)
    result = compose(d, tech, partial + cat.candidates, opts)
    assert len(result.report["outside_scope"]) == 15
    best = result.candidates[0]
    assert len(best.design.implementation.machines) == 18
    assert len(best.info["block"]["joins"]) == 2
    assert len(best.info["block"]["belt_transfers"]) == 16
    assert {
        tuple(p["outside"]): p["per_minute"] for p in best.info["ports"] if p["side"] == "out"
    } == {("north",): "90", ("south",): "90"}
    check_parent(best, d, tech)
    result.write(tmp_path / "nested", tech)
    data = json.loads((tmp_path / "nested/catalog.json").read_text())
    assert data["status"] == "routed"


def test_shared_seam_checks_segment_loads_and_physical_drop_lane(libraries):
    eq = Search(dual_lane=True, belt="transport-belt").equipment(libraries["base"])
    item = Material("iron-plate")

    def route(name, x, y):
        a = Tap(name, "out", item, Fraction(300), 2, (x, -1))
        b = Tap(name + "-sink", "in", item, Fraction(300), 0, (y, 1))
        return Link(name, a, b, 1, Fraction(300))

    one = route("a", 0, 2)
    two = route("b", 1, 3)
    assert one.lane == "right"
    assert reserve((one, two), eq) is None
    assert reserve((one, route("c", 3, 5)), eq) is not None
    assert (
        reserve(
            (
                replace(
                    one, sink=replace(one.sink, material=Material("iron-plate", quality="rare"))
                ),
            ),
            eq,
        )
        is None
    )
    with pytest.raises(ValueError, match="does not run"):
        replace(one, turns=3).path()
