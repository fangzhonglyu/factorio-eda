"""Capacity, connectivity and output accounting without an engine simulation."""

import pytest

from factorio_eda.nauvis.belts.audit import oil_connectivity
from factorio_eda.nauvis.belts.fluids import _relay_bank
from factorio_eda.nauvis.plan import FLUID_OUTPUTS, Factory
from factorio_eda.visualization import staged
from factorio_eda.visualization.design import catalog


def test_parallel_pumps_are_physical_and_capacity_is_additive(libraries):
    tech = libraries["space-age"]
    data = dict(radius=512, water=[], cliffs=[], nests=[], resources={})
    f = Factory(tech, data, 60, targets={"petroleum-gas": 600})
    network = {(x, 0) for x in range(411)}
    stations, ports = _relay_bank(f, network, (0, 0), {(0, 0)}, {(410, 0)}, set(), 72313)
    assert len(stations) == 2
    f.place("oil-refinery", 1, 3, 2)
    f.place("pumpjack", 409, 2)
    for a, b, d in stations:
        assert d == 3
        network.difference_update((a, b))
        f.place("pump", max(a[0], b[0]), max(a[1], b[1]), d, fluid="crude-oil")
    for x, y in network | ports:
        f.place("pipe", x, y, fluid="crude-oil")
    production = [dict(key="crude-oil", x=409, y=2, capacity=80000)]
    oil_connectivity(tech, f.entities, production=production, required=72313)
    without_one = f.entities[:2] + f.entities[3:]
    with pytest.raises(ValueError, match="72,000"):
        oil_connectivity(tech, without_one, production=production, required=72313)


def test_fluid_target_surplus_and_seventh_port(libraries):
    tech = libraries["space-age"]
    targets = dict.fromkeys(FLUID_OUTPUTS, 600)
    assert staged.targets(targets, catalog(tech)) == targets
    f = Factory(
        tech, dict(radius=384, water=[], cliffs=[], nests=[], resources={}), 60, targets=targets
    )
    assert len(f.outlets) == 7
    assert all(f.fluid_outputs[key] >= amount for key, amount in targets.items())
    assert f.fluid_outputs["petroleum-gas"] == 2780
    assert f.raw["water"] == 6660


def test_measured_congestion_counts_latest_path_once():
    from factorio_eda.nauvis.belts.congestion import measured

    path = ((0, 0, 1, "input"), (4, 0, 1, "output"), (5, 0, 1, None))
    events = [
        dict(kind="conflicts", conflicts=[[1, 0, 2]]),
        dict(kind="reroute", net=0),
        dict(kind="conflicts", conflicts=[[1, 0, 2]]),
    ]
    actual = measured([(None, path)], events, {"pitch": 8, "capacity": [[0, 0, 4]]})
    # Three surface slots and five buried positions. Both conflict rounds survive.
    assert actual["tiles"] == [[0, 0, 1, 4, 2]]
    assert actual["peak"] == 0.25
