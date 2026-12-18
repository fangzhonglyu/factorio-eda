"""Size a Vulcanus production chain with exact material balances."""

from collections import Counter
from dataclasses import replace
from fractions import Fraction
from math import ceil, isfinite

from .. import equipment
from ..database import Process, operation
from ..database.flows import _terms
from ..problem import Problem, Target

LOCAL = ("tungsten-ore", "coal", "calcite", "lava", "sulfuric-acid")
MACHINES = ("foundry", "chemical-plant", "oil-refinery", "assembling-machine-3", "electric-furnace")
MAX_MACHINES = 128

# One source per product. The lava processes supply stone as a co-product.
# Other ingredients without a local recipe are supplied by the landing pad.
RECIPES = (
    "metallurgic-science-pack",
    "tungsten-carbide",
    "tungsten-plate",
    "foundry",
    "big-mining-drill",
    "turbo-transport-belt",
    "turbo-underground-belt",
    "turbo-splitter",
    "molten-iron-from-lava",
    "molten-copper-from-lava",
    "casting-iron",
    "casting-steel",
    "casting-copper",
    "casting-iron-gear-wheel",
    "casting-iron-stick",
    "casting-copper-cable",
    "casting-pipe",
    "casting-pipe-to-ground",
    "casting-low-density-structure",
    "concrete-from-molten-iron",
    "refined-concrete",
    "stone-brick",
    "landfill",
    "carbon",
    "acid-neutralisation",
    "steam-condensation",
    "simple-coal-liquefaction",
    "lubricant",
    "electronic-circuit",
    "advanced-circuit",
    "processing-unit",
    "engine-unit",
    "electric-engine-unit",
    "artillery-shell",
    "artillery-turret",
    "artillery-wagon",
    "cliff-explosives",
)


def _machine(tech, recipe):
    """Respect surface restrictions and the number of usable fluid connections."""
    row = tech.recipes[recipe]
    inputs = sum(p["type"] == "fluid" for p in row["ingredients"])
    outputs = sum(p["type"] == "fluid" for p in row["results"])
    if inputs > 2 or outputs > 1 or len(row["results"]) - outputs > 1:
        return None
    options = tech.machines_for(recipe, "vulcanus")
    for name in MACHINES:
        if name not in options:
            continue
        ports = Counter(p["production_type"] for p in tech.entities[name].get("fluid_boxes", ()))
        if ports["input"] >= inputs and ports["output"] >= outputs:
            return name


def catalog(tech):
    """Products supported by this layout, keyed by item or fluid name."""
    if "vulcanus" not in tech.surfaces:
        return {}
    return {
        tech.recipes[r]["results"][0]["name"]: r
        for r in RECIPES
        if r in tech.recipes and _machine(tech, r)
    }


def _rates(terms, crafts):
    return {p.name: float(amount * crafts) for p, amount in terms}


def production_targets(record):
    """Gross production includes material consumed by other rows before export.

    Older records without a production graph can only report their net targets.
    """
    totals = Counter()
    for step in record.get("steps", ()):
        totals.update(step["outputs"])
    return {name: totals.get(name, rate) for name, rate in record["targets"].items()}


def import_choices(tech, recipes, requested):
    """Find optional deliveries even when making everything would exceed the site limit."""
    # Visit the complete chain first so the UI can change import choices
    # without losing optional upstream ingredients.
    available, visited = set(), set()

    def choices(name):
        if name in visited or name not in recipes:
            return
        visited.add(name)
        for part in tech.recipes[recipes[name]]["ingredients"]:
            k = part["name"]
            if part["type"] == "item" and k not in requested and (k in recipes or k in LOCAL):
                available.add(k)
            choices(k)

    for name in requested:
        choices(name)
    return sorted(available)


