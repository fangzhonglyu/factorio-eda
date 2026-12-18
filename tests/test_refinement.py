"""Check post-route edits on actual material ports and technology data."""

import json
from copy import deepcopy
from math import hypot

import networkx as nx
import pytest

from factorio_eda.nauvis import checkpoint, stages
from factorio_eda.nauvis.belts.audit import trace
from factorio_eda.nauvis.belts.compact import path_length
from factorio_eda.nauvis.belts.path import Net
from factorio_eda.nauvis.belts.power import POLE
from factorio_eda.nauvis.belts.trim import align_routes, turns
from factorio_eda.nauvis.plan import Factory


def terrain():
    return dict(seed=71, radius=96, peaceful=True, water=[], cliffs=[], nests=[], resources={})


def routed(tech, rate=60):
    def send(*_):
        pass

    settings = stages.DEFAULT_SETTINGS
    _, f = stages.plan(
        tech, {"iron-gear-wheel": rate}, terrain(), send, inputs={"iron-plate": None}
    )
    stages.synthesis(f, settings["synthesis"], send)
    stages.floorplan(f, settings["floorplan"], send)
    stages.place(f, dict(settings["placement"], iterations=100), send)
    stages.route(f, settings["routing"], send)
    return f


def test_refinement_substages_replay_and_power(libraries):
    tech = libraries["space-age"]
    f = routed(tech)
    expected = trace(f)["pickups"]
    commands = []
    stages.refine(
        f,
        dict(
            stages.DEFAULT_SETTINGS["refinement"], aesthetic=True, downgrade=True, generation=True
        ),
        lambda kind, data: commands.append((kind, data)),
    )
    assert [data for kind, data in commands if kind == "substage"] == [
        dict(id=k, state=state)
        for k in ("cleanup", "aesthetic", "downgrade", "power")
        for state in ("running", "complete")
    ]
    events = {e["kind"]: e for e in f.generation["events"]}
    assert len(events["cleanup"]["remove"]) == f.refinement["removed"] == 2
    assert len(events["downgrade"]["remove"]) == f.refinement["downgraded"] == 1
    assert events["downgrade"]["add"][0][0] == "assembling-machine-2"
    reports = [data for kind, data in commands if kind == "refinement_stats"]
    assert len(reports) == 4 and reports[-1] == f.refinement
    assert reports[0]["downgrades"] == [] and "power" not in reports[2]
    (change,) = reports[2]["downgrades"]
    assert change["recipe"] == "iron-gear-wheel" and change["count"] == 1
    assert change["before"]["machine"] == "assembling-machine-3"
    assert change["after"]["machine"] == "assembling-machine-2"
    assert change["before"]["modules"] == change["after"]["modules"]
    (replacement,) = f.refinement["downgrades"]
    assert replacement["recipe"] == "iron-gear-wheel"
    assert replacement["count"] == 1
    assert replacement["before"]["machine"] == "assembling-machine-3"
    assert replacement["after"]["machine"] == "assembling-machine-2"
    result = checkpoint.restore(json.loads(json.dumps(checkpoint.dump(f))), tech, f.terrain)
    assert trace(result)["pickups"] == expected
    assert result.power is None
    report = result.refinement["power"]
    assert report["peakKW"] == report["panels"] * 60
    assert report["averageKW"] == report["panels"] * 42
    assert report["storageMJ"] == report["accumulators"] * 5
    assert all(-96 <= x < 96 and -96 <= y < 96 for x, y in result.occupied)
    assert report["averageKW"] == report["panels"] * 42
    assert report["storageMJ"] == report["accumulators"] * 5
    assert report["peakKW"] * 0.7 >= report["loadKW"] > 0
    assert report["accumulators"] * 5000 >= report["peakKW"] * 71
    poles = {i: e for i, e in enumerate(result.entities, 1) if e["name"] == POLE}
    assert len(poles) == report["poles"]
    grid = nx.Graph()
    grid.add_nodes_from(poles)
    grid.add_edges_from(result.wires)
    assert nx.is_tree(grid)
    for a, b in result.wires:
        dx, dy = (poles[a][k] - poles[b][k] for k in ("x", "y"))
        assert hypot(dx, dy) <= tech.entities[POLE]["maximum_wire_distance"]
    for device in result.entities:
        if device["name"] in ("solar-panel", "accumulator"):
            assert any(
                max(abs(device[k] - p[k]) for k in ("x", "y")) <= 3.5 for p in poles.values()
            )


