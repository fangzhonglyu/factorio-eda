"""Partial map coverage in both planetary physical compilers."""

import pytest

from factorio_eda.coverage import Coverage
from factorio_eda.nauvis import stages
from factorio_eda.nauvis.belts.extraction import analyze_patches
from factorio_eda.nauvis.belts.fluids import _pipe_path, discover_oil
from factorio_eda.nauvis.belts.path import Net, route
from factorio_eda.nauvis.belts.power import power
from factorio_eda.nauvis.belts.sites import Survey
from factorio_eda.nauvis.checkpoint import dump, restore
from factorio_eda.nauvis.plan import Factory
from factorio_eda.vulcanus.survey import _find_site


def partial(**overrides):
    return (
        dict(
            radius=128,
            initialRadius=32,
            chunks=[[-3, 1], [2, -2]],
            buildings=[[-90, 44, 3, 3, "assembling-machine-3"]],
            water=[],
            cliffs=[],
            nests=[],
            resources={},
            obstacles=dict(lava=[], cliffs=[], territory=[]),
        )
        | overrides
    )


def board(tech, data):
    return Factory(tech, data, 1, targets={"iron-plate": 1}, solution=({}, {}, {}, {}))


def test_tile_coverage_distinguishes_unknown_existing_and_charted():
    coverage = Coverage(partial())
    assert coverage.contains(-32, -32, 64, 64)
    assert coverage.contains(64, -64, 32, 32)
    assert coverage.known(-90, 44) and coverage.blocked(-90, 44)
    assert coverage.contains(-96, 32, 4, 4)
    assert not coverage.contains(-96, 32, 32, 32)
    assert not coverage.known(-64, 32)
    assert not coverage.contains(30, 0, 40, 1)
    assert not coverage.known(-33, -1)
    assert not coverage.known(128, 0)
    assert Coverage({"radius": 128}).contains(-128, -128, 256, 256)
    assert not coverage.connected((0, 0), (77, -42))
    assert Coverage(partial(chunks=[[1, 0], [2, 0]])).connected((0, 0), (77, 13))


def test_sparse_map_rejects_belt_or_pipe_tunnels_across_unknown_gaps(libraries):
    tech = libraries["space-age"]
    f = board(tech, partial(initialRadius=30, chunks=[[1, 0]]))
    # Two unknown columns, narrow enough for an underground crossing.
    net = Net("iron-plate", (26, 12, 1), (36, 12, 1))
    with pytest.raises(ValueError, match="No directed path"):
        route(f, [net], margin=5)
    assert _pipe_path(f, (26, 12), (36, 12), set(), set()) is None
    with pytest.raises(ValueError, match="uncharted"):
        f.place("assembling-machine-3", 29, 12)
    assert not f.occupied
    with pytest.raises(ValueError, match="uncharted"):
        route(f, [Net("iron-plate", (30, 12, 1), (36, 12, 1))])
    g = board(tech, partial(initialRadius=30, chunks=[[0, 0], [1, 0]]))
    assert len(route(g, [net], margin=5)[0]) == 11


def test_existing_obstacles_respected_by_belts_power_pipes_and_extraction(libraries):
    tech = libraries["space-age"]
    resources = {
        "crude-oil": [[1, 12, 1200000], [77, -50, 1200000], [52, 53, 1000000]],
        "iron-ore": [[x, y, 120] for x in range(-20, 22) for y in range(-20, 22)],
    }
    terrain = partial(buildings=[[-2, -25, 5, 50, "wall"]], resources=resources)
    f = board(tech, terrain)
    f.raw["crude-oil"] = 1
    assert [list(w[:2]) for w in discover_oil(f)["wells"]] == [[77, -50]]
    with pytest.raises(ValueError, match="existing building"):
        f.place("transport-belt", 1, 8)
    assert not f.free(-4, 10, 3, 3)
    net = Net("iron-plate", (-9, 0, 1), (9, 0, 1))
    with pytest.raises(ValueError, match="No directed path"):
        route(f, [net], margin=5)
    path = _pipe_path(f, (-9, 0), (9, 0), set(), set())
    assert path and all(f.coverage.contains(*p) for p in path)
    f.place("assembling-machine-3", 5, 4)
    f.place("assembling-machine-3", -7, 4)
    power(f)
    assert all(f.coverage.contains(*p) for p in f.occupied)
    patches = analyze_patches(tech, terrain, resources=["iron-ore"])["patches"]
    assert patches and patches[0]["drills"]
    for x, y, _ in patches[0]["drills"]:
        assert f.coverage.contains(x - 2, y - 2, 5, 5)


def test_nauvis_pinned_centers_and_resume_in_a_distant_chunk(libraries):
    tech = libraries["space-age"]
    terrain = partial(radius=1024, chunks=[[-3, 1], [27, -8]])
    survey = Survey(tech, terrain, set())
    for center, reason in (([-90, 45], "existing building"), ([64, 0], "uncharted")):
        with pytest.raises(ValueError, match=reason):
            next(survey.floors(0, 0, 6, 6, 0, {}, center=center))
    center = [880, -240]

    def send(*args):
        pass

    _, f = stages.plan(tech, {"iron-gear-wheel": 60}, terrain, send, inputs={"iron-plate": None})
    stages.synthesis(f, {}, send)
    stages.floorplan(f, dict(width=12, height=12, center=center, snap=True), send)
    records = [dump(f)]
    for key in ("placement", "routing", "refinement"):
        _, records = stages.physical(
            key, stages.DEFAULT_SETTINGS[key], records, tech, terrain, send
        )
    finished = restore(records[0], tech, terrain)
    assert finished.extraction["center"] == center
    assert finished.occupied and all(finished.coverage.contains(*p) for p in finished.occupied)
    assert all(x // 32 == 27 and y // 32 == -8 for x, y in finished.occupied)


def test_vulcanus_auto_site_and_pinned_invalid_center():
    assembly = dict(
        bounds=dict(x=0, y=0, width=4, height=4),
        sizes={"substation": (2, 2)},
        entities=[dict(name="substation", x=i, y=j) for i in (1, 3) for j in (1, 3)],
    )
    terrain = partial()
    offset, _ = _find_site(assembly, terrain)
    assert Coverage(terrain).contains(offset["x"], offset["y"], 4, 4)
    with pytest.raises(ValueError, match="existing building"):
        _find_site(assembly, terrain, [-89, 44])
    with pytest.raises(ValueError, match="uncharted"):
        _find_site(assembly, terrain, [52, 0])
    assert _find_site(assembly, terrain, [80, -48]) == ({"x": 78, "y": -50}, False)
