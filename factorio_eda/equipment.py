"""Physical production equipment shared by the Nauvis and Vulcanus row emitters."""

from fractions import Fraction

SPEED = ("speed-module", "speed-module-2", "speed-module-3")
PRODUCTIVITY = ("productivity-module", "productivity-module-2", "productivity-module-3")
EFFICIENCY = ("efficiency-module", "efficiency-module-2", "efficiency-module-3")
MODULES = SPEED + PRODUCTIVITY + EFFICIENCY
ASSEMBLERS = tuple(f"assembling-machine-{n}" for n in range(1, 4))
BUILDINGS = (*ASSEMBLERS, "electric-furnace", "chemical-plant", "oil-refinery", "foundry")


def normalize_equipment(settings):
    """None means automatic slot assignment. [] deliberately leaves every slot empty."""

    def modules(values):
        if not isinstance(values, list) or len(values) > 4 or any(k not in MODULES for k in values):
            raise ValueError("Choose up to four speed, productivity or efficiency modules")
        return values.copy()

    raw = settings.get("overrides", {})
    if not isinstance(raw, dict):
        raise ValueError("Expected equipment overrides by recipe")
    choices = {}
    for recipe, rule in raw.items():
        if (
            not isinstance(recipe, str)
            or not recipe
            or not isinstance(rule, dict)
            or not rule
            or rule.keys() - {"building", "modules"}
        ):
            raise ValueError("Choose a building or modules for each recipe")
        choice = {}
        if "building" in rule:
            if rule["building"] not in BUILDINGS:
                raise ValueError(f"Unsupported production building for {recipe}")
            choice["building"] = rule["building"]
        if "modules" in rule:
            choice["modules"] = modules(rule["modules"])
        choices[recipe] = choice
    template = settings.get("template")
    return dict(overrides=choices, template=None if template is None else modules(template))


def choices(tech, recipe, machine, surface):
    """Keep the production row's footprint, fuel supply and fluid sockets compatible."""
    options = tech.machines_for(recipe, surface)
    supported = [machine]
    if machine in ASSEMBLERS or surface == "vulcanus":
        supported = [*ASSEMBLERS]
        if machine not in ASSEMBLERS:
            supported.append(machine)
    return [k for k in supported if k in options]


def catalog(tech):
    return dict(
        slots={k: tech.entities[k].get("module_slots", 0) for k in BUILDINGS if k in tech.entities},
        modules={k: tech.items[k]["effect"] for k in MODULES if k in tech.items},
        productivity=[k for k, r in tech.recipes.items() if r.get("allow_productivity")],
        assemblers={
            surface: {
                recipe: machines
                for recipe in tech.recipes
                if (machines := choices(tech, recipe, ASSEMBLERS[-1], surface))
            }
            for surface in ("nauvis", "vulcanus")
            if surface in tech.surfaces
        },
    )


def select(tech, recipe, machine, surface, settings, available=lambda _: True):
    """Resolve explicit equipment strictly. A template fills only compatible open slots."""
    rule = settings["overrides"].get(recipe, {})
    valid = choices(tech, recipe, machine, surface)
    if "building" in rule:
        machine = rule["building"]
        if machine not in valid:
            raise ValueError(f"{machine} cannot make {recipe} in this row")
        if not available(machine):
            raise ValueError(f"{machine} requires locked research for {recipe}")
    elif machine in ASSEMBLERS:
        options = [k for k in ASSEMBLERS[: settings["assembler"]] if k in valid]
        if not options:
            raise ValueError(f"{recipe} requires a higher assembler tier with compatible ports")
        machine = next((k for k in reversed(options) if available(k)), None)
        if machine is None:
            raise ValueError(f"{recipe} requires locked research for {options[0]}")

    def allowed(module):
        return (
            module in tech.items
            and available(module)
            and (module not in PRODUCTIVITY or tech.recipes[recipe].get("allow_productivity"))
        )

    slots = tech.entities[machine].get("module_slots", 0)
    if "modules" in rule:
        loadout = rule["modules"]
        if len(loadout) > slots:
            raise ValueError(f"{machine} has only {slots} module slots for {recipe}")
        for module in loadout:
            if not allowed(module):
                raise ValueError(f"{module} is locked or incompatible with {recipe}")
    elif settings["template"] is not None:
        loadout = [k for k in settings["template"] if allowed(k)][:slots]
    else:
        loadout = None
    return machine, loadout


def effect(tech, loadout, kind):
    return sum((Fraction(str(tech.items[k]["effect"].get(kind, 0))) for k in loadout), Fraction())


def fixed_equipment(step):
    """Fields shared by preview, placement, refinement and the blueprint writer."""
    if "loadout" in step:
        return dict(loadout=step["loadout"], modules=len(step["loadout"]), fixed_equipment=True)
    return dict(fixed_equipment=True) if step.get("fixed_equipment") else {}
