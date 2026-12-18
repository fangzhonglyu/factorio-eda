"""Discover shapes from synthesized graphs, independently of hand-placed fixtures."""

import base64
import json
import zlib
from collections import Counter
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import networkx as nx
import pytest

from factorio_eda.blueprint import blueprint
from factorio_eda.database import Design, DesignError, PassInfo
from factorio_eda.database.routing import DIRECTIONS
from factorio_eda.problem import Problem
from factorio_eda.structures import Options, discover
from factorio_eda.synthesis import Options as SynthesisOptions
from factorio_eda.synthesis import remap, synthesize
from factorio_eda.visualization import render_catalog

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.fixture(scope="module")
def circuits(libraries):
    tech = libraries["base"]
    equipment = ("electric-mining-drill", "electric-furnace", "assembling-machine-2")
    source = synthesize(
        Problem.load(EXAMPLES / "two-outputs.json", tech),
        tech,
        SynthesisOptions(machines=equipment),
    )
    local = remap(source, tech, localize=("copper-cable",))
    return discover(source, tech), discover(local, tech)


def test_shared_and_dedicated_have_different_patterns(circuits):
    shared, dedicated = circuits
    assert shared.source.production == dedicated.source.production
    a, b = shared.candidates[0], dedicated.candidates[0]
    assert a.info["unit_counts"] == {"copper-cable": 3, "electronic-circuit": 2}
    assert a.info["area"] == 121
    assert a.info["direct_inserters"] == 6
    assert a.info["mean_utilization"] == "1"
    assert b.info["unit_counts"] == {"copper-cable": 2, "electronic-circuit": 1}
    assert b.info["mirror_y"] or b.info["mirror_x"]
    assert len(b.info["units"]) == 2
    assert b.info["mean_utilization"] == "5/6"
    for cell in (a, b):
        assert cell.info["internal_per_minute"] == "540"
        supplies = Counter()
        for port in cell.design.problem.supplies:
            supplies[port.name] += port.per_minute
        assert supplies == {"copper-plate": 270, "iron-plate": 180}
        assert sum(t.per_minute for t in cell.design.problem.targets) == 180
        assert all(t.name == "electronic-circuit" for t in cell.design.problem.targets)
        assert all(t.name != "copper-cable" for t in cell.design.problem.supplies)


def test_every_candidate_preserves_all_parent_flows(circuits, libraries):
    for catalog in circuits:
        original = {e.id: e for e in catalog.source.implementation.transfers}
        assert len(catalog.fallback) == 15
        assert set(catalog.fallback.values()) == {"resource constrained"}
        for c in catalog.candidates:
            c.design.validate(libraries["base"])
            info = c.info
            ids = [mid for unit in info["units"] for mid in unit]
            assert len(ids) == len(set(ids))
            assert set(ids) == {m.id for m in c.design.implementation.machines}
            inner = {e.id for e in original.values() if e.source in ids and e.destination in ids}
            cut = {e.id for e in original.values() if (e.source in ids) != (e.destination in ids)}
            assert inner == set(info["direct"])
            mapped = {e.id: e for e in c.design.implementation.transfers}
            assert all(mapped[k] == original[k] for k in inner)
            bindings = []
            for port in info["ports"]:
                x, y = port["tile"]
                dx, dy = DIRECTIONS[port["direction"]]
                sign = -1 if port["side"] == "in" else 1
                assert not (
                    0 <= x + dx * sign < info["width"] and 0 <= y + dy * sign < info["height"]
                )
                total = 0
                for b in port["bindings"]:
                    bindings.extend(b["original"])
                    local = mapped[b["local"]]
                    assert local.per_minute == sum(original[k].per_minute for k in b["original"])
                    assert all(original[k].material == local.material for k in b["original"])
                    assert local.material.quality == port["quality"]
                    total += local.per_minute
                assert total == Fraction(port["per_minute"]) <= 450
            assert sorted(bindings) == sorted(cut)


def test_array_power_coverage_and_lane_reservations(circuits, libraries):
    tech = libraries["base"]
    shared, _ = circuits
    grids = [c for c in shared.candidates if min(c.info["rows"], c.info["columns"]) > 1]
    assert any(
        c.info["unit_counts"] == {"copper-plate": 1} and len(c.info["units"]) == 8 for c in grids
    )
    for cell in grids + [shared.candidates[0]]:
        d = cell.design
        analysis = d.validate(tech)
        space = analysis.space
        poles = [k for k, p in space.prototypes.items() if p == "medium-electric-pole"]
        grid = nx.Graph()
        grid.add_nodes_from(poles)
        grid.add_edges_from((w.a, w.b) for w in d.routing.wires)
        assert nx.is_connected(grid)
        for name, proto in space.prototypes.items():
            pos = space.world[name]
            if tech.entities[proto]["type"] in {"assembling-machine", "inserter", "furnace"}:
                assert any(
                    abs(space.world[k].x2 - pos.x2) <= 6 and abs(space.world[k].y2 - pos.y2) <= 6
                    for k in poles
                )
        for channel in d.routing.channels:
            assert analysis.channel_loads[channel.id] <= channel.capacity_per_minute


