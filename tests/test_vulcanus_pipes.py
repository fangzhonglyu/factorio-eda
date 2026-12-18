"""Trace actual pipe openings and underground pairs, independent of intended routes."""

from math import floor

import networkx as nx
import pytest

from factorio_eda.vulcanus.pipes import ROW_PITCH, route

STEPS = {0: (0, -1), 4: (1, 0), 8: (0, 1), 12: (-1, 0)}


def _trace(entities, ports):
    pipes = {(floor(e["x"]), floor(e["y"])): e for e in entities}
    assert len(pipes) == len(entities)
    graph = nx.Graph()
    graph.add_nodes_from(pipes)
    for point, e in pipes.items():
        x, y = point
        for direction, (dx, dy) in STEPS.items():
            if e["name"] != "pipe" and e["direction"] != direction:
                continue
            other = pipes.get((x + dx, y + dy))
            if other and (other["name"] == "pipe" or other["direction"] == (direction + 8) % 16):
                graph.add_edge(point, (x + dx, y + dy))
        if e["name"] == "pipe-to-ground":
            dx, dy = STEPS[e["direction"]]
            for length in range(1, 11):
                dest = x - length * dx, y - length * dy
                end = pipes.get(dest)
                if (
                    end
                    and end["name"] == "pipe-to-ground"
                    and end["direction"] == (e["direction"] + 8) % 16
                ):
                    graph.add_edge(point, dest)
                    break
            else:
                pytest.fail(f"Unpaired underground pipe at {point}")
    networks = set()
    for component in nx.connected_components(graph):
        materials = {pipes[p]["fluid"] for p in component}
        assert len(materials) == 1
        fluid = materials.pop()
        assert fluid not in networks
        networks.add(fluid)
    for p in ports:
        x, y = floor(p["x"]), floor(p["y"])
        assert pipes[x, y]["name"] == "pipe"
        assert pipes[x, y]["fluid"] == p["name"]
        assert (x - 1, y) not in pipes
    return {point: p["fluid"] for point, p in pipes.items()}


def _machine(spec, x=0, y=0):
    name, recipe = spec
    rotation = 8 if name in ("chemical-plant", "assembling-machine-3") else 0
    return dict(name=name, recipe=recipe, x=x + 0.5, y=y + 0.5, direction=rotation)


def test_recipe_box_indices_and_rotations(libraries):
    tech = libraries["space-age"]
    machines = [
        _machine(("oil-refinery", "basic-oil-processing")),
        _machine(("chemical-plant", "sulfur"), 12),
        _machine(("foundry", "casting-low-density-structure"), 24),
        _machine(("assembling-machine-3", "processing-unit"), 36, ROW_PITCH),
    ]
    inputs = dict.fromkeys(
        ["water", "crude-oil", "molten-iron", "molten-copper", "sulfuric-acid"], 10
    )
    entities, ports = route(tech, machines, inputs, {})
    grid = _trace(entities, ports)
    assert grid[1, 3] == "crude-oil"
    assert grid[2, -3] == "petroleum-gas"
    assert grid[13, 2] == "water"
    assert grid[11, 2] == "petroleum-gas"
    assert grid[23, 3] == "molten-iron" and grid[25, 3] == "molten-copper"
    assert grid[36, ROW_PITCH + 2] == "sulfuric-acid"
    assert {p["name"]: p["rate"] for p in ports} == inputs


def test_dense_grid_has_one_connected_network_per_fluid(libraries):
    rows = [
        [
            ("foundry", "casting-low-density-structure"),
            ("foundry", "concrete-from-molten-iron"),
            ("oil-refinery", "simple-coal-liquefaction"),
            ("chemical-plant", "lubricant"),
            ("chemical-plant", "acid-neutralisation"),
        ],
        [
            ("foundry", "molten-iron-from-lava"),
            ("foundry", "molten-copper-from-lava"),
            ("assembling-machine-3", "processing-unit"),
            ("chemical-plant", "steam-condensation"),
            ("oil-refinery", "basic-oil-processing"),
            ("foundry", "casting-pipe"),
        ],
    ]
    machines = [
        _machine(group[i % len(group)], i * 12, j * ROW_PITCH)
        for j in range(10)
        for group in [rows[j % 2]]
        for i in range(16)
        if i % 4 != 1
    ]
    inputs = {"sulfuric-acid": 60, "lava": 300, "crude-oil": 240}
    outputs = {"petroleum-gas": 5, "lubricant": 20}
    entities, ports = route(libraries["space-age"], machines, inputs, outputs)
    grid = _trace(entities, ports)
    assert max(x for x, y in grid) <= 182
    assert len({p["x"] for p in ports}) == 1
    assert {p["name"] for p in ports if p["kind"] == "input"} == set(inputs)
    assert {p["name"] for p in ports if p["kind"] == "output"} == set(outputs)
    assert len(ports) == len(inputs) + len(outputs)


def test_dry_or_unsupported_layout(libraries):
    tech = libraries["space-age"]
    assert route(tech, [_machine(("electric-furnace", "stone-brick"))], {}, {}) == ([], [])
    wet = _machine(("chemical-plant", "carbon"))
    with pytest.raises(ValueError, match="Rotate"):
        route(tech, [dict(wet, direction=0)], {}, {})
    with pytest.raises(ValueError, match="320 tiles"):
        route(tech, [wet, dict(wet, y=320.5)], {}, {})
