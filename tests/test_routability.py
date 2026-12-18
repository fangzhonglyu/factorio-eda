"""Bounded local edits and the difference between estimates and hard checks."""

import json
from types import SimpleNamespace

import pytest

from factorio_eda.nauvis.belts.mosaic import Site
from factorio_eda.nauvis.belts.path import Net, route
from factorio_eda.nauvis.belts.power import POLE
from factorio_eda.nauvis.belts.routability import estimate, legalize, repair_access
from factorio_eda.nauvis.belts.routes import UG


def board():
    prototypes = {
        POLE: {"supply_area_distance": 1},
        UG: {"max_distance": 5},
        "load": {
            "energy_source": {"type": "electric"},
            "collision_box": [[-0.4, -0.4], [0.4, 0.4]],
        },
    }
    return SimpleNamespace(
        tech=SimpleNamespace(entities=prototypes),
        entities=[],
        occupied=set(),
        blocked=set(),
        sockets=set(),
        repairs=[],
        outlets={},
        fluid=lambda _: False,
    )


def test_preflight_detects_blocked_terminals_and_stranded_loads():
    f = board()
    f.entities = [dict(name="load", x=3.5, y=1.5, direction=0)]
    f.occupied = {(3, 1)}
    f.blocked = {(x, y) for x in range(2, 5) for y in range(3)}
    report = estimate(f, [Net("iron", (2, 0, 1), (9, 0, 1))])
    assert [2, 0] in report["blocked_pins"]
    assert report["blocked_power"] == [[3, 1]]
    assert report["tiles"] and report["manhattan"] == 8
    json.dumps(report, allow_nan=False)


def test_illegal_row_moves_locally_and_leaves_user_pin_fixed():
    f = board()
    f.outlets = {"iron": (4, 2)}
    bank = SimpleNamespace(
        n=1, pair_broadcast=(), coupled=None, low=0, high=0, consumers={}, pair=(), key="iron"
    )
    sites = {"a": Site(2, 2)}
    result = legalize(f, {"a": bank}, sites, 0, 8, 2)
    assert sites["a"].left == 2 and result["a"].left == 0
    assert f.repairs[0]["kind"] == "row" and f.outlets["iron"] == (4, 2)


def test_power_repair_keeps_pin_headings_and_frees_a_pole_site():
    f = board()
    f.entities = [dict(name="load", x=3.5, y=1.5, direction=0)]
    f.occupied = {(3, 1)}
    f.blocked = {(x, y) for x in range(2, 5) for y in (1, 2)} - f.occupied
    original = tuple((x, 0, 1, None) for x in range(7))
    paths = [original]
    reserved = repair_access(f, [Net("ore", (0, 0, 1), (6, 0, 1))], paths)
    assert len(reserved) == 1 and f.repairs[0]["kind"] == "power"
    assert reserved.isdisjoint(t[:2] for t in paths[0])
    assert paths[0][0] == original[0] and paths[0][-1] == original[-1]
    assert [p[3] for p in paths[0] if p[3]] == ["input", "output"]


def test_bounded_crossing_repair_is_optional():
    f = board()
    nets = [Net("iron", (-5, 0, 1), (5, 0, 1)), Net("copper", (0, -5, 2), (0, 5, 2))]
    with pytest.raises(ValueError, match="unresolved crossings"):
        route(f, nets, retries=0, commit=False)
    first, second = route(f, nets, retries=0, commit=False, repair=True)
    assert set(p[:2] for p in first).isdisjoint(p[:2] for p in second)
    assert f.repairs[0]["kind"] == "crossing"


def test_provisional_drills_move_before_fixed_footprint_checks(libraries):
    from factorio_eda.nauvis.belts.mosaic import stage
    from factorio_eda.nauvis.belts.plan import mapping
    from factorio_eda.nauvis.belts.routability import legal_contacts
    from factorio_eda.nauvis.plan import Factory

    terrain = dict(radius=384, water=[], cliffs=[], nests=[], resources={})
    f = Factory(libraries["space-age"], terrain, 60, targets={"iron-plate": 60})
    f.window_width = 24
    f.share = False
    f.sockets = set()
    f.external_refinery = False
    f.outlets = {"iron-plate": (22, -6)}
    f.extraction = {"provisional": True}
    banks = mapping(f)
    k = "iron-plate/0"
    f.place("big-mining-drill", 4, 0)
    occupied = set(f.occupied)
    original = {k: Site(3, 0)}
    sites = legalize(f, banks, original, 0, 24, 4, mines={"iron-ore/0": [(6, 0, 0)]})
    assert sites == original
    # A selected drill can still occupy its provisional position. The final
    # dry run must move the plate bank, with no marks from rejected trials.
    f.extraction["provisional"] = False
    ports = {k: (1, {"iron-ore": 1})}
    assert legal_contacts(f, banks, sites, ports, {}, 0, True)
    assert f.occupied == occupied and len(f.entities) == 1
    starts, ends, _ = stage(f, banks[k], sites[k], *ports[k])
    assert sites[k].left >= 7
    assert all(p[:2] not in f.occupied for p in [*starts, *ends.values()])
    assert f.outlets == {"iron-plate": (22, -6)}


def test_reassigning_a_neighbour_is_atomic_when_no_detour_exists():
    from factorio_eda.nauvis.belts.path import _Grid, _release_neighbour

    f = board()
    nets = [
        Net("iron", (-1, 0, 1), (1, 0, 1)),
        Net("copper", (0, -1, 2), (0, 1, 2)),
        Net("wire", (2, -1, 2), (2, 1, 2)),
    ]
    grid = _Grid(f, nets, margin=4)
    straight = [
        [(grid.index(x, 0), 1, 0) for x in range(-1, 2)],
        [(grid.index(0, y), 2, 0) for y in range(-1, 2)],
        [(grid.index(2, y), 2, 0) for y in range(-1, 2)],
    ]
    used = [grid.resources(path) for path in straight]
    for resources in used:
        for i in resources:
            grid.usage[i] += 1
    before = grid.usage[:]
    assert not _release_neighbour(grid, nets, straight, used, {grid.index(0, 0)}, 0)
    assert before == grid.usage
