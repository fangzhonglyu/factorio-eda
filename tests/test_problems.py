import json

import highspy
import pytest

from factorio_eda.problem import Problem
from factorio_eda.technology.library import Technology


@pytest.fixture
def design(sample):
    tech = Technology.from_dump(sample, "base", "test")
    data = {
        "schema": 1,
        "surface": "nauvis",
        "size": [10, 10],
        "blocked": [[5, 5, 5, 5]],
        "patches": [{"resource": "ore", "area": [0, 0, 5, 5], "max_per_minute": 20}],
        "targets": [
            {"id": "a", "type": "item", "name": "sheet", "tile": [9, 0], "per_minute": 1.2}
        ],
    }
    return data, tech


def test_rectangles_touch_and_rates_are_exact(design):
    parsed = Problem.parse(*design)
    assert parsed.targets[0].per_minute * 5 == 6
    assert not parsed.blocked[0].overlaps(parsed.patches[0].area)


@pytest.mark.parametrize(
    "change",
    [
        {"blocked": [[3, 3, 2, 1]]},
        {"blocked": [[9, 0, 1, 1]]},
        {"blocked": [[-1, 0, 1, 1]]},
        {"targets": []},
        {"size": [5, 5]},
        {"surface": "unknown"},
        {"size": [True, 10]},
        {"constraints": {"misspelled": "avoid quietly ignoring inputs"}},
    ],
)
def test_map_constraints(design, change):
    data, tech = design
    with pytest.raises(ValueError):
        Problem.parse(data | change, tech)


def test_reject_duplicate_sink(design):
    data, tech = design
    data["targets"] *= 2
    with pytest.raises(ValueError, match="unique"):
        Problem.parse(data, tech)


def test_benchmark_accounting(benchmark, libraries):
    """Independent material-only LP for the four benchmark recipes, without placement."""
    spec, root = benchmark
    tech = libraries[spec["profile"]]
    assert spec["version"] == tech.version
    for case in spec["cases"]:
        problem = Problem.load(root / case["map"], tech)
        solver = highspy.Highs()
        solver.silent()
        expected = spec["expected_per_minute"]
        supply = {name: solver.expr() for name in expected}
        usage = {name: solver.expr() for name in expected}
        for patch in problem.patches:
            product = tech.resources[patch.resource]["minable"]["result"]
            supply[product] += solver.addVariable(lb=0, ub=float(patch.max_per_minute))
        for recipe in spec["assumptions"]["recipes"]:
            craft = solver.addVariable(lb=0)
            for ingredient in tech.recipes[recipe]["ingredients"]:
                usage[ingredient["name"]] += ingredient["amount"] * craft
            for product in tech.recipes[recipe]["results"]:
                supply[product["name"]] += product["amount"] * craft
        for target in problem.targets:
            usage[target.name] += float(target.per_minute)
        for name in expected:
            solver.addConstr(supply[name] == usage[name])
        solver.run()
        if case["material_feasible"]:
            assert solver.getModelStatus() == highspy.HighsModelStatus.kOptimal
            for name, amount in expected.items():
                assert solver.val(supply[name]) == pytest.approx(amount)
        else:
            assert solver.getModelStatus() == highspy.HighsModelStatus.kInfeasible


def test_two_outputs_remain_distinct(benchmark, libraries):
    _, root = benchmark
    path = root / "../examples/two-outputs.json"
    problem = Problem.parse(json.loads(path.read_text()), libraries["base"])
    assert len({t.tile for t in problem.targets}) == 2
    assert [t.per_minute for t in problem.targets] == [90, 90]
