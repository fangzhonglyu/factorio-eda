"""Cross-stage invariants tested on fictional technology and real game profiles."""

import json
from dataclasses import FrozenInstanceError, replace
from fractions import Fraction as F

import pytest

from benchmarks.checkpoints import circuit_cases
from factorio_eda.database import (
    Design,
    DesignError,
    Group,
    Implementation,
    Layout,
    Machine,
    Material,
    Mining,
    PassInfo,
    Placement,
    Pose,
    Process,
    Production,
    Transfer,
    fluid_ports,
    footprint,
    operation,
    production_ports,
)
from factorio_eda.problem import Patch, Problem, Rect, Target
from factorio_eda.technology.library import Technology

INFO = PassInfo("test", "1", (("policy", "local"),))


@pytest.fixture
def mapped(sample):
    for kind in ("assembling-machine", "mining-drill"):
        for proto in sample[kind].values():
            proto["collision_box"] = [[-1.2, -1.2], [1.2, 1.2]]
    sample["mining-drill"]["drill"]["resource_searching_radius"] = 2.49
    tech = Technology.from_dump(sample, "base", "unit")
    patch = Patch("ore", Rect(0, 0, 3, 3), F(3))
    problem = Problem(
        "nauvis",
        18,
        12,
        (Rect(11, 0, 1, 1),),
        (patch,),
        (
            Target("a", "item", "sheet", F(2, 3), (17, 2)),
            Target("b", "item", "sheet", F(1, 3), (17, 10)),
        ),
    )
    production = Production((Process("rolling", "sheet", 1),), (Mining("mining", patch.id, 2),))
    implementation = Implementation(
        (Machine("d", "mining", "drill", 2), Machine("m", "rolling", "mill", 1)),
        (
            Transfer("ore-line", "d", "m", Material("ore"), 2),
            Transfer("a-line", "m", "a", Material("sheet"), F(2, 3)),
            Transfer("b-line", "m", "b", Material("sheet"), F(1, 3)),
        ),
    )
    layout = Layout(
        (Placement("d", Pose.tile(1, 1)), Placement("m", Pose(4, 0), "child")),
        (Group("child", Pose(2, 0), "root"), Group("root", Pose.tile(8, 3, 1))),
    )
    d = Design.start(problem, tech, seed=42)
    for stage in production, implementation, layout:
        d = d.with_stage(stage, INFO)
    return d, tech


def test_hierarchy_and_gross_ports(mapped):
    d, tech = mapped
    analysis = d.validate(tech)
    assert analysis.space.world["m"] == Pose.tile(8, 6, 1)
    assert analysis.space.bounds("root") == Rect(7, 5, 3, 3)
    assert analysis.space.occupancy[9, 7] == "m"
    assert len(analysis.space.occupancy) == 18
    assert analysis.machine_ports["a", "in", Material("sheet")] == F(2, 3)
    assert len(analysis.connectivity.outgoing["m"]) == 2
    assert len(analysis.connectivity.cut({"m", "d"})) == 2
    assert analysis.group_summary("child")["members"] == ["m"]
    assert d.seed == 42


def test_branch_invalidation(mapped):
    d, tech = mapped
    branch = d.with_stage(d.production, PassInfo("alternative", "2"))
    assert branch.stage == "production" and branch.history == (
        ("production", PassInfo("alternative", "2")),
    )
    assert branch.implementation is branch.layout is branch.routing is None
    assert branch.production is d.production
    assert d.layout is not None
    with pytest.raises(FrozenInstanceError):
        d.seed = 0
    with pytest.raises(DesignError, match="requires implementation"):
        branch.with_stage(d.layout, INFO)
    with pytest.raises(DesignError, match="contiguous"):
        replace(d, implementation=None).validate(tech)


