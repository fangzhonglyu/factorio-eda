"""End-to-end checks independent of the hand-placed reference fixtures."""

import json
from collections import Counter
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

import pytest

from factorio_eda.blueprint import blueprint
from factorio_eda.database import (
    Design,
    DesignError,
    Layout,
    Material,
    Mining,
    PassInfo,
    Placement,
    Pose,
    Process,
    QualityModules,
    operation,
)
from factorio_eda.problem import Problem, Target
from factorio_eda.synthesis import Infeasible, Options, SynthesisError, synthesize
from factorio_eda.technology.library import Technology
from factorio_eda.technology.quality import distribution, effects, tiers
from factorio_eda.visualization import scene

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
MACHINES = ("assembling-machine-2", "electric-furnace", "electric-mining-drill")


def test_all_circuit_cases(benchmark, libraries, tmp_path):
    spec, root = benchmark
    tech = libraries["base"]
    for case in spec["cases"]:
        p = Problem.load(root / case["map"], tech)
        if not case["material_feasible"]:
            with pytest.raises(Infeasible, match="66.67%.*iron-ore"):
                synthesize(p, tech)
            continue
        d = synthesize(p, tech)
        report = d.validate(tech)
        totals = Counter()
        for (_, side, m), rate in report.production_ports.items():
            if side == "out":
                totals[m.name] += rate
        assert totals == spec["expected_per_minute"]
        assert report.summary()["machines"] == {
            "electric-mining-drill": 15,
            "electric-furnace": 13,
            "assembling-machine-3": 4,
        }
        assert d.layout is None
        for sink in p.targets:
            assert (
                sum(e.per_minute for e in report.connectivity.incoming[sink.id]) == sink.per_minute
            )
        path = tmp_path / "mapped.json"
        d.write(path, tech)
        assert Design.load(path, tech) == d


def test_mapping_can_localize_cable_per_consumer(libraries):
    tech = libraries["base"]
    p = Problem.load(EXAMPLES / "two-outputs.json", tech)
    opts = Options(machines=MACHINES)
    shared = synthesize(p, tech, opts)
    local = synthesize(p, tech, replace(opts, localize=("copper-cable",)))
    assert shared.production == local.production
    for d, n, fanout in [(shared, 3, 2), (local, 4, 1)]:
        cables = [m for m in d.implementation.machines if m.operation == "copper-cable"]
        assert len(cables) == n
        ports = d.validate(tech).connectivity
        assert max(len(ports.outgoing[m.id]) for m in cables) == fanout
        assert sum(m.cycles_per_minute for m in cables) == 270
    with pytest.raises(SynthesisError, match="No internal producer"):
        synthesize(p, tech, Options(localize=("battery",)))


@pytest.mark.parametrize("objective", ["resources", "work", "machines"])
def test_alternate_recipes_and_integer_capacity(sample, objective):
    # One fast mill consumes more ore than two slow mills.
    sample["recipe"]["slow"] = {
        "type": "recipe",
        "name": "slow",
        "energy_required": 5,
        "ingredients": [{"type": "item", "name": "ore", "amount": 1}],
        "results": [{"type": "item", "name": "sheet", "amount": 1}],
    }
    sample["recipe"]["sheet"]["energy_required"] = 1
    t = Technology.from_dump(sample, "base", "test")
    p = Problem(
        "nauvis",
        20,
        20,
        (),
        (),
        (Target("d", "item", "sheet", F(20), (19, 0)),),
        (Target("s", "item", "ore", F(60), (0, 0)),),
    )
    d = synthesize(p, t, Options(objective=objective))
    assert d.production.processes[0].recipe == ("slow" if objective == "resources" else "sheet")
    assert len(d.implementation.machines) == (2 if objective == "resources" else 1)
    restricted = synthesize(p, t, Options(recipes=("slow",)))
    assert restricted.production.imports[0].per_minute == 20


def test_capacity_limited_substitution_and_exact_recovery(sample):
    sample["recipe"]["efficient"] = {
        "type": "recipe",
        "name": "efficient",
        "energy_required": 3,
        "ingredients": [{"type": "item", "name": "ore", "amount": 1}],
        "results": [{"type": "item", "name": "sheet", "amount": 1}],
    }
    tech = Technology.from_dump(sample, "base", "test")
    p = Problem(
        "nauvis",
        10,
        10,
        (),
        (),
        (Target("out", "item", "sheet", F(10), (9, 0)),),
        (Target("in", "item", "ore", F(40, 3), (0, 0)),),
    )
    d = synthesize(p, tech, production_only=True)
    assert d.stage == "production"
    assert {r.recipe: r.cycles_per_minute for r in d.production.processes} == {
        "efficient": F(20, 3),
        "sheet": F(10, 3),
    }
    assert d.production.imports[0].per_minute == F(40, 3)


