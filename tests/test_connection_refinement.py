"""Physical cleanup must preserve fluid sockets, belts, material rates and copper wires."""

import os
from copy import deepcopy
from pathlib import Path

import pytest

from factorio_eda.nauvis import stages as nauvis
from factorio_eda.nauvis.belts.audit import trace
from factorio_eda.nauvis.belts.connections import align_pipes, prune_pipes
from factorio_eda.nauvis.belts.routes import BELT
from factorio_eda.nauvis.pipes import bury_runs
from factorio_eda.nauvis.plan import Factory
from factorio_eda.nauvis.stages import DEFAULT_SETTINGS
from factorio_eda.vulcanus import stages
from factorio_eda.vulcanus.verify import verify


def board(tech, **values):
    terrain = dict(radius=64, water=[], cliffs=[], nests=[], resources={}, **values)
    f = Factory(tech, terrain, 1, targets={"water": 1}, solution=({}, {}, {}, {}))
    f.outlets = {}
    return f


def test_dead_pipe_branch_including_tunnel_gets_pruned(libraries):
    f = board(libraries["space-age"])
    f.place("offshore-pump", -5, 0, 3)
    f.place("pump", 4, 0, 1, fluid="water")
    for x in range(-4, 3):
        f.place("pipe", x, 0, fluid="water")
    f.place("pipe", 5, 0, fluid="water", terminal=True)
    f.place("pipe", 1, -1, fluid="water", macro="fixed")
    keep = set(f.occupied)
    f.place("pipe", -2, 1, fluid="water")
    f.place("pipe-to-ground", -2, 2, 0, fluid="water")
    f.place("pipe-to-ground", -2, 7, 2, fluid="water")
    f.place("pipe", -2, 8, fluid="water")
    assert len(prune_pipes(f)) == 4
    assert f.occupied == keep
    assert prune_pipes(f) == []


def test_pipe_elbow_follows_belts_without_mixing_and_respects_map(libraries):
    def elbow(**terrain):
        f = board(libraries["space-age"], **terrain)
        for x in range(9):
            f.place(BELT, x, 5, 1, item="iron-plate")
        for x, y in [*((x, 0) for x in range(9)), *((8, y) for y in range(1, 5))]:
            f.place("pipe", x, y, fluid="water")
        f.inlets = {"water": (0, 0)}
        f.outlets = {"water": (8, 4)}
        return f

    f = elbow()
    n = len(f.occupied)
    assert align_pipes(f) == (1, 0)
    assert len(f.occupied) == n
    assert all((x, 4) in f.occupied for x in range(9))
    assert all((0, y) in f.occupied for y in range(5))
    assert not prune_pipes(f)
    for hard in ("other-fluid", "building", "routed"):
        f = elbow(**({"buildings": [[0, 2, 1, 1, "wooden-chest"]]} if hard == "building" else {}))
        paths = []
        if hard == "other-fluid":
            f.place("pipe", -1, 2, fluid="steam")
        if hard == "routed":
            paths = [[(0, 2, 1, None)]]
        before = set(f.occupied)
        assert align_pipes(f, paths) == (0, 0)
        assert f.occupied == before


def test_pipe_burial_preserves_interfaces_and_existing_tunnel(libraries):
    f = board(libraries["space-age"])
    f.place("pipe-to-ground", 0, 0, 3, fluid="water")
    f.place("pipe-to-ground", 10, 0, 1, fluid="water")
    for x in range(1, 10):
        f.place("pipe", x, 0, fluid="steam")
    for x in range(16):
        f.place("pipe", x, 3, inlet=x == 7, fluid="water")
    bury_runs(f, 5)
    assert all((x, 0) in f.occupied for x in range(11))
    assert (7, 3) in f.occupied
    assert next(e for e in f.entities if e.get("inlet"))["name"] == "pipe"


