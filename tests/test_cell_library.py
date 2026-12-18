"""The studio library is independent of design choices and the selected order."""

import json
from pathlib import Path

from factorio_eda.nauvis import policy
from factorio_eda.problem import Problem
from factorio_eda.structures import discover
from factorio_eda.synthesis import Options, synthesize
from factorio_eda.visualization import cells, staged, studio
from factorio_eda.visualization.design import catalog


def test_nauvis_templates_group_by_layout_without_a_design(libraries):
    tech = libraries["space-age"]
    library = cells.templates(tech, catalog(tech))
    rows = library["cells"]
    assert {"row", "fluid", "paired", "refinery"} <= {c["kind"] for c in rows}
    assert len({c["id"] for c in rows}) == len(rows)
    assert all(c["entities"] and c["width"] and c["height"] for c in rows)
    assert any({"iron-plate", "copper-plate"} <= set(c.get("recipes", ())) for c in rows)
    assert any("electronic-circuit" in c.get("recipes", ()) for c in rows)
    assert json.loads(json.dumps(library))["templates"]


def test_discovery_browser_reads_catalogs_and_graded_ports(libraries, tmp_path):
    tech = libraries["space-age"]
    directory = tmp_path / "technology" / tech.profile
    directory.mkdir(parents=True)
    tech.write(directory / "library.json")
    problem = Problem.load(Path("examples/space-age/graded-cable.json"), tech)
    source = synthesize(
        problem,
        tech,
        Options(recipes=("copper-cable",), machines=("assembling-machine-3",)),
    )
    discovered = discover(source, tech)
    for name in ("library-a", "library-b"):
        discovered.write(tmp_path / "structures" / name, tech)
    (tmp_path / "structures/library-b/cell-001.json").write_text("{")
    catalogs = list(cells.discovered(tmp_path))
    assert [lib["name"] for lib in catalogs] == ["library-a", "library-b"]
    assert len(catalogs[1]["cells"]) == len(discovered.candidates) - 1
    rows = catalogs[0]["cells"]
    assert len(rows) == len(discovered.candidates)
    assert rows[0]["outputs"] == {
        "copper-cable": 180,
        "copper-cable#uncommon": 18,
        "copper-cable#rare": 2,
    }
    assert rows[0]["inputs"] == {"copper-plate": 100}
    assert len(rows[0]["entities"]) == len(discovered.candidates[0].design.layout.placements)
    assert len(rows[0]["ports"]) == 4


def test_research_icons_follow_installed_mods_and_prerequisites(libraries, tmp_path, monkeypatch):
    tech = libraries["space-age"]
    art = tmp_path / "data" / "base" / "graphics"
    monkeypatch.setattr(studio, "data_roots", lambda engine: [engine / "data"])
    icons = art / "technology"
    icons.mkdir(parents=True)
    (icons / "automation-1.png").touch()
    assert studio.research_icons(tech, tmp_path) == {"automation": icons / "automation-1.png"}
    graph = {t["name"]: t for t in policy.catalog(tech)["technologies"]}
    assert "automation-science-pack" in graph["automation"]["prerequisites"]
    assert "assembling-machine-1" in graph["automation"]["unlocks"]
    assert all(p in graph for t in graph.values() for p in t["prerequisites"])


def test_explicit_beacon_switch_survives_routing_and_refinement(libraries, tmp_path, monkeypatch):
    monkeypatch.setattr(staged, "DESIGNS", tmp_path)
    terrain = dict(seed=76, radius=144, peaceful=True, water=[], cliffs=[], nests=[], resources={})
    settings = dict(
        map={"terrain": terrain},
        planning={"targets": {"iron-plate": 600}, "inputs": {"iron-ore": None}},
        synthesis={"beacons": "off"},
        placement={"iterations": 2000},
    )
    order = dict(stage="map", until="refinement", settings=settings)
    key = staged.create(order, catalog(libraries["space-age"]))
    staged.run(staged.directory(key), None)
    state = staged.status(key)
    assert state["state"] == "complete", state.get("message")
    result = state["results"]
    assert result["synthesis"]["effective"]["beacons"] == "off"
    assert result["synthesis"]["modules"]
    assert "beacon" not in result["synthesis"]["buildings"]
    for stage in ("placement", "routing", "refinement"):
        assert result[stage]["stats"]["beacons"] == 0