def test_byproducts_must_have_consumers(sample):
    sample["recipe"]["sheet"]["results"].append({"type": "fluid", "name": "water", "amount": 2})
    t = Technology.from_dump(sample, "base", "v")
    p = Problem(
        "nauvis",
        10,
        10,
        (),
        (),
        (Target("a", "item", "sheet", 1, (9, 1)),),
        (Target("ore", "item", "ore", 4, (0, 2)),),
    )
    with pytest.raises(Infeasible, match="coproduct"):
        synthesize(p, t)
    p = replace(p, targets=(*p.targets, Target("b", "fluid", "water", 2, (9, 2))))
    d = synthesize(p, t)
    assert d.production.processes[0].cycles_per_minute == 1


def test_no_free_source_from_unseeded_cycle(sample):
    sample["recipe"]["sheet"]["ingredients"] = [{"type": "item", "name": "sheet", "amount": 1}]
    sample["recipe"]["sheet"]["results"][0]["amount"] = 2
    t = Technology.from_dump(sample, "base", "v")
    p = Problem("nauvis", 10, 10, (), (), (Target("sink", "item", "sheet", 1, (9, 9)),))
    with pytest.raises(Infeasible, match="No reachable source"):
        synthesize(p, t)


def test_quality_chain_and_module_rounding(libraries):
    t = libraries["space-age"]
    chain = tiers(t)
    assert chain == ("normal", "uncommon", "rare", "epic", "legendary")
    chance, speed = effects(t, chain, QualityModules("quality-module-3", 4, "legendary"))
    assert (chance, speed) == (F(1, 4), F(4, 5))
    grade = dict(distribution(t, chain, "normal", F(1, 10)))
    assert grade == dict(
        normal=F(9, 10),
        uncommon=F(9, 100),
        rare=F(9, 1000),
        epic=F(9, 10000),
        legendary=F(1, 10000),
    )
    assert sum(grade.values()) == 1
    assert dict(distribution(t, chain, "epic", F(1, 10))) == {
        "epic": F(9, 10),
        "legendary": F(1, 10),
    }
    assert dict(distribution(t, tiers(t, "rare"), "uncommon", F(1, 10))) == {
        "uncommon": F(9, 10),
        "rare": F(1, 10),
    }


def test_quality_cable(libraries, tmp_path):
    t = libraries["space-age"]
    p = Problem.load(EXAMPLES / "space-age/graded-cable.json", t)
    opts = Options(machines=("assembling-machine-3",), recipes=("copper-cable",))
    d = synthesize(p, t, opts)
    assert len(d.implementation.machines) == 1
    assert d.production.processes[0].modules == QualityModules("quality-module-3", 4)
    assert {
        e.material.quality: e.per_minute for e in d.implementation.transfers if e.source != "plates"
    } == {"normal": 180, "uncommon": 18, "rare": 2}
    assert d.production.imports[0].per_minute == 100
    data = scene(d.validate(t), t, "demo")
    assert {link["material"]["quality"] for link in data["flow"]["links"]} == {
        "rare",
        "uncommon",
        "normal",
    }
    assert any(n.get("supply") for n in data["instances"])
    f = tmp_path / "quality.json"
    d.write(f, t)
    assert Design.load(f, t) == d
    with pytest.raises(Infeasible):
        synthesize(p, t, replace(opts, quality_module="none"))
    with pytest.raises(Infeasible):
        synthesize(replace(p, targets=(p.targets[-1],)), t, opts)


def test_machine_grade_is_independent_of_product_and_drill_speed(libraries):
    t = libraries["space-age"]
    p = Problem.load(EXAMPLES / "space-age/rare-plates.json", t)
    op = operation(t, p, Process("c", "copper-cable", 1, quality="uncommon"))
    assert op.inputs[0][0].quality == "uncommon"
    assert op.outputs[0][0].quality == "uncommon"
    assert op.capacity(t, "assembling-machine-3", "rare") == 240
    drill = operation(
        t, p, Mining("ore", p.patches[0].id, 30, QualityModules("quality-module-3", 2))
    )
    assert drill.capacity(t, "electric-mining-drill", "rare") == 27
    assert sum(q for m, q in drill.outputs if m.quality == "rare") == F(1, 200)
    with pytest.raises(DesignError, match="no compatible"):
        operation(
            t, p, Process("c", "copper-cable", 1, modules=QualityModules("quality-module-3", 5))
        )
    with pytest.raises(DesignError, match="disallows"):
        operation(
            t,
            p,
            Process(
                "k", "kovarex-enrichment-process", 1, modules=QualityModules("quality-module", 1)
            ),
        )


def test_quality_validation_and_fluids(libraries):
    t = libraries["space-age"]
    p = Problem.load(EXAMPLES / "open.json", t)
    with pytest.raises(ValueError, match="quality"):
        replace(p, targets=(replace(p.targets[0], quality="uncommon"),)).validate(libraries["base"])
    with pytest.raises(ValueError, match="Fluids"):
        replace(p, targets=(Target("w", "fluid", "water", 10, (0, 0), "rare"),)).validate(t)
    with pytest.raises(ValueError, match="quality"):
        replace(p, quality_cap="rare", targets=(replace(p.targets[0], quality="epic"),)).validate(t)
    op = operation(t, p, Process("c", "concrete", 1, quality="rare"))
    assert {(m.kind, m.quality) for m, _ in op.inputs} == {("item", "rare"), ("fluid", "normal")}
    with pytest.raises(DesignError, match="item ingredients"):
        operation(t, p, Process("c", "basic-oil-processing", 1, quality="rare"))