def test_nauvis_cleanup_stats_match_sulfuric_acid_hardware(libraries):
    def send(*_):
        pass

    def pipe_count(factory):
        return sum(e["name"] in ("pipe", "pipe-to-ground") for e in factory.entities)

    terrain = dict(
        surface="nauvis",
        blank=True,
        radius=128,
        seed=77,
        water=[],
        cliffs=[],
        nests=[],
        resources={},
        peaceful=True,
    )
    _, f = nauvis.plan(
        libraries["space-age"],
        {"sulfuric-acid": 60},
        terrain,
        send,
        inputs=dict.fromkeys(("sulfur", "iron-plate", "water")),
    )
    nauvis.synthesis(f, DEFAULT_SETTINGS["synthesis"], send)
    nauvis.floorplan(f, DEFAULT_SETTINGS["floorplan"], send)
    nauvis.place(f, dict(DEFAULT_SETTINGS["placement"], iterations=100), send)
    nauvis.route(f, DEFAULT_SETTINGS["routing"], send)
    original = trace(f)
    initial = pipe_count(f)
    untouched = deepcopy(f)
    nauvis.refine(untouched, dict(DEFAULT_SETTINGS["refinement"], cleanup=False), send)
    assert pipe_count(untouched) == initial
    assert trace(untouched) == original
    nauvis.refine(f, dict(DEFAULT_SETTINGS["refinement"], cleanup=True, aesthetic=True), send)
    final = trace(f)
    assert final["pickups"] == original["pickups"]
    assert f.refinement["pipesRemoved"] == initial - pipe_count(f) > 0
    assert f.refinement["beltsRemoved"] == original["belt_entities"] - final["belt_entities"] > 0
    assert f.refinement["pipesAligned"] > 0 and f.refinement["turnsSaved"] > 0


def vulcanus(tech, target, rate, transport="belts", overrides=None):
    settings = dict(
        DEFAULT_SETTINGS,
        planning=dict(targets={target: rate}),
        synthesis=dict(
            DEFAULT_SETTINGS["synthesis"], transport=transport, overrides=overrides or {}
        ),
        floorplan=dict(DEFAULT_SETTINGS["floorplan"], center=[26, -17]),
        refinement=dict(cleanup=True, aesthetic=True, downgrade=True, generation=True),
    )
    terrain = stages.terrain(
        dict(surface="vulcanus", blank=True, radius=128, seed=78, resources={})
    )
    record = None

    def send(*args):
        pass

    for stage in ("planning", "synthesis", "floorplan", "placement", "routing"):
        _, record = stages.advance(tech, terrain, settings, stage, record, send)
    prev = deepcopy(record)
    result, refined = stages.advance(tech, terrain, settings, "refinement", record, send)
    assert record == prev
    assert refined["floorplan"]["center"] == [26, -17]
    assert all(record[k] == refined[k] for k in ("supplies", "outputs", "ports"))
    assert result["regions"]["core"]["area"] < result["regions"]["site"]["area"]
    assert result["refinement"] == refined["refinement"]
    assert result["power"] == refined["refinement"]["power"]
    refined["blueprint"] = stages.blueprint(tech, refined)
    return refined


@pytest.mark.parametrize("transport", ["belts", "robots"])
def test_vulcanus_solar_power_and_downgrade(libraries, transport):
    tech = libraries["space-age"]
    result = vulcanus(tech, "electronic-circuit", 60, transport)
    stats = result["refinement"]
    assert stats["removed"] == stats["beltsRemoved"] + stats["pipesRemoved"]
    assert stats["aligned"] == stats["beltsAligned"] + stats["pipesAligned"]
    assert stats["downgraded"] == 1 and stats["downgrades"][0]["recipe"] == "electronic-circuit"
    assert stats["downgrades"][0]["after"]["machine"] == "assembling-machine-2"
    power = result["power"]
    assert power["peakKW"] == 240 * result["bill"]["solar-panel"]
    assert power["averageKW"] >= power["loadKW"]
    assert power["storageMJ"] == 5 * result["bill"]["accumulator"]
    assert power["storageMJ"] * 1000 >= power["peakKW"] * 71 * 5400 / 25200
    assert bool(result["bill"].get("roboport")) == (transport == "robots")
    assert sum(src == dst == 5 for _, src, _, dst in result["wires"]) == power["poles"] - 1


def test_explicit_machine_is_not_downgraded(libraries):
    result = vulcanus(
        libraries["space-age"],
        "electronic-circuit",
        60,
        overrides={"electronic-circuit": dict(building="assembling-machine-3")},
    )
    assert result["refinement"]["downgraded"] == 0


@pytest.mark.skipif(not os.environ.get("EDA_TEST_ENGINE"), reason="Requires Factorio Space Age")
def test_off_grid_solar_production_in_factorio(libraries):
    tech = libraries["space-age"]
    result = vulcanus(tech, "metallurgic-science-pack", 60)
    report = verify(result, Path(os.environ["EDA_TEST_ENGINE"]), tech=tech)
    assert report["passed"] and report["robots"] == 0
    power = report["power"]
    assert power["mode"] == "solar" and power["initialMJ"] == 0
    assert 0 < power["minimumMJ"] < power["maximumMJ"] <= result["power"]["storageMJ"]
