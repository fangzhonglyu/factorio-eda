"""Finite array discovery with contact choices deferred through placement."""

import json
from collections import Counter
from dataclasses import replace
from fractions import Fraction

import pytest

from benchmarks.periodic import PERIODIC
from benchmarks.tracks import furnaces
from benchmarks.transport import circuits, complete, science
from factorio_eda.blueprint import blueprint
from factorio_eda.database import Design
from factorio_eda.structures import discover
from factorio_eda.visualization import render_catalog


def verify_patch(cell, source, tech):
    """Reconstruct every origin from the saved basis, including incomplete rows."""
    i = cell.info
    p = i["periodic"]
    nx = 2 if i["mirror_x"] else 1
    ny = 2 if i["mirror_y"] or p["stagger"] else 1
    ox, oy = i["unit_origins"][0]
    origins = []
    for row, length in enumerate(p["row_lengths"]):
        for col in range(length):
            x, y = p["basis"][row % ny * nx + col % nx]
            origins.append(
                (ox + x + col // nx * p["vectors"][0][0], oy + y + row // ny * p["vectors"][1][1])
            )
    assert origins == i["unit_origins"]
    assert Counter(m for group in i["units"] for m in group) == Counter(
        m.id for m in source.implementation.machines
    )
    bound = [net for port in i["ports"] for link in port["bindings"] for net in link["original"]]
    assert Counter(bound + i["direct"]) == Counter(t.id for t in source.implementation.transfers)
    assert len({tuple(port["tile"]) for port in i["ports"]}) == i["terminal_tiles"]
    return cell.design.validate(tech)


def test_irregular_cut_and_reflected_reach(libraries):
    tech = libraries["base"]
    graph = furnaces(tech, 13)
    cs = complete(discover(graph, tech, PERIODIC))
    assert (cs[0].info["area"], cs[0].info["terminal_tiles"]) == (195, 26)
    c = next(c for c in cs if c.info["terminal_tiles"] == 2)
    assert c.info["area"] == 210
    assert c.info["periodic"]["row_lengths"] == [7, 6]
    assert {(delta["from"], delta["to"]) for delta in c.info["periodic"]["reach_changes"]} == {
        (1, 2),
        (2, 1),
    }
    assert c.design.problem.targets[0].per_minute == Fraction(975, 2)
    verify_patch(c, graph, tech)


def test_opposed_feeds_and_partial_termination(libraries):
    tech = libraries["base"]
    graph = furnaces(tech, 25)
    cs = complete(discover(graph, tech, PERIODIC))
    assert (cs[0].info["area"], cs[0].info["terminal_tiles"]) == (375, 10)
    c = next(c for c in cs if c.info["terminal_tiles"] == 4)
    assert c.info["area"] == 390
    assert c.info["periodic"]["row_lengths"] == [13, 12]
    assert c.info["contested_inputs"] == 0
    assert {t.per_minute for t in c.design.problem.targets} == {450, Fraction(975, 2)}
    assert {p["direction"] for p in c.info["ports"]} == {1, 3}
    for cell in cs:
        verify_patch(cell, graph, tech)


def test_science_pareto_front_stagger_and_grade(libraries, tmp_path):
    tech = libraries["space-age"]
    graph = science(tech, 4, quality="rare")
    catalog = discover(graph, tech, PERIODIC)
    cells = complete(catalog)
    assert {(54, 4), (60, 2)} <= {(c.info["area"], c.info["terminal_tiles"]) for c in cells}
    assert any(c.info["periodic"]["stagger"] for c in cells)
    for c in cells:
        a = verify_patch(c, graph, tech)
        assert all(p["quality"] == "rare" for p in c.info["ports"])
        arms = [e for e in blueprint(a, tech)["blueprint"]["entities"] if e.get("use_filters")]
        assert all(f["quality"] == "rare" for arm in arms for f in arm["filters"])
    catalog.write(tmp_path, tech)
    render_catalog(catalog, tech, tmp_path / "index.html")
    manifest = json.loads((tmp_path / "catalog.json").read_text())
    assert manifest["options"]["periodic"]
    stats = manifest["periodic_stats"]
    assert 0 < stats["routed"] <= stats["proposed"] <= 2 * PERIODIC.periodic_budget
    assert stats["capped_batches"] >= 1
    assert manifest["candidates"][0]["periodic"] == cells[0].info["periodic"]
    assert Design.load(tmp_path / "cell-001.json", tech) == cells[0].design
    assert '"row_lengths"' in (tmp_path / "index.html").read_text()


def test_periodic_uses_neither_solved_cells_nor_tracks(libraries, monkeypatch):
    import factorio_eda.structures as st

    def reject(*args, **kwargs):
        pytest.fail("A periodic proposal cannot depend on a pre-routed unit or track")

    monkeypatch.setattr(st, "_units", reject)
    monkeypatch.setattr(st, "runs", reject)
    tech = libraries["base"]
    d = science(tech, 4)
    opts = replace(PERIODIC, long_handed=False)
    cs = complete(discover(d, tech, opts))
    assert cs and all(c.info["long_inserters"] == 0 for c in cs)
    with pytest.raises(ValueError, match="one structure"):
        discover(d, tech, replace(opts, tracks=True))
    with pytest.raises(ValueError, match="positive"):
        discover(d, tech, replace(opts, periodic_budget=0))


def test_multi_machine_period(libraries):
    tech = libraries["base"]
    d = circuits(tech, 2)
    opts = replace(PERIODIC, dual_lane=True, long_handed=False, shared_pickups=False)
    c = complete(discover(d, tech, opts))[0]
    verify_patch(c, d, tech)
    assert c.info["direct_inserters"] == 12
    assert c.info["area"] == 198
    assert sum(p.per_minute for p in c.design.problem.targets) == 360