def test_serialization(mapped, tmp_path):
    design, tech = mapped
    f = tmp_path / "checkpoint.json"
    for d in [
        Design.start(design.problem, tech),
        design.with_stage(design.production, INFO),
        design.with_stage(design.implementation, INFO),
        design,
    ]:
        d.write(f, tech)
        original = f.read_bytes()
        copy = Design.load(f, tech)
        assert copy == d
        copy.write(f, tech)
        assert original == f.read_bytes()
    assert '"per_minute": "2/3"' in f.read_text()
    with pytest.raises(DesignError, match="checkpoint requires"):
        Design.load(f, replace(tech, version="different"))
    with pytest.raises(DesignError, match="checkpoint requires"):
        Design.load(f, replace(tech, profile="space-age"))


@pytest.mark.parametrize(
    "change",
    [
        {"seed": True},
        {"schema": 5},
        {"spurious": 5},
        {"production": None},
        {"history": []},
    ],
)
def test_bad_snapshot(mapped, tmp_path, change):
    d, tech = mapped
    f = tmp_path / "checkpoint.json"
    d.write(f, tech)
    f.write_text(json.dumps(json.loads(f.read_text()) | change))
    with pytest.raises(DesignError):
        Design.load(f, tech)


def test_bad_numbers_and_keys(mapped, tmp_path):
    d, tech = mapped
    f = tmp_path / "checkpoint.json"
    d.write(f, tech)
    text = f.read_text()
    for malformed in [
        text.replace('"1/3"', '"1/0"'),
        text.replace('"1/3"', "0.333"),
        text.replace('"seed": 42', '"seed": 43, "seed": 42'),
    ]:
        f.write_text(malformed)
        with pytest.raises(DesignError):
            Design.load(f, tech)
    with pytest.raises(DesignError, match="Fraction"):
        replace(d, production=Production((Process("x", "sheet", 0.1),))).validate(tech)


def test_bad_loads_and_port_identity(mapped):
    d, tech = mapped
    impl = d.implementation
    m, n = impl.machines
    for machines, msg in [
        ((m, m), "duplicate"),
        ((replace(m, cycles_per_minute=61), n), "capacity"),
        ((m, replace(n, prototype="drill")), "incompatible"),
        ((m, replace(n, operation="absent")), "unknown operation"),
        ((m, replace(n, cycles_per_minute=F(3, 4))), "cycles expected"),
    ]:
        with pytest.raises(DesignError, match=msg):
            d.with_stage(replace(impl, machines=machines), INFO).validate(tech)
    ore, a, b = impl.transfers
    for transfers, msg in [
        ((ore, a, replace(b, destination="a")), "expected 2/3/min"),
        ((ore, a, replace(b, destination="none")), "unknown in port"),
        ((ore, a, replace(b, source="a")), "unknown out port"),
        ((ore, replace(a, material=Material("sheet", "fluid")), b), "unknown out port"),
        ((ore, replace(a, material=Material("sheet", quality="legendary")), b), "unknown out port"),
        ((ore, a, b, b), "duplicate"),
        ((ore, a, replace(b, per_minute=0)), "positive"),
    ]:
        with pytest.raises(DesignError, match=msg):
            d.with_stage(replace(impl, transfers=transfers), INFO).validate(tech)


def test_aggregate_supply_and_balance(mapped):
    d, tech = mapped
    patch = d.problem.patches[0]
    p = d.production
    for mining, msg in [
        ((Mining("a1", patch.id, 2), Mining("a2", patch.id, 2)), "exceeds supply"),
        ((Mining("source", "missing", 1),), "unknown patch"),
        ((Mining("source", patch.id, 1),), "deficit"),
        ((Mining("source", patch.id, 3),), "surplus"),
    ]:
        with pytest.raises(DesignError, match=msg):
            d.with_stage(replace(p, mining=mining), INFO).validate(tech)


