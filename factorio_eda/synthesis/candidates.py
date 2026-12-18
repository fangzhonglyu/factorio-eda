"""Enumerate compatible per-cycle activities, without choosing a topology."""

from dataclasses import dataclass, replace
from fractions import Fraction

from ..database import Draw, Material, Mining, Process, QualityModules, operation
from ..database.flows import Operation
from ..problem import Problem
from ..technology.library import Technology, matches
from ..technology.quality import effects, fits, tiers


@dataclass(frozen=True)
class Options:
    objective: str = "work"
    machines: tuple[str, ...] = ()
    recipes: tuple[str, ...] = ()
    machine_quality: str = "normal"
    quality_module: str = "auto"
    module_quality: str = "normal"
    localize: tuple[str, ...] = ()


@dataclass(frozen=True)
class Activity:
    row: Process | Mining | Draw
    operation: Operation
    capacity: Fraction | None

    @property
    def source(self):
        if isinstance(self.row, Mining):
            return ("patch", self.row.patch)
        if isinstance(self.row, Draw):
            return ("port", self.row.port)
        return None

    @property
    def draw(self):
        return sum(q for _, q in self.operation.outputs) if self.source else 0


def commodity(material: Material):
    # Stock recipe inputs have no temperature restrictions. Preserve actual temperatures on edges.
    return replace(material, temperature=None) if material.temperature is not None else material


def _module(tech, problem, opts, chain):
    if opts.machine_quality not in chain or opts.module_quality not in chain:
        raise ValueError(f"Equipment quality exceeds available tiers {chain}.")
    if opts.quality_module == "none":
        return None
    name = opts.quality_module
    if name == "auto":
        if not any(t.quality != "normal" for t in problem.targets):
            return None
        choices = [
            (p["tier"], name)
            for name, p in tech.items.items()
            if p.get("type") == "module" and p.get("category") == "quality"
        ]
        if not choices:
            return None
        name = max(choices)[1]
    module = QualityModules(name, 1, opts.module_quality)
    effects(tech, chain, module)
    return module


def select_machine(tech: Technology, op: Operation, grade: str, allowed: tuple[str, ...]):
    """Use the same capacity model for solving and for standalone mapping."""
    choices = [
        (op.capacity(tech, name, grade), name)
        for name in op.candidates
        if (not allowed or name in allowed)
        and tech.entities[name].get("energy_source", {}).get("type") != "burner"
    ]
    if not choices:
        raise ValueError(f"No permitted equipment among {op.candidates}.")
    return max(choices)


def activities(tech: Technology, problem: Problem, opts: Options) -> list[Activity]:
    """Keep all attainable alternatives, including recycling and disposal processes."""
    chain = tiers(tech, problem.quality_cap)
    module = _module(tech, problem, opts, chain)
    for selection, table in [
        (opts.recipes, tech.recipes),
        (opts.machines, tech.entities),
        (opts.localize, tech.items),
    ]:
        unknown = set(selection) - table.keys()
        if unknown:
            raise ValueError(f"Unknown synthesis selection {sorted(unknown)}.")
    if not module and all(t.quality == "normal" for t in problem.supplies):
        chain = ("normal",)
    surface = tech.surfaces[problem.surface]["properties"]

    def allowed(name):
        proto = tech.entities[name]
        return (
            (not opts.machines or name in opts.machines)
            and proto.get("energy_source", {}).get("type") != "burner"
            and matches(proto.get("surface_conditions", []), surface)
        )

    rows = []
    for port in problem.supplies:
        m = Material(port.name, port.kind, port.quality)
        rows.append(
            Activity(
                Draw(port.id, Fraction(1)),
                Operation((), ((m, Fraction(1)),), Fraction(), ()),
                None,
            )
        )

    def add(row, machines, can_upgrade):
        # Equivalent prototypes share a column. Faster machines dominate for all
        # three objectives when ingredients, effects and equipment grade agree.
        machines = sorted(machines)
        if not machines:
            return
        variants = [None]
        if module and can_upgrade:
            slots = max(
                tech.entities[name].get("module_slots", 0)
                if fits(tech.entities[name], module)
                else 0
                for name in machines
            )
            variants.extend(replace(module, count=n) for n in range(1, slots + 1))
        for modules in variants:
            candidate = replace(row, modules=modules)
            op = operation(tech, problem, candidate)
            capacity, _ = select_machine(tech, op, opts.machine_quality, opts.machines)
            rows.append(Activity(candidate, op, capacity))

    for patch in problem.patches:
        add(
            Mining("", patch.id, Fraction(1)),
            filter(allowed, tech.drills_for(patch.resource)),
            tech.resources[patch.resource]["category"] != "basic-fluid",
        )

    # Eliminate unreachable recipe families before expanding the quality dimension.
    # External ports supply water, imported goods and bootstrap ingredients.
    reachable = {(m.kind, m.name) for a in rows for m, _ in a.operation.outputs}
    pending = {}
    for name, recipe in sorted(tech.recipes.items()):
        if opts.recipes and name not in opts.recipes:
            continue
        if recipe.get("hidden") and "recycling" not in recipe.get(
            "categories", [recipe["category"]]
        ):
            continue
        if not recipe["ingredients"]:
            continue  # No free sources for triggered or externally fueled recipes.
        machines = [n for n in tech.machines_for(name, problem.surface) if allowed(n)]
        if machines:
            pending[name] = (machines, {(p["type"], p["name"]) for p in recipe["ingredients"]})
    while pending:
        ready = [name for name, (_, needs) in pending.items() if needs <= reachable]
        if not ready:
            break
        for name in ready:
            machines, needs = pending.pop(name)
            r = tech.recipes[name]
            reachable.update((p["type"], p["name"]) for p in r["results"])
            by_bonus = {}
            for n in machines:
                base = tech.entities[n].get("effect_receiver", {}).get("base_effect", {})
                by_bonus.setdefault(Fraction(str(base.get("productivity", 0))), []).append(n)
            grades = chain if any(kind == "item" for kind, _ in needs) else ("normal",)
            for grade in grades:
                upgrade = (
                    grade != chain[-1]
                    and r.get("allow_quality", True)
                    and any(p["type"] == "item" for p in r["results"])
                )
                for bonus, protos in by_bonus.items():
                    add(Process("", name, Fraction(1), bonus, grade), protos, upgrade)

    # A catalyst cycle cannot bootstrap itself. Keep only activities whose gross
    # inputs can become available from a source, including the exact item grade.
    known = set()
    needed = [{commodity(m) for m, _ in a.operation.inputs} for a in rows]
    while True:
        before = len(known)
        for row, required in zip(rows, needed, strict=True):
            if required <= known:
                known.update(commodity(m) for m, _ in row.operation.outputs)
        if len(known) == before:
            break
    return [row for row, required in zip(rows, needed, strict=True) if required <= known]