def test_grade_preserving_supplies_and_blueprint(libraries):
    t = libraries["space-age"]
    p = Problem(
        "nauvis",
        20,
        20,
        (),
        (),
        (Target("deliver", "item", "copper-cable", 240, (19, 0), "rare"),),
        (Target("feed", "item", "copper-plate", 120, (0, 0), "rare"),),
    )
    opts = Options(
        recipes=("copper-cable",),
        machines=("assembling-machine-3",),
        quality_module="none",
        machine_quality="epic",
    )
    d = synthesize(p, t, opts)
    assert all(e.material.quality == "rare" for e in d.implementation.transfers)
    m = d.implementation.machines[0]
    placed = d.with_stage(Layout((Placement(m.id, Pose.tile(5, 5)),)), PassInfo("test", "1"))
    bp = blueprint(placed.validate(t), t, layout_only=True)["blueprint"]["entities"][0]
    assert bp["quality"] == "epic" and bp["recipe_quality"] == "rare"
    p = replace(p, supplies=(replace(p.supplies[0], quality="normal"),))
    with pytest.raises(Infeasible, match="rare"):
        synthesize(p, t, opts)


def test_recycling_handles_off_grade_materials(libraries):
    t = libraries["space-age"]
    p = Problem.load(EXAMPLES / "space-age/rare-plates.json", t)
    opts = Options(recipes=("iron-plate", "iron-ore-recycling", "iron-plate-recycling"))
    d = synthesize(p, t, opts)
    assert any(m.prototype == "recycler" for m in d.implementation.machines)
    assert any(r.modules for r in d.production.mining)
    assert (
        sum(
            e.per_minute
            for e in d.implementation.transfers
            if e.destination == "export" and e.material == Material("iron-plate", quality="rare")
        )
        == 5
    )
    assert sum(r.cycles_per_minute for r in d.production.mining) <= 240
    d.validate(t)


def test_recycling_rolls_and_multiple_crafting_categories(libraries):
    tech = libraries["space-age"]
    p = Problem.load(EXAMPLES / "open.json", tech)
    scrap = operation(tech, p, Process("scrap", "scrap-recycling", 1))
    output = {m.name: q for m, q in scrap.outputs}
    assert output["solid-fuel"] == F(7, 100)
    assert output["battery"] == output["stone"] == F(1, 25)
    assert sum(output.values()) == F(3, 5)
    recovery = operation(tech, p, Process("c", "electronic-circuit-recycling", 1))
    assert dict(recovery.outputs) == {
        Material("iron-plate"): F(1, 4),
        Material("copper-cable"): F(3, 4),
    }
    emf = operation(tech, p, Process("emf", "electronic-circuit", 1, F(1, 2)))
    assert emf.candidates == ("electromagnetic-plant",)
    assert emf.outputs == ((Material("electronic-circuit"), F(3, 2)),)


def test_migrate_normal_checkpoint(libraries, tmp_path):
    tech = libraries["base"]
    d = synthesize(Problem.load(EXAMPLES / "open.json", tech), tech)
    f = tmp_path / "old.json"
    d.write(f, tech)
    old = json.loads(f.read_text())
    old["schema"] = 1
    for t in old["problem"]["targets"]:
        t.pop("lane")
    old["problem"].pop("supplies")
    old["problem"].pop("quality_cap")
    old["production"].pop("imports")
    for entry in old["problem"]["targets"] + old["implementation"]["machines"]:
        entry.pop("quality")
    for entry in old["production"]["processes"]:
        entry.pop("quality")
        entry.pop("modules")
    for entry in old["production"]["mining"]:
        entry.pop("modules")
    f.write_text(json.dumps(old))
    assert Design.load(f, tech) == d


def test_mapping_replays_saved_production_without_solver(libraries, tmp_path, monkeypatch):
    from factorio_eda import synthesis

    tech = libraries["base"]
    p = Problem.load(EXAMPLES / "two-outputs.json", tech)
    d = synthesize(p, tech, Options(machines=MACHINES), production_only=True)
    f = tmp_path / "logical.json"
    d.write(f, tech)
    monkeypatch.setattr(synthesis, "solve", lambda *_: pytest.fail("must not re-solve"))
    saved = Design.load(f, tech)
    shared = synthesis.remap(saved, tech)
    local = synthesis.remap(saved, tech, localize=("copper-cable",))
    faster = synthesis.remap(shared, tech, machines=())
    assert shared.production is local.production is faster.production
    assert [len(case.implementation.machines) for case in (shared, local, faster)] == [33, 34, 32]
    assert saved.implementation is None
    with pytest.raises(ValueError, match="No permitted"):
        synthesis.remap(saved, tech, machines=("electric-mining-drill",))