def test_byproducts_and_cycles(sample):
    # Gross input and output for a returned catalyst must survive net balancing.
    sample["recipe"]["sheet"]["ingredients"].append({"type": "item", "name": "sheet", "amount": 1})
    sample["recipe"]["sheet"]["results"] = [
        {"type": "item", "name": "sheet", "amount": 2},
        {"type": "fluid", "name": "water", "amount": 1, "probability": 0.25},
    ]
    tech = Technology.from_dump(sample, "base", "unit")
    p = Patch("ore", Rect(0, 0, 2, 2), 4)
    problem = Problem("nauvis", 10, 10, (), (p,), (Target("t", "item", "sheet", 2, (9, 1)),))
    production = Production((Process("craft", "sheet", 2),), (Mining("mine", p.id, 4),))
    with pytest.raises(DesignError, match="surplus 1/2"):
        production_ports(tech, problem, production)
    problem = replace(
        problem, targets=(*problem.targets, Target("out", "fluid", "water", F(1, 2), (9, 2)))
    )
    _, ports = production_ports(tech, problem, production)
    assert ports["craft", "in", Material("sheet")] == 2
    assert ports["craft", "out", Material("sheet")] == 4


def test_invalid_layouts(mapped):
    d, tech = mapped
    layout = d.layout
    drill, mill = layout.placements
    for change, msg in [
        ({"groups": (Group("child", Pose(0, 0), "child"),)}, "cyclic"),
        ({"groups": ()}, "unknown parent"),
        ({"placements": (drill,)}, "missing machine"),
        ({"placements": (drill, Placement("m", Pose.tile(3, 1)))}, "collides"),
        ({"placements": (drill, Placement("m", Pose.tile(10, 1)))}, "keepout"),
        ({"placements": (drill, Placement("m", Pose.tile(17, 9)))}, "outside"),
        ({"placements": (drill, Placement("m", Pose(12, 10)))}, "off grid"),
        ({"placements": (Placement("d", Pose.tile(13, 9)), mill)}, "cannot reach"),
        ({"placements": (drill, replace(mill, prototype="mill"))}, "from mapping"),
        ({"placements": (drill, replace(mill, pose=Pose(0, 0, 4)))}, "turns"),
    ]:
        with pytest.raises(DesignError, match=msg):
            d.with_stage(replace(layout, **change), INFO).validate(tech)


def test_real_topology_choices(libraries, tmp_path):
    tech = libraries["base"]
    cases = dict(circuit_cases(tech))
    assert cases["shared"].production == cases["local"].production
    for variant, d in cases.items():
        dest = tmp_path / (variant + ".json")
        d.write(dest, tech)
        info = Design.load(dest, tech).validate(tech)
        assert info.summary()["machines"]["assembling-machine-2"] == (
            5 if variant == "shared" else 6
        )
        assert len(info.space.members["factory"]) == len(d.implementation.machines)
        for side in ("north", "south"):
            members = info.space.members[side + "-cell"]
            incoming = info.connectivity.cut(members)
            expected, rate = ("copper-cable", 270) if variant == "shared" else ("copper-plate", 135)
            assert sum(e.per_minute for e in incoming if e.material.name == expected) == rate
            assert sum(e.per_minute for e in incoming if e.destination == side) == 90


def test_space_age_geometry_and_coefficients(libraries):
    tech = libraries["space-age"]
    assert footprint("belt", tech.entities["splitter"], Pose(5, 6, 1)) == Rect(2, 2, 1, 2)
    assert footprint("emp", tech.entities["electromagnetic-plant"], Pose(4, 4)) == Rect(0, 0, 4, 4)
    ports = fluid_ports(tech.entities["assembling-machine-2"], Pose.tile(2, 2, 1))
    assert ports[0].turns == 1 and ports[0].position == (F(7, 2), F(5, 2))
    patch = Patch("uranium-ore", Rect(0, 0, 2, 2), 100)
    p = Problem("nauvis", 10, 10, (), (patch,), ())
    mine = operation(tech, p, Mining("u", patch.id, 1))
    assert mine.inputs == ((Material("sulfuric-acid", "fluid"), 1),)
    recycling = operation(tech, p, Process("reclaim", "copper-cable-recycling", 1))
    assert recycling.outputs == ((Material("copper-plate"), F(1, 8)),)
    with pytest.raises(DesignError, match="no compatible"):
        operation(tech, p, Process("egg", "pentapod-egg", 1, F(1, 2)))
    eggs = operation(tech, replace(p, surface="gleba"), Process("egg", "pentapod-egg", 1, F(1, 2)))
    assert eggs.outputs == ((Material("pentapod-egg"), F(5, 2)),)


