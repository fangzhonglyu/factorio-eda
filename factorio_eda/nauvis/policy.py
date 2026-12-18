"""Per-design choice of Nauvis production technology and physical row inventory."""

from collections import Counter, defaultdict
from copy import copy
from fractions import Fraction

from ..optimization import module_bill

DEFAULT_POLICY = dict(assembler=3, beacons="shared", speed=3, productivity=3, locked=[])
SPEED = ("speed-module", "speed-module-2", "speed-module-3")
PRODUCTIVITY = ("productivity-module", "productivity-module-2", "productivity-module-3")
ASSEMBLERS = tuple(f"assembling-machine-{n}" for n in range(1, 4))


def normalize(settings):
    if settings is None:
        settings = {}
    if not isinstance(settings, dict):
        raise ValueError("Expected synthesis settings")
    result = {**DEFAULT_POLICY, **settings}
    for key, minimum in (("assembler", 1), ("speed", 0), ("productivity", 0)):
        value = result[key]
        if type(value) is not int or not minimum <= value <= 3:
            raise ValueError(f"Choose {key} tier {minimum} through 3")
    if result["beacons"] not in ("off", "rows", "shared"):
        raise ValueError("Choose off, rows or shared for beacons")
    locked = result["locked"]
    if not isinstance(locked, list) or any(not isinstance(k, str) for k in locked):
        raise ValueError("Expected a list of locked technology names")
    result["locked"] = sorted(set(locked))
    return {key: result[key] for key in DEFAULT_POLICY}


def _unlocks(technology):
    return sorted(
        effect["recipe"]
        for effect in technology.get("effects", ())
        if effect["type"] == "unlock-recipe"
    )


def catalog(tech):
    """Use the same research graph for the controls and synthesis decisions."""
    relevant = set()

    def include(name):
        if name not in relevant:
            relevant.add(name)
            for prerequisite in tech.research[name].get("prerequisites", ()):
                include(prerequisite)

    for name, technology in tech.research.items():
        if _unlocks(technology):
            include(name)
    return dict(
        defaults=normalize(None),
        technologies=[
            dict(name=name, unlocks=_unlocks(t), prerequisites=t.get("prerequisites", []))
            for name, t in sorted(tech.research.items())
            if name in relevant
        ],
    )


def _settings(f):
    return getattr(f, "policy", None) or DEFAULT_POLICY


def _research(f):
    """Index alternative recipe unlocks and their transitive prerequisites per design."""
    locked = frozenset(_settings(f)["locked"])
    if getattr(f, "_research_locked", None) != locked:
        graph = f.tech.research
        unknown = locked - graph.keys()
        if unknown:
            raise ValueError("Unknown technology " + ", ".join(sorted(unknown)))
        closures = {}
        recipes = defaultdict(list)

        def closure(key):
            if key not in closures:
                deps = graph[key].get("prerequisites", ())
                closures[key] = {key}.union(*(closure(p) for p in deps))
            return closures[key]

        for key, technology in graph.items():
            for name in _unlocks(technology):
                recipes[name].append(closure(key))
        f._research_locked = locked
        f._research_paths = dict(recipes)
    return f._research_paths


def _requirements(f, name):
    paths = _research(f).get(name)
    if not paths:
        return set()
    # Prefer an unlocked route, then the one requiring fewer technologies.
    return min(paths, key=lambda path: (len(path & f._research_locked), len(path)))


def available(f, name):
    """Whether the recipe producing a building, module or product is unlocked."""
    return not _settings(f)["locked"] or _requirements(f, name).isdisjoint(f._research_locked)


def _require(f, name):
    requirements = _requirements(f, name)
    missing = requirements & f._research_locked
    if missing:
        raise ValueError(f"{name} requires locked research " + ", ".join(sorted(missing)))
    return requirements


def speed_options(f):
    return tuple(k for k in SPEED[: _settings(f)["speed"]] if available(f, k))


def speed_module(f):
    return next(reversed(speed_options(f)), None)


def speed_bonus(f):
    module = speed_module(f)
    return Fraction(str(f.tech.items[module]["effect"]["speed"])) if module else Fraction(0)


def productivity_module(f):
    options = PRODUCTIVITY[: _settings(f)["productivity"]]
    return next((k for k in reversed(options) if available(f, k)), None)


def beacon_mode(f):
    if not speed_module(f) or not available(f, "beacon"):
        return "off"
    return _settings(f)["beacons"]


def _select(f):
    machines = {}
    for recipe, previous in f.types.items():
        _require(f, recipe)
        if previous not in ASSEMBLERS:
            _require(f, previous)
            machines[recipe] = previous
            continue
        valid = f.tech.machines_for(recipe, "nauvis")
        candidates = [k for k in ASSEMBLERS[: f.policy["assembler"]] if k in valid]
        if not candidates:
            raise ValueError(f"{recipe} requires a higher assembler tier with compatible ports")
        for machine in reversed(candidates):
            if available(f, machine):
                machines[recipe] = machine
                break
        else:
            _require(f, candidates[0])
    return machines


