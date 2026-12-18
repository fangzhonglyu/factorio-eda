"""Small fixtures run offline. Full coverage tests use generated libraries."""

import json
from pathlib import Path

import pytest

from factorio_eda.technology.library import Technology

ROOT = Path(__file__).resolve().parents[1]
LIBRARIES = ROOT / "build/technology"


@pytest.fixture
def sample():
    # Fictional prototype names exercise defaults and different item subclasses.
    raw = {
        "recipe": {
            "sheet": {
                "ingredients": [{"name": "ore", "type": "item", "amount": 2}],
                "results": [{"name": "sheet", "type": "item", "amount": 1}],
            },
            "parameter-1": {"parameter": True},
            "recipe-unknown": {"ingredients": {}, "results": {}},
        },
        "item": {"ore": {"stack_size": 50}},
        "tool": {"sheet": {"stack_size": 100}},
        "fluid": {"water": {}},
        "assembling-machine": {
            "mill": {"crafting_categories": ["crafting"], "crafting_speed": 1},
            "fixed": {
                "crafting_categories": ["crafting"],
                "crafting_speed": 1,
                "fixed_recipe": "sheet",
            },
        },
        "resource": {"ore": {"minable": {"result": "ore", "mining_time": 2}}},
        "mining-drill": {"drill": {"resource_categories": ["basic-solid"], "mining_speed": 1}},
        "planet": {"nauvis": {}},
        "surface-property": {"pressure": {"default_value": 1000}},
        "technology": {"first": {}},
        "quality": {"normal": {"level": 0}},
    }
    for kind, table in raw.items():
        for name, record in table.items():
            record.update(name=name, type=kind)
    return raw


@pytest.fixture(scope="session")
def libraries():
    paths = {p: LIBRARIES / p / "library.json" for p in ("base", "space-age")}
    if not all(path.is_file() for path in paths.values()):
        pytest.skip("Run 'make technology' to enable full-profile checks.")
    return {p: Technology.load(path) for p, path in paths.items()}


@pytest.fixture(scope="session")
def benchmark():
    path = ROOT / "benchmarks/circuits.json"
    return json.loads(path.read_text()), path.parent