def test_invalid_external_connection_and_reversed_arm(circuits, libraries):
    cell = circuits[0].candidates[0].design
    tech = libraries["base"]
    supply, *rest = cell.problem.supplies
    wrong = replace(supply, tile=(5, 5))
    with pytest.raises(DesignError, match="supply tile"):
        replace(cell, problem=replace(cell.problem, supplies=(wrong, *rest))).validate(tech)
    hand = next(e for e in cell.layout.placements if e.prototype == "fast-inserter")
    poses = tuple(
        replace(e, pose=replace(e.pose, turns=(e.pose.turns + 2) % 4)) if e == hand else e
        for e in cell.layout.placements
    )
    with pytest.raises(DesignError, match="pickup or drop"):
        replace(cell, layout=replace(cell.layout, placements=poses)).validate(tech)


def test_quality_sorted_by_exact_filters(libraries, tmp_path):
    tech = libraries["space-age"]
    problem = Problem.load(EXAMPLES / "space-age/graded-cable.json", tech)
    source = synthesize(
        problem,
        tech,
        SynthesisOptions(recipes=("copper-cable",), machines=("assembling-machine-3",)),
    )
    catalog = discover(source, tech)
    assert not catalog.fallback
    cell = catalog.candidates[0].design
    bp = blueprint(cell.validate(tech), tech)["blueprint"]
    filters = [e["filters"][0] for e in bp["entities"] if e.get("use_filters")]
    assert Counter(f["quality"] for f in filters) == {"normal": 2, "uncommon": 1, "rare": 1}
    assert all(f["name"] == "copper-cable" and f["comparator"] == "=" for f in filters)
    assert {t.quality: t.per_minute for t in cell.problem.targets} == {
        "normal": 180,
        "uncommon": 18,
        "rare": 2,
    }
    catalog.write(tmp_path, tech)
    manifest = json.loads((tmp_path / "catalog.json").read_text())
    assert manifest["technology"]["profile"] == "space-age"
    restore = Design.load(tmp_path / manifest["candidates"][0]["checkpoint"], tech)
    assert restore == cell
    encoded = (tmp_path / "first.txt").read_text().strip()
    assert json.loads(zlib.decompress(base64.b64decode(encoded[1:])))["blueprint"] == bp
    render_catalog(catalog, tech, tmp_path / "index.html")
    assert "Production cell" in (tmp_path / "index.html").read_text()


def test_other_recipe_and_bounds(libraries):
    tech = libraries["base"]
    p = Problem.load(EXAMPLES / "open.json", tech)
    p = replace(p, targets=(replace(p.targets[0], name="iron-gear-wheel", per_minute=30),))
    source = synthesize(p, tech)
    choices = discover(source, tech)
    assert choices.candidates[0].info["unit_counts"] == {"iron-gear-wheel": 1, "iron-plate": 2}
    bounded = discover(source, tech, Options(budget=1, variants=1))
    assert bounded.truncated
    assert all(len(c.info["direct"]) <= 1 for c in bounded.candidates)
    # The fallback is a graph cut, not a known recipe name or fixture orientation.
    renamed = tuple(
        replace(row, id="role" + str(i)) for i, row in enumerate(source.production.processes)
    )
    altered = source.with_stage(
        replace(source.production, processes=renamed), PassInfo("rename", "1")
    )
    rerun = discover(remap(altered, tech), tech)
    assert sorted(rerun.candidates[0].info["unit_counts"].values()) == [1, 2]
    assert rerun.candidates[0].info["internal_per_minute"] == "60"
    with pytest.raises(ValueError, match="mapped"):
        discover(altered, tech)
    with pytest.raises(ValueError, match="prototype"):
        discover(source, tech, Options(belt="iron-plate"))
    with pytest.raises(ValueError, match="reservation"):
        discover(source, tech, Options(arm_rate=0))


def test_no_candidates_is_not_infeasibility(libraries):
    tech = libraries["base"]
    p = Problem.load(EXAMPLES / "open.json", tech)
    p = replace(p, targets=(replace(p.targets[0], name="iron-ore", per_minute=30),))
    result = discover(synthesize(p, tech), tech)
    assert not result.candidates and list(result.fallback.values()) == ["resource constrained"]


def test_independently_metered_outputs(libraries):
    tech = libraries["base"]
    p = Problem.load(EXAMPLES / "two-outputs.json", tech)
    d = synthesize(p, tech)
    catalog = discover(d, tech, Options(separate_outputs=True, variants=1))
    first = catalog.candidates[0]
    assert first.info["contested_inputs"] == 0
    assert first.info["internal_per_minute"] == "684"
    assert [t.per_minute for t in first.design.problem.targets] == [90, 90]
    destinations = {e.id: e.destination for e in d.implementation.transfers}
    for cell in catalog.candidates:
        for port in cell.info["ports"]:
            original = {destinations[e] for b in port["bindings"] for e in b["original"]}
            assert len(original & {"north", "south"}) <= 1
