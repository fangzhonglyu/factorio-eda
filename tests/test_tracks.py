"""Check the physical contracts of generated tracks, independently of simulation."""

import json
from collections import Counter
from dataclasses import replace
from fractions import Fraction

import pytest

from benchmarks.tracks import TRACKS, furnaces
from benchmarks.transport import circuits, complete, science
from factorio_eda.blueprint import blueprint
from factorio_eda.database import Design
from factorio_eda.structures import Options, discover
from factorio_eda.visualization import render_catalog


def check_seams(c, tech):
    """Compare every cut against actual routed transfers, including inactive lanes."""
    d, info = c.design, c.info
    track = info["track"]
    a = d.validate(tech)
    assert track["period"] * track["periods"] == d.problem.width
    assert track["height"] * track["parallel"] == d.problem.height
    assert sum(track["units_per_track"]) == len(info["units"])
    assert len({tuple(p["tile"]) for p in info["ports"]}) == info["terminal_tiles"]
    for p in info["ports"]:
        assert p["tile"][0] == (0 if p["side"] == "in" else d.problem.width - 1)
        assert p["belt_direction"] == p["direction"] == 1
    channels = {ch.id: ch for ch in d.routing.channels}
    flow = Counter()
    for route in d.routing.paths:
        for cid in route.channels:
            ch = channels[cid]
            if ch.kind in ("left", "right"):
                b = a.space.boxes[ch.entity]
                flow[b.x, b.y, ch.kind] += route.per_minute
    for rail in track["rails"]:
        y = rail["y"]
        for x in range(d.problem.width):
            entity = a.space.occupancy[x, y]
            assert tech.entities[a.space.prototypes[entity]]["type"] == "transport-belt"
            assert a.space.world[entity].turns == rail["direction"]
        for side, lane in rail["lanes"].items():
            rates = list(map(Fraction, lane["seams_per_minute"]))
            assert max(rates) <= Fraction(track["lane_capacity_per_minute"])
            assert len(rates) == track["periods"] + 1
            for i, actual in enumerate(rates):
                # For an input the tile after a cut carries what remains.
                # For an output the tile before it carries what was produced.
                x = i * track["period"] - int(lane["side"] == "out")
                assert actual == flow[x, y, side]


def test_furnace_track_fills_both_lanes_and_reduces_terminals(libraries, tmp_path):
    tech = libraries["base"]
    cat = discover(furnaces(tech, 12), tech, TRACKS)
    first = complete(cat)[0]
    t = first.info["track"]
    assert (t["period"], t["height"], t["banks"], t["parallel"]) == (3, 5, 1, 1)
    assert t["full_period_capacity_bound"] == 12 and first.info["terminal_tiles"] == 2
    (rail,) = t["rails"]
    assert {lane["material"] for lane in rail["lanes"].values()} == {"iron-ore", "iron-plate"}
    check_seams(first, tech)
    cat.write(tmp_path, tech)
    manifest = json.loads((tmp_path / "catalog.json").read_text())
    assert manifest["candidates"][0]["track"] == t
    assert Design.load(tmp_path / "cell-001.json", tech) == first.design
    render_catalog(cat, tech, tmp_path / "index.html")
    assert '"seams_per_minute"' in (tmp_path / "index.html").read_text()


@pytest.mark.parametrize("count", [13, 24])
def test_facing_banks_exchange_near_and_far_rails(libraries, count):
    tech = libraries["base"]
    first = complete(discover(furnaces(tech, count), tech, TRACKS))[0]
    track = first.info["track"]
    assert track["banks"] == 2 and track["parallel"] == 1
    assert track["empty_slots"] == count % 2
    assert first.info["long_inserters"] == count
    assert first.info["terminal_tiles"] == 2
    assert len(first.design.problem.supplies) == 2
    assert len(first.design.problem.targets) == 1
    assert first.design.problem.targets[0].per_minute == Fraction(75 * count, 2)
    check_seams(first, tech)


def test_parallel_tracks_retain_alternatives_and_every_binding(libraries):
    tech = libraries["base"]
    d = furnaces(tech, 25)
    cs = complete(discover(d, tech, TRACKS))
    assert [(c.info["area"], c.info["terminal_tiles"]) for c in cs[:2]] == [(405, 6), (420, 4)]
    assert cs[0].info["track"]["units_per_track"] == [9, 8, 8]
    assert cs[1].info["track"]["units_per_track"] == [13, 12]
    for c in cs[:2]:
        check_seams(c, tech)
        ids = [i for p in c.info["ports"] for b in p["bindings"] for i in b["original"]]
        assert Counter(ids) == Counter(t.id for t in d.implementation.transfers)
        assert len(c.design.routing.wires) + 1 == c.info["poles"]


def test_science_track_two_terminals_and_quality_correct_long_pickups(libraries):
    tech = libraries["space-age"]
    d = science(tech, 4, quality="rare")
    first = complete(discover(d, tech, TRACKS))[0]
    assert first.info["area"] == 60 and first.info["shared_pickups"] == 4
    assert first.info["terminal_tiles"] == 2
    assert first.info["long_inserters"] == 4
    entities = blueprint(first.design.validate(tech), tech)["blueprint"]["entities"]
    shared = [e for e in entities if e["name"] == "long-handed-inserter" and e.get("use_filters")]
    assert len(shared) == 2
    for arm in shared:
        assert {(f["name"], f["quality"]) for f in arm["filters"]} == {
            ("copper-plate", "rare"),
            ("iron-gear-wheel", "rare"),
        }
    check_seams(first, tech)
    short = complete(discover(d, tech, replace(TRACKS, long_handed=False)))[0]
    assert short.info["area"] == 84 and short.info["long_inserters"] == 0


def test_multimachine_period_and_extra_lane_at_second_copy(libraries):
    tech = libraries["base"]
    c = complete(discover(circuits(tech, 2), tech, Options(tracks=True, dual_lane=True)))[0]
    assert c.info["track"]["period"] == 9
    assert c.info["track"]["periods"] == 2
    assert c.info["direct_inserters"] == 12
    copper = [p for p in c.info["ports"] if p["material"] == "copper-plate"]
    assert len(copper) == 2 and {p["lane"] for p in copper} == {"left", "right"}
    assert sum(Fraction(p["per_minute"]) for p in copper) == 540
    check_seams(c, tech)