def test_stock_probabilities(libraries):
    tech = libraries["space-age"]
    p = Problem("nauvis", 10, 10, (), (), ())
    uranium = operation(tech, p, Process("u", "uranium-processing", 1))
    assert [amount for _, amount in uranium.outputs] == [F(7, 1000), F(993, 1000)]


def test_temperature_specific_output_can_supply_unrestricted_target(sample):
    sample["recipe"]["sheet"]["results"] = [
        {"type": "fluid", "name": "water", "amount": 1, "temperature": 90}
    ]
    tech = Technology.from_dump(sample, "base", "unit")
    patch = Patch("ore", Rect(0, 0, 2, 2), 2)
    p = Problem("nauvis", 10, 10, (), (patch,), (Target("sink", "fluid", "water", 1, (0, 9)),))
    graph = Production((Process("process", "sheet", 1),), (Mining("mine", patch.id, 2),))
    implementation = Implementation(
        (Machine("d", "mine", "drill", 2), Machine("m", "process", "mill", 1)),
        (
            Transfer("raw", "d", "m", Material("ore"), 2),
            Transfer("hot", "m", "sink", Material("water", "fluid", temperature=90), 1),
        ),
    )
    d = Design.start(p, tech).with_stage(graph, INFO).with_stage(implementation, INFO)
    d.validate(tech)
    ore, hot = implementation.transfers
    wrong = replace(hot, material=Material("water", "fluid", temperature=20))
    with pytest.raises(DesignError, match="unknown out port"):
        d.with_stage(replace(implementation, transfers=(ore, wrong)), INFO).validate(tech)


def test_invalid_replacement_preserves_previous_checkpoint(mapped, tmp_path):
    d, tech = mapped
    path = tmp_path / "checkpoint.json"
    d.write(path, tech)
    bad = replace(d, layout=Layout(()))
    with pytest.raises(DesignError, match="missing machine placement"):
        bad.write(path, tech)
    assert Design.load(path, tech) == d


def test_design_cli(mapped, tmp_path, capsys, monkeypatch):
    from factorio_eda.__main__ import main

    d, tech = mapped
    library = tmp_path / "library.json"
    tech.write(library)
    source = tmp_path / "map.json"
    source.write_text(
        json.dumps(
            {
                "schema": 1,
                "surface": "nauvis",
                "size": [8, 8],
                "blocked": [],
                "patches": [],
                "targets": [
                    {"id": "a", "type": "item", "name": "ore", "per_minute": 1, "tile": [7, 7]}
                ],
            }
        )
    )
    dest = tmp_path / "design.json"

    def run(*args):
        monkeypatch.setattr("sys.argv", ["factorio_eda", *map(str, args)])
        main()
        return capsys.readouterr().out

    run("new-design", library, source, "--output", dest, "--seed", 12)
    assert json.loads(run("check-design", library, dest))["seed"] == 12
    d.write(dest, tech)
    group = json.loads(run("check-design", library, dest, "--group", "child"))
    assert group["members"] == ["m"] and len(group["boundary"]) == 3
    with pytest.raises(SystemExit) as error:
        run("new-design", library, source, "--output", source)
    assert error.value.code == 2
    assert "separate" in capsys.readouterr().err
