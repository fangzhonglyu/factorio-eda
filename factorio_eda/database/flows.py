"""Derive gross material ports from technology. No routing or sharing policy lives here."""

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from fractions import Fraction
from math import ulp

from ..problem import Problem
from ..technology.library import Technology, matches
from ..technology.quality import distribution, effects, fits, quality_factor, tiers
from .checks import DesignError, compare, index, require_rate
from .records import Implementation, Machine, Material, Mining, Process, Production

Ports = Counter[tuple[str, str, Material]]


@dataclass(frozen=True)
class Operation:
    """Coefficients are per cycle, independent of the number and location of machines."""

    inputs: tuple[tuple[Material, Fraction], ...]
    outputs: tuple[tuple[Material, Fraction], ...]
    seconds: Fraction
    candidates: tuple[str, ...]
    speed_factor: Fraction = Fraction(1)

    def capacity(self, tech: Technology, prototype: str, grade: str) -> Fraction:
        proto = tech.entities[prototype]
        if proto["type"] == "mining-drill":
            speed = Fraction(str(proto["mining_speed"]))
        else:
            speed = Fraction(str(proto["crafting_speed"])) * quality_factor(tech, grade)
        return 60 * speed * self.speed_factor / self.seconds

    def add_ports(self, dest: Ports, owner: str, rate: Fraction):
        for side, terms in (("in", self.inputs), ("out", self.outputs)):
            for material, coefficient in terms:
                dest[owner, side, material] += rate * coefficient


def _probability(number) -> Fraction:
    # Lua's serialization of e.g. 0.007 can land one float step away. Only
    # recover a simpler ratio inside that step, never round entire balances.
    exact = Fraction(str(number))
    simple = exact.limit_denominator(1_000_000)
    return simple if abs(number - float(simple)) <= ulp(number) else exact


def _terms(rows, productivity=Fraction(), grades=(("normal", Fraction(1)),)):
    for row in rows:
        if "amount" in row:
            amount = Fraction(str(row["amount"]))
        else:
            amount = (Fraction(str(row["amount_min"])) + Fraction(str(row["amount_max"]))) / 2
        # In the data-stage dump fractional recycling amounts already include the
        # extra_count_fraction. Do not add that fraction a second time.
        ignored = Fraction(str(row.get("ignored_by_productivity", 0)))
        amount += max(amount - ignored, 0) * productivity
        amount *= _probability(row.get("probability", 1))
        temp = Fraction(str(row["temperature"])) if "temperature" in row else None
        if amount:
            if row["type"] == "fluid":
                yield Material(row["name"], "fluid", temperature=temp), amount
            else:
                for quality, share in grades:
                    yield Material(row["name"], quality=quality), amount * share


def operation(tech: Technology, problem: Problem, row: Process | Mining) -> Operation:
    """Expand a recipe or mining operation into quality-specific gross expectations."""
    chain = tiers(tech, problem.quality_cap)
    grade = row.quality if isinstance(row, Process) else "normal"
    if grade not in chain:
        raise DesignError("production", row.id, f"unavailable recipe quality {grade}")
    try:
        chance, speed = effects(tech, chain, row.modules)
    except ValueError as exc:
        raise DesignError("production", row.id, str(exc)) from exc
    grades = tuple(distribution(tech, chain, grade, chance))
    if isinstance(row, Process):
        recipe = tech.recipes.get(row.recipe)
        if recipe is None:
            raise DesignError("production", row.id, f"unknown recipe {row.recipe}")
        if grade != "normal" and not any(p["type"] == "item" for p in recipe["ingredients"]):
            raise DesignError("production", row.id, "quality recipe requires item ingredients")
        if row.modules and not recipe.get("allow_quality", True):
            raise DesignError("production", row.id, "recipe disallows quality modules")
        if row.productivity < 0:
            raise DesignError("production", row.id, "negative productivity")
        candidates = []
        for name in tech.machines_for(row.recipe, problem.surface):
            receiver = tech.entities[name].get("effect_receiver", {})
            bonus = receiver.get("base_effect", {}).get("productivity", 0)
            if Fraction(str(bonus)) == row.productivity and fits(tech.entities[name], row.modules):
                candidates.append(name)
        if not candidates:
            raise DesignError(
                "production",
                row.id,
                f"no compatible machine for {row.recipe} on {problem.surface} "
                f"with productivity {row.productivity}",
            )
        return Operation(
            tuple(_terms(recipe["ingredients"], grades=((grade, Fraction(1)),))),
            tuple(_terms(recipe["results"], row.productivity, grades)),
            Fraction(str(recipe["energy_required"])),
            tuple(candidates),
            speed,
        )

    patch = next((p for p in problem.patches if p.id == row.patch), None)
    if patch is None:
        raise DesignError("production", row.id, f"unknown patch {row.patch}")
    mining = tech.resources[patch.resource]["minable"]
    products = mining.get("results") or [
        {"type": "item", "name": mining["result"], "amount": mining.get("count", 1)}
    ]
    ingredients = ()
    if "required_fluid" in mining:
        # Factorio expresses mining fluid_amount per ten mining operations.
        ingredients = (
            (
                Material(mining["required_fluid"], "fluid"),
                Fraction(str(mining["fluid_amount"])) / 10,
            ),
        )
    surface = tech.surfaces[problem.surface]["properties"]
    candidates = tuple(
        name
        for name in tech.drills_for(patch.resource)
        if matches(tech.entities[name].get("surface_conditions", []), surface)
        and fits(tech.entities[name], row.modules)
    )
    if not candidates:
        raise DesignError("production", row.id, f"no compatible drill for {patch.resource}")
    return Operation(
        ingredients,
        tuple(_terms(products, grades=grades)),
        Fraction(str(mining["mining_time"])),
        candidates,
        speed,
    )