def plan(tech, targets, imports=(), *, synthesis=None):
    """Share intermediate steps, then reconcile local and orbital supplies per minute."""
    recipes = catalog(tech)
    if not recipes:
        raise ValueError("Vulcanus requires a Space Age technology library")
    if not isinstance(targets, dict) or not targets:
        raise ValueError("Select at least one Vulcanus product")
    requested = {}
    for name, value in targets.items():
        if name not in recipes:
            raise ValueError(f"Unsupported Vulcanus product {name}")
        maximum = 72000 if name in tech.fluids else 1500
        if type(value) not in (float, int) or not 0 < value <= maximum or not isfinite(value):
            raise ValueError(f"Choose a positive {name} rate up to {maximum}/min")
        requested[name] = Fraction(str(value))
    if not isinstance(imports, (tuple, list, set, frozenset)) or any(
        not isinstance(k, str) for k in imports
    ):
        raise ValueError("Choose a list of solid imports")
    cargo = set(imports)
    if cargo & tech.fluids.keys():
        raise ValueError("Only solid items can be delivered to the cargo landing pad")
    if cargo & requested.keys():
        raise ValueError("A Vulcanus target cannot also be imported")
    available = set(import_choices(tech, recipes, requested))
    if cargo - available:
        raise ValueError("Unsupported Vulcanus import " + ", ".join(sorted(cargo - available)))
    ports = tuple(
        Target(name, "fluid" if name in tech.fluids else "item", name, qty, (i, 0))
        for i, (name, qty) in enumerate(requested.items())
    )
    problem = Problem("vulcanus", len(ports), 1, (), (), ports)
    steps = {}

    def visit(name):
        if name in cargo or name in steps or name not in recipes:
            return
        recipe = recipes[name]
        machine = _machine(tech, recipe)
        loadout = None
        if synthesis:
            machine, loadout = equipment.select(tech, recipe, machine, "vulcanus", synthesis)
        receiver = tech.entities[machine].get("effect_receiver", {})
        bonus = Fraction(str(receiver.get("base_effect", {}).get("productivity", 0)))
        op = operation(tech, problem, Process(name, recipe, Fraction(1), bonus))
        if loadout:
            # Productive casting changes the molten metal bill and stone
            # surplus. Rebalance the entire chain before packing any rows.
            total = bonus + equipment.effect(tech, loadout, "productivity")
            op = replace(
                op,
                outputs=tuple(_terms(tech.recipes[recipe]["results"], total)),
                speed_factor=1 + equipment.effect(tech, loadout, "speed"),
            )
        for material, _ in op.inputs:
            visit(material.name)
        steps[name] = recipe, machine, op, loadout

    for name in requested:
        visit(name)
    demand = Counter(requested)
    rows = []
    machines = 0
    for name in reversed(steps):
        recipe, machine, op, loadout = steps[name]
        crafts = demand[name] / next(q for p, q in op.outputs if p.name == name)
        capacity = op.capacity(tech, machine, "normal")
        count = ceil(crafts / capacity)
        machines += count
        if machines > MAX_MACHINES:
            raise ValueError(
                f"Vulcanus layouts support up to {MAX_MACHINES} machines. "
                "Lower rates or import more intermediates."
            )
        for p, amount in op.inputs:
            demand[p.name] += crafts * amount
        for p, amount in op.outputs:
            demand[p.name] -= crafts * amount
        rows.append(
            dict(
                recipe=recipe,
                machine=machine,
                count=count,
                inputs=_rates(op.inputs, crafts),
                outputs=_rates(op.outputs, crafts),
                utilization=float(crafts / (capacity * count)),
                **({"loadout": loadout} if loadout is not None else {}),
                **(
                    {"fixed_equipment": True}
                    if synthesis and recipe in synthesis["overrides"]
                    else {}
                ),
            )
        )

    local, delivered, surplus = {}, {}, {}
    for name, qty in demand.items():
        if qty < 0:
            surplus[name] = float(-qty)
        elif qty > 0:
            if name in LOCAL and name not in cargo:
                local[name] = float(qty)
            elif name in tech.items:
                delivered[name] = float(qty)
            else:
                raise ValueError(f"Missing local fluid source for {name}")
    return dict(
        targets={k: float(q) for k, q in requested.items()},
        steps=list(reversed(rows)),
        local=local,
        imports=delivered,
        surplus=surplus,
        availableImports=sorted(available),
    )
