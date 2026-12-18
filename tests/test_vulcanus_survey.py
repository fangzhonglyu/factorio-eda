"""Siting checks on compressed terrain masks and an optional stock-world survey."""

import os
from pathlib import Path

import pytest

from factorio_eda.vulcanus.layout import compile_factory
from factorio_eda.vulcanus.survey import _find_site, _footprint, survey


def _map(radius=3):
    return dict(radius=radius, obstacles=dict(lava=[], cliffs=[], territory=[]))


def test_site_translation_and_territory_preference():
    result = dict(
        bounds=dict(x=4, y=-2, width=2, height=2),
        sizes={"substation": (2, 2)},
        entities=[dict(name="substation", x=5, y=-1)],
    )
    data = _map()
    assert _find_site(result, data) == (dict(x=-5, y=1), False)
    # Avoid crossing the boundary even when that moves the site away from spawn.
    data["obstacles"]["territory"] = [[-3, y, 4] for y in range(-3, 3)]
    assert _find_site(result, data) == (dict(x=-3, y=1), False)
    # If all other sites are blocked, keep a buildable fallback and flag its risk.
    data["obstacles"]["cliffs"] = [[1, y, 2] for y in range(-3, 3)]
    assert _find_site(result, data) == (dict(x=-5, y=1), True)
    data["obstacles"]["lava"] = [[-3, y, 4] for y in range(-3, 3)]
    assert _find_site(result, data) == (None, False)


def test_lava_blocks_buried_pipes_but_cliffs_can_be_crossed():
    result = dict(
        bounds=dict(x=0, y=0, width=4, height=1),
        sizes={"pipe-to-ground": (1, 1)},
        entities=[
            dict(name="pipe-to-ground", x=0.5, y=0.5, direction=12),
            dict(name="pipe-to-ground", x=3.5, y=0.5, direction=4),
        ],
    )
    data = _map(2)
    barrier = [[-1, y, 1] for y in range(-2, 2)]
    data["obstacles"]["cliffs"] = barrier
    assert _find_site(result, data)[0] is not None
    data["obstacles"]["lava"] = barrier
    assert _find_site(result, data)[0] is None
    assert _find_site(result, _map(1))[0] is None


@pytest.mark.parametrize("seed", [None, 0, True, 2.5, 2**32])
def test_invalid_seed_rejected_before_starting_factorio(seed):
    with pytest.raises(ValueError, match="seed"):
        survey(None, None, {}, seed)


@pytest.mark.skipif(not os.environ.get("EDA_TEST_ENGINE"), reason="Requires Factorio Space Age")
def test_generated_vulcanus_terrain(libraries):
    tech = libraries["space-age"]
    layout = compile_factory(tech, {"metallurgic-science-pack": 60})
    data = survey(tech, Path(os.environ["EDA_TEST_ENGINE"]), layout, 78)
    assert data["seed"] == 78 and data["surface"] == "vulcanus"
    assert {"calcite", "coal", "tungsten-ore", "sulfuric-acid-geyser"} <= data["resources"].keys()
    assert data["offset"] and not data["territoryOverlap"]
    surface, buried = _footprint(layout)
    left = data["offset"]["x"] + layout["bounds"]["x"]
    top = data["offset"]["y"] + layout["bounds"]["y"]
    for kind, runs in data["obstacles"].items():
        shape = (surface | buried) if kind == "lava" else surface
        assert runs
        for x, y, n in runs:
            if top <= y < top + shape.shape[0] and x + n > left:
                assert not shape[y - top, max(0, x - left) : x + n - left].any()


def test_lava_interrupts_buried_belt_on_otherwise_clear_land():
    result = dict(
        bounds=dict(x=-2, y=-1, width=4, height=1),
        sizes={"turbo-underground-belt": (1, 1)},
        entities=[
            dict(name="turbo-underground-belt", x=x, y=-0.5, direction=12, underground=role)
            for x, role in [(1.5, "input"), (-1.5, "output")]
        ],
    )
    data = _map(5)
    data["obstacles"]["lava"] = [[-1, 0, 1]]
    assert _find_site(result, data, center=[0, 0]) == (None, False)
    assert _find_site(result, data, center=[0, 1]) == (dict(x=0, y=2), False)


@pytest.mark.parametrize("center", [None, [0, 0], [4, 5], [-3, -2]])
def test_siting_keeps_the_landing_pad_on_its_grid(center):
    result = dict(
        bounds=dict(x=0, y=0, width=11, height=10),
        sizes={"cargo-landing-pad": (8, 8)},
        entities=[dict(name="cargo-landing-pad", x=4, y=4, direction=0)],
    )
    offset, _ = _find_site(result, _map(24), center)
    assert offset["x"] % 2 == 0 and offset["y"] % 2 == 0
    if center:
        assert abs(offset["x"] + 5 - center[0]) <= 1
        assert abs(offset["y"] + 5 - center[1]) <= 1