def terminal_ports(problem: Problem, graph: Production) -> Ports:
    ports = Counter(
        {(t.id, "in", Material(t.name, t.kind, t.quality)): t.per_minute for t in problem.targets}
    )
    supplies = {s.id: s for s in problem.supplies}
    for draw in graph.imports:
        port = supplies.get(draw.port)
        require_rate("production", draw.port, draw.per_minute)
        if not port or draw.per_minute > port.per_minute:
            raise DesignError("production", draw.port, "unknown or overdrawn external supply")
        key = port.id, "out", Material(port.name, port.kind, port.quality)
        if key in ports:
            raise DesignError("production", draw.port, "duplicate external draw")
        ports[key] = draw.per_minute
    return ports


def production_ports(
    tech: Technology, problem: Problem, graph: Production
) -> tuple[dict[str, Operation], Ports]:
    """Check aggregate rates without committing to any producer-consumer pairing."""
    rows = index(
        "production",
        (*graph.processes, *graph.mining),
        {t.id for t in (*problem.targets, *problem.supplies)},
    )
    ports = terminal_ports(problem, graph)
    operations = {}
    draws = Counter()
    for name, row in rows.items():
        require_rate("production", name, row.cycles_per_minute)
        op = operation(tech, problem, row)
        operations[name] = op
        op.add_ports(ports, name, row.cycles_per_minute)
        if isinstance(row, Mining):
            draws[row.patch] += row.cycles_per_minute * sum(q for _, q in op.outputs)
    for p in problem.patches:
        if draws[p.id] > p.max_per_minute:
            raise DesignError(
                "production", p.id, f"draw {draws[p.id]}/min exceeds supply {p.max_per_minute}/min"
            )
    balance = Counter()
    for (_, side, material), rate in ports.items():
        balance[material] += rate if side == "out" else -rate
    # Unspecified-temperature sinks can absorb explicitly heated or cooled
    # fluid. Keep the actual delivery temperature on the output and transfer.
    for material, residual in list(balance.items()):
        if material.temperature is not None and residual > 0:
            generic = replace(material, temperature=None)
            consumed = min(residual, max(0, -balance[generic]))
            balance[generic] += consumed
            balance[material] -= consumed
    for material, residual in balance.items():
        if residual:
            raise DesignError(
                "production",
                material.name,
                f"unbalanced {material.quality} {material.kind} on {problem.surface}, "
                f"{'surplus' if residual > 0 else 'deficit'} {abs(residual)}/min",
            )
    return operations, ports


def machine_ports(
    tech: Technology,
    problem: Problem,
    production: Production,
    instances: tuple[Machine, ...],
    ops: dict[str, Operation],
) -> Ports:
    machines = index(
        "implementation", instances, {t.id for t in (*problem.targets, *problem.supplies)}
    )
    loads = Counter()
    expected = terminal_ports(problem, production)
    chain = tiers(tech, problem.quality_cap)
    for name, machine in machines.items():
        require_rate("implementation", name, machine.cycles_per_minute)
        op = ops.get(machine.operation)
        if op is None:
            raise DesignError("implementation", name, f"unknown operation {machine.operation}")
        if machine.prototype not in op.candidates:
            raise DesignError("implementation", name, f"incompatible prototype {machine.prototype}")
        if machine.quality not in chain:
            raise DesignError(
                "implementation", name, f"unavailable machine quality {machine.quality}"
            )
        capacity = op.capacity(tech, machine.prototype, machine.quality)
        if machine.cycles_per_minute > capacity:
            raise DesignError(
                "implementation", name, f"load exceeds capacity {capacity} cycles/min"
            )
        loads[machine.operation] += machine.cycles_per_minute
        op.add_ports(expected, name, machine.cycles_per_minute)
    compare(
        "implementation",
        {r.id: r.cycles_per_minute for r in (*production.processes, *production.mining)},
        loads,
    )
    return expected


def check_transfers(graph: Implementation, expected: Ports):
    actual = Counter()
    for name, edge in index("implementation", graph.transfers).items():
        require_rate("implementation", name, edge.per_minute)
        for node, side in ((edge.source, "out"), (edge.destination, "in")):
            key = node, side, edge.material
            if side == "in" and key not in expected and edge.material.kind == "fluid":
                key = node, side, replace(edge.material, temperature=None)
            if key not in expected:
                raise DesignError(
                    "implementation", name, f"unknown {side} port {node} for {edge.material}"
                )
            actual[key] += edge.per_minute
    compare("implementation", expected, actual)


class Connectivity:
    """Derived adjacency lists retain parallel edges, rate splits and distinct sinks."""

    def __init__(self, graph: Implementation):
        self.incoming = defaultdict(list)
        self.outgoing = defaultdict(list)
        for edge in graph.transfers:
            self.outgoing[edge.source].append(edge)
            self.incoming[edge.destination].append(edge)

    def cut(self, members: set[str]):
        """External flow obligations of a group, preserving original transfer IDs."""
        return tuple(
            edge
            for node in sorted(members)
            for edge in (*self.incoming.get(node, ()), *self.outgoing.get(node, ()))
            if (edge.source in members) != (edge.destination in members)
        )