def _canvas(f):
    preview = copy(f)
    preview.entities = []
    preview.blocked, preview.occupied, preview.sockets = set(), set(), set()
    preview.passages = []
    return preview


def realize_row(f, bank):
    """Use the physical emitter on an empty canvas to count exactly the chosen loadouts."""
    from .belts.fluids import _header_line, _mixed
    from .belts.mosaic import Site, stage

    preview = _canvas(f)
    _, _, centers = stage(preview, copy(bank), Site(0, 0), 1, dict.fromkeys(bank.sources, 1))
    if f.fluid(bank.key):
        for (y, fluid), xs in _mixed(preview, [(bank.key, 0, centers)]).items():
            _header_line(preview, range(min(xs), max(xs) + 1), y, fluid)
    return preview.entities


def realize_refinery(f):
    """Emit both process faces and the shared headers up to the external pipe ports."""
    from .belts.fluids import plumb

    if "advanced-oil-processing" not in f.cycles:
        return []
    preview = _canvas(f)
    preview.count = dict(f.count)
    preview.external_refinery = True
    # Terrain-dependent supply pipes and fixed external pins belong to placement.
    preview.raw, preview.inlets = {}, {}
    plumb(preview, [], west=0, refinery_y=7, water_y=31, inset=True)
    return preview.entities


def synthesize(f, settings, send=None):
    """Map planned demands to concrete rows, preserving the exact material balance."""
    from .belts.mosaic import configure_banks
    from .belts.plan import mapping

    f.policy = normalize(settings)
    _research(f)
    if send:
        send("stage", "Choosing unlocked production machines and modules")
    f.types = _select(f)
    f.banks = mapping(f)
    if send:
        send("stage", "Sizing production rows and pricing shared beacons")
    configure_banks(f, f.banks, paired=True, share=True)

    by_recipe = defaultdict(list)
    for bank in f.banks.values():
        if not bank.n:
            continue
        for entity in realize_row(f, bank):
            if entity.get("recipe") or entity["name"] == "beacon":
                by_recipe[entity.get("recipe", bank.key)].append(entity)
    for entity in realize_refinery(f):
        if entity.get("recipe"):
            by_recipe[entity["recipe"]].append(entity)
    recipes = []
    buildings, modules = Counter(), Counter()
    research = set()
    for key, source in (("crude-oil", "pumpjack"), ("water", "offshore-pump")):
        if f.raw.get(key):
            research.update(_require(f, source))
    for key, machine in f.types.items():
        entities = by_recipe[key]
        if not entities:
            raise ValueError(f"No production row for {key}")
        beacons = sum(e["name"] == "beacon" for e in entities)
        count = len(entities) - beacons
        f.count[key] = count
        buildings.update(e["name"] for e in entities)
        load = module_bill(entities)
        modules.update(load)
        outputs = {
            part["name"]: float(f.cycles[key] * part["amount"])
            for part in f.tech.recipes[key]["results"]
        }
        record = dict(
            recipe=key,
            building=machine,
            count=count,
            modules=dict(load),
            beacons=beacons,
            rate=outputs.get(key, float(f.cycles[key])),
            crafts=float(f.cycles[key]),
            outputs=outputs,
        )
        recipes.append(record)
        if send:
            send("synthesized", record)
    for key in set(f.types) | set(buildings) | set(modules):
        research.update(_require(f, key))
    return dict(
        policy=f.policy,
        buildings=dict(buildings),
        modules=dict(modules),
        recipes=recipes,
        technologies=sorted(research),
        effective=dict(
            speed=speed_module(f), productivity=productivity_module(f), beacons=beacon_mode(f)
        ),
    )


def validate_macros(f, report, buildings, modules):
    """A frozen instance may not silently exceed the parent's production limits."""
    allowed = set(ASSEMBLERS[: f.policy["assembler"]])
    if set(buildings).intersection(ASSEMBLERS) - allowed:
        raise ValueError(
            "The selected macro exceeds the assembler limit. Rebuild it or raise the limit."
        )
    if buildings["beacon"] and beacon_mode(f) == "off":
        raise ValueError("The selected macro requires beacons")
    allowed_modules = {*speed_options(f), *PRODUCTIVITY[: f.policy["productivity"]]}
    if set(modules) - allowed_modules:
        raise ValueError(
            "The selected macro exceeds the module tier limit. Rebuild it or raise the limit."
        )
    technologies = set(report["technologies"])
    recipes = {e["recipe"] for m in f.macros for e in m["entities"] if "recipe" in e}
    for item in recipes | set(buildings) | set(modules):
        technologies.update(_require(f, item))
    report["technologies"] = sorted(technologies)