def test_tight_machine_and_disabled_options_are_preserved(libraries):
    f = routed(libraries["space-age"], 120)
    expected = trace(f)["belt_entities"]
    stages.refine(
        f,
        dict(stages.DEFAULT_SETTINGS["refinement"], cleanup=False, downgrade=True),
        lambda *_: None,
    )
    assert f.power is not None and f.refinement["power"]["panels"] == 0
    assert f.refinement["removed"] == f.refinement["downgraded"] == 0
    assert next(e["name"] for e in f.entities if "recipe" in e) == "assembling-machine-3"
    assert trace(f)["belt_entities"] == expected


def test_locked_solar_rejection_keeps_routed_checkpoint(libraries):
    f = routed(libraries["space-age"])
    f.policy["locked"] = ["solar-energy"]
    before = deepcopy(checkpoint.dump(f))
    with pytest.raises(ValueError, match="solar-panel"):
        stages.refine(
            f,
            dict(stages.DEFAULT_SETTINGS["refinement"], generation=True),
            lambda *_: None,
        )
    assert checkpoint.dump(f) == before


def test_aesthetic_pass_slides_parallel_segment_at_constant_length(libraries):
    f = Factory(libraries["space-age"], terrain(), 60, targets={"iron-plate": 60})
    first = tuple(
        [(x, 0, 1, None) for x in range(4)]
        + [(4, y, 2, None) for y in range(4)]
        + [(x, 4, 1, None) for x in range(4, 10)]
    )
    second = tuple((x, 5, 1, None) for x in range(10))
    paths = [first, second]
    nets = [Net("iron-plate", p[0][:3], p[-1][:3]) for p in paths]
    new, unchanged = align_routes(f, nets, paths)
    assert unchanged == second
    assert (1, 4, 1, None) in new
    assert new[0] == first[0] and new[-1] == first[-1]
    assert path_length(new) == path_length(first)
    f.blocked.update((x, 2) for x in range(4))
    assert align_routes(f, nets, paths) == paths


def test_belt_cleanup_brings_an_isolated_dogleg_closer_to_production(libraries):
    f = Factory(libraries["space-age"], terrain(), 60, targets={"iron-plate": 60})
    f.place("electric-furnace", 0, 8, recipe="iron-plate")
    path = tuple(
        [(x, 0, 1, None) for x in range(6)]
        + [(6, y, 2, None) for y in range(4)]
        + [(x, 4, 1, None) for x in range(6, 10)]
    )
    net = Net("iron-plate", path[0][:3], path[-1][:3])
    (new,) = align_routes(f, [net], [path])
    assert path_length(path) == path_length(new) and turns(new) <= turns(path)
    assert sum(x + 8 - y for x, y, *_ in new) < sum(x + 8 - y for x, y, *_ in path)


def test_belt_cleanup_prefers_nearer_core_and_rejects_extra_turns(libraries):
    from factorio_eda.nauvis.belts.trim import turns

    f = Factory(libraries["space-age"], terrain(), 60, targets={"iron-plate": 60})
    f.entities.append(
        dict(name="assembling-machine-3", recipe="iron-gear-wheel", x=0.5, y=10.5, direction=0)
    )
    route = tuple(
        [(x, 0, 1, None) for x in range(7)]
        + [(7, y, 2, None) for y in range(4)]
        + [(x, 4, 1, None) for x in range(7, 12)]
    )
    net = Net("iron-plate", route[0][:3], route[-1][:3])
    (improved,) = align_routes(f, [net], [route])

    def distance(path):
        return sum(abs(x) + abs(10 - y) for x, y, _, _ in path)

    assert distance(improved) < distance(route)
    assert turns(improved) <= turns(route)
    assert path_length(improved) == path_length(route)
    assert (improved[0], improved[-1]) == (route[0], route[-1])
