"""Single-recipe planning with the compiler's graded, per-cycle material balances."""

from collections import Counter
from fractions import Fraction
from math import ceil

from ..database import Process, QualityModules, operation
from ..database.flows import _terms
from ..problem import Problem, rate
from ..technology.library import Technology
from ..technology.quality import effects, fits, quality_factor, tiers

LIMITATIONS = (
    "Rates are long-run averages for one recipe. Supply all ingredients and remove all outputs.",
    "Machine counts assume continuous operation. Fuel, power, spoilage, beacons and research "
    "bonuses are excluded.",
    "Surface checks cover recipe and machine conditions. Research unlocks and local resource "
    "availability are not checked.",
)


def _productivity(proto):
    base = proto.get("effect_receiver", {}).get("base_effect", {})
    return Fraction(str(base.get("productivity", 0)))


def _quality(recipe):
    return recipe.get("allow_quality", True) and any(p["type"] == "item" for p in recipe["results"])


def _coefficient(row):
    # Recycling yields already include their fractional part. Use the same
    # probability and range handling as the synthesis pass.
    amount = sum(q for _, q in _terms([row]))
    return dict(
        name=row["name"],
        type=row["type"],
        amount=float(amount),
        **{
            k: row[k]
            for k in ("probability", "amount_min", "amount_max", "temperature")
            if k in row
        },
    )


def catalog(tech: Technology) -> dict:
    """Expose every generated recipe, including alternate and hidden recycling recipes."""
    modules = sorted(
        (
            key
            for key, proto in tech.items.items()
            if proto["type"] == "module" and proto.get("category") == "quality"
        ),
        key=lambda key: tech.items[key]["tier"],
    )
    recipes = {}
    equipment = set()
    for key, recipe in tech.recipes.items():
        machines = {surface: tech.machines_for(key, surface) for surface in tech.surfaces}
        for names in machines.values():
            equipment.update(names)
        recipes[key] = dict(
            category=recipe["category"],
            categories=recipe["categories"],
            seconds=recipe["energy_required"],
            hidden=recipe.get("hidden", False),
            conditions=recipe.get("surface_conditions", []),
            ingredients=[_coefficient(p) for p in recipe["ingredients"]],
            products=[_coefficient(p) for p in recipe["results"]],
            machines=machines,
            quality=bool(modules) and _quality(recipe),
            gradedInputs=any(p["type"] == "item" for p in recipe["ingredients"]),
        )
    machines = {}
    for key in sorted(equipment):
        proto = tech.entities[key]
        machines[key] = dict(
            speed=proto["crafting_speed"],
            slots=proto.get("module_slots", 0),
            productivity=float(_productivity(proto)),
            quality=bool(modules) and fits(proto, QualityModules(modules[0], 1)),
        )
    return dict(
        profile=tech.profile,
        version=tech.version,
        surfaces=list(tech.surfaces),
        grades=list(tiers(tech)),
        modules=modules,
        machines=machines,
        recipes=recipes,
        limitations=list(LIMITATIONS),
    )


def _modules(body, recipe, proto, grade):
    name = body.get("module")
    selected = name not in (None, "none")
    count = body.get("moduleCount", int(selected))
    if type(count) is not int or count < 0 or bool(count) != selected:
        raise ValueError("Choose a positive whole module count, or zero without a module.")
    if not selected:
        return None
    if not isinstance(name, str) or not _quality(recipe):
        raise ValueError("Choose a recipe that permits quality modules and produces items.")
    modules = QualityModules(name, count, grade)
    if not fits(proto, modules):
        raise ValueError("The selected machine cannot fit these quality modules.")
    return modules


def _rates(terms, cycles, target=None):
    amounts = Counter()
    for material, quantity in terms:
        amounts[material] += quantity * cycles
    rows = []
    for m, amount in amounts.items():
        row = dict(name=m.name, type=m.kind, quality=m.quality, rate=float(amount))
        if m.temperature is not None:
            row["temperature"] = float(m.temperature)
        if target is not None:
            row["target"] = (m.name, m.quality) == target
        rows.append(row)
    return rows


def calculate(tech: Technology, body: dict) -> dict:
    """Size a selected recipe for a gross output rate at one exact product grade."""
    if not isinstance(body, dict):
        raise ValueError("Choose a recipe and its production settings.")
    key = body.get("recipe")
    if not isinstance(key, str) or key not in tech.recipes:
        raise ValueError("Choose a recipe from the technology library.")
    recipe = tech.recipes[key]
    surface = body.get("surface", "nauvis")
    if not isinstance(surface, str) or surface not in tech.surfaces:
        raise ValueError("Choose a known surface.")
    machine = body.get("machine")
    if machine not in tech.machines_for(key, surface):
        raise ValueError(f"Choose a machine that can run {key} on {surface}.")
    proto = tech.entities[machine]
    product = body.get("product")
    result = next((p for p in recipe["results"] if p["name"] == product), None)
    if result is None:
        raise ValueError(f"Choose a product of {key}.")
    desired = rate(body.get("rate"))
    chain = tiers(tech)
    grade = body.get("recipeQuality", "normal")
    target = body.get("productQuality", grade if result["type"] == "item" else "normal")
    equipment = body.get("machineQuality", "normal")
    module_grade = body.get("moduleQuality", "normal")
    if any(q not in chain for q in (grade, target, equipment, module_grade)):
        raise ValueError("Choose available qualities for the recipe, product and equipment.")
    if result["type"] == "fluid" and target != "normal":
        raise ValueError("Fluids have normal quality only.")
    modules = _modules(body, recipe, proto, module_grade)
    bonus = _productivity(proto)
    # Even machines that consume fuel have a nominal crafting speed. The
    # single-recipe calculation reports recipe ports separately from fuel.
    process = Process(key, key, Fraction(1), bonus, grade, modules)
    op = operation(tech, Problem(surface, 1, 1, (), (), ()), process)
    coefficient = sum(q for m, q in op.outputs if m.name == product and m.quality == target)
    if not coefficient:
        raise ValueError(
            f"This setup cannot produce {target} {product}. "
            "Change the ingredient quality or quality modules."
        )
    cycles = desired / coefficient
    capacity = op.capacity(tech, machine, equipment)
    count = ceil(cycles / capacity)
    chance, speed = effects(tech, chain, modules)
    chance = min(1, chance * Fraction(str(tech.qualities[grade].get("next_probability", 0))))
    outputs = _rates(op.outputs, cycles, (product, target))
    notes = list(LIMITATIONS)
    if proto.get("energy_source", {}).get("type") == "burner":
        notes.append("This machine requires a separate fuel supply.")
    if recipe.get("hidden") and recipe["category"] != "recycling":
        notes.append("This hidden recipe may be unavailable in normal play.")
    if {m.name for m, _ in op.inputs} & {m.name for m, _ in op.outputs}:
        notes.append("Rates include returned ingredients. Recirculation would change net demand.")
    return dict(
        machine=machine,
        count=count,
        utilization=float(cycles / (count * capacity)),
        cyclesPerMinute=float(cycles),
        capacity=float(capacity),
        productivity=float(bonus),
        upgradeChance=float(chance) if grade != chain[-1] else 0.0,
        speedFactor=float(speed * quality_factor(tech, equipment)),
        inputs=_rates(op.inputs, cycles),
        outputs=outputs,
        byproducts=[row for row in outputs if not row["target"]],
        limitations=notes,
    )
