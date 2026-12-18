"""Independently executable Nauvis passes, sharing the CLI's physical algorithms."""

from collections import Counter
from copy import deepcopy
from time import perf_counter

from ..optimization import measure, module_bill
from . import interfaces, policy
from .area import regions
from .belts import mosaic
from .belts.compact import DEFAULTS, cost, path_length
from .belts.congestion import hotspots, measured
from .belts.generation import Generation
from .belts.placing import anneal
from .belts.plan import mapping
from .belts.routability import estimate
from .belts.routes import BELT, SPLIT, UG
from .checkpoint import dump, restore
from .plan import SCIENCES

DEFAULT_SETTINGS = {
    "map": {"seed": 78},
    "planning": {
        "targets": dict.fromkeys(SCIENCES, 60),
        "inputs": {},
        "macros": [],
    },
    "synthesis": policy.DEFAULT_POLICY,
    "floorplan": {
        "center": None,
        "nearest": True,
        "density": 0.8,
        "width": None,
        "height": None,
        "pins": {},
        "inputPins": {},
        "snap": False,
        "objective": "efficiency",
        "drill": "mixed",
    },
    "placement": {
        "seed": 45,
        "iterations": 80000,
        "gap": 4,
        "vertical": 0,
        "balance": 0.18,
        "trials": 1,
        "reduceCongestion": False,
    },
    "routing": {"retries": 60, "repair": True},
    "refinement": {
        "cleanup": True,
        "aesthetic": False,
        "downgrade": False,
        "generation": False,
        "repair": True,
        "objective": "balanced",
    },
    "export": {"verify": False},
}
STAGES = tuple(DEFAULT_SETTINGS)


def plan(tech, targets, terrain, send, *, inputs=None, macros=None):
    """Send exact solver rates as they become available, then map handling and lane limits."""
    recipes = []

    def progress(kind, value):
        if kind == "recipe":
            recipes.append(value)
        send(kind, value)

    f = interfaces.compose(tech, terrain, targets, inputs or {}, macros or [], progress)
    send("stage", "Partitioning demand across production rows")
    f.banks = mapping(f)
    rows = []
    for b in f.banks.values():
        record = dict(
            id=b.id,
            key=b.key,
            rate=float(b.rate),
            machines=b.n,
            coupled=b.coupled,
            inputs={k: float(v) for k, v in b.needs.items()},
            sources=b.sources,
            consumers={k: float(v) for k, v in b.consumers.items()},
        )
        rows.append(record)
        send("row", record)
    return dict(
        targets=f.targets,
        macroOutputs=f.macro_outputs,
        macroShortfalls=f.macro_shortfalls,
        inputs=f.inputs,
        macros=[
            dict(
                {k: v for k, v in m.items() if k != "entities"},
                inputs={k: q * m["rate"] / m["capacity"] for k, q in m["inputs"].items()},
            )
            for m in f.macros
        ],
        byproducts={
            k: float(q - f.targets.get(k, 0))
            for k, q in f.fluid_outputs.items()
            if q > f.targets.get(k, 0)
        },
        demand={k: float(v) for k, v in f.raw.items()},
        recipes=recipes,
        rows=rows,
    ), f


def synthesis(f, settings, send):
    report = policy.synthesize(f, settings, send)
    f.discovery = []
    view = Generation(f)
    cells = []

    def describe(entities, **info):
        geometry = [list(e) for e in view.geometry(entities)]
        x = min(e[1] - e[3] / 2 for e in geometry)
        y = min(e[2] - e[4] / 2 for e in geometry)
        for e in geometry:
            e[1] -= x
            e[2] -= y
        cell = dict(
            info,
            width=int(max(e[1] + e[3] / 2 for e in geometry)),
            height=int(max(e[2] + e[4] / 2 for e in geometry)),
            entities=geometry,
            buildings=dict(Counter(e["name"] for e in entities if "recipe" in e)),
            modules=dict(module_bill(entities)),
        )
        cells.append(cell)
        send("cell", cell)

    for b in f.banks.values():
        if not b.n:
            continue
        recipe = f.tech.recipes[b.key]
        amount = next(
            (q["amount"] for q in recipe["results"] if q["name"] == b.key and q["type"] == "item"),
            1,
        )
        cycles = float(b.rate) / amount
        outputs = {q["name"]: cycles * q["amount"] for q in recipe["results"]}
        inputs = {k: float(q) for k, q in b.needs.items()}
        inputs.update(
            {q["name"]: cycles * q["amount"] for q in recipe["ingredients"] if q["type"] == "fluid"}
        )
        describe(
            policy.realize_row(f, b),
            id=b.id,
            recipe=b.key,
            machine=f.types[b.key],
            machines=b.n,
            rate=outputs.get(b.key, cycles),
            inputs=inputs,
            outputs=outputs,
            coupled=b.coupled,
            kind="paired" if b.coupled else "fluid" if f.fluid(b.key) else "row",
        )
    if equipment := policy.realize_refinery(f):
        key = "advanced-oil-processing"
        balance = Counter()
        for name in {e["recipe"] for e in equipment if "recipe" in e}:
            for side, sign in (("ingredients", -1), ("results", 1)):
                for part in f.tech.recipes[name][side]:
                    balance[part["name"]] += sign * f.cycles[name] * part["amount"]
        describe(
            equipment,
            id=key + "/0",
            recipe=key,
            machine=f.types[key],
            machines=f.count[key],
            rate=float(f.cycles[key]),
            inputs={k: float(q) for k, q in (-balance).items()},
            outputs={k: float(q) for k, q in (+balance).items()},
            coupled=None,
            kind="refinery",
        )
    report["cells"] = cells
    report["inputs"] = f.inputs
    if f.macros:
        locked = [e for m in f.macros for e in m["entities"]]
        buildings = Counter(e["name"] for e in locked if "recipe" in e or e["name"] == "beacon")
        modules = module_bill(locked)
        policy.validate_macros(f, report, buildings, modules)
        report["buildings"] = dict(Counter(report["buildings"]) + buildings)
        report["modules"] = dict(Counter(report["modules"]) + Counter(modules))
    return report


def floorplan(f, settings, send):
    current = None

    def advance(key=None, description=None):
        nonlocal current
        if current:
            send("substage", dict(id=current, state="complete"))
        current = key
        if key:
            send("substage", dict(id=key, state="running"))
            send("stage", description)

    advance("bounds", "Sizing the production window and checking pin constraints")
    width = settings.get("width") or DEFAULTS[0].width
    f, banks, mines = mosaic.prepare(
        f.tech,
        f.terrain,
        targets=f.targets,
        share=True,
        paired=True,
        factory=f,
        banks=f.banks,
        floorplan={"nearest": True, **settings},
        progress=send,
        advance=advance,
        window=(DEFAULTS[0].east - width, DEFAULTS[0].bottom, width, DEFAULTS[0].gap),
        auto_width=settings.get("width") is None,
    )
    f.banks = banks
    f.mine_pins = mines
    advance()
    return f.extraction


def _observe(f, send):
    observer = Generation(f, send)
    if hasattr(f, "generation"):
        observer.data = f.generation
        observer.events = f.generation["events"]
        observer.paths = {
            e["net"]: tuple(map(tuple, e["path"])) for e in observer.events if "net" in e
        }
        send("floorplan", observer.data)
    else:
        f.generation = observer.data
    return observer


def _nets(f):
    nets = [n for n, _ in f.connections] if hasattr(f, "connections") else f.nets
    rows = []
    for net in nets:
        src, dst, branch = f.branches[net]
        rows.append(
            dict(
                item=net.item,
                source=src,
                consumer=dst,
                branch=branch,
                rate=float(f.banks[src].consumers[dst]),
                start=net.start,
                end=net.end,
            )
        )
    return rows


def place(f, options, send, *, hotspots=()):
    lock = getattr(f, "row_lock", None)
    send(
        "stage",
        "Reconnecting pins to fixed production rows"
        if lock
        else "Annealing production rows against extraction sites and output pins",
    )
    observer = _observe(f, send)
    west, bottom = f.origin
    f.seed = options["seed"]
    f.settings = dict(
        options,
        width=f.window_width,
        gap=f.window_gap if options["gap"] == 4 and not hotspots else options["gap"],
        vertical=max(
            options["vertical"], int(f.external_refinery), getattr(f, "window_vertical", 0)
        ),
    )
    anchors = dict(f.mine_pins)
    anchors.update(interfaces.fixed_sources(f))
    if lock:
        f.origin = tuple(lock["origin"])
        f.window_width = lock["width"]
        f.settings = lock["settings"]
        if f.sites:
            observer.floorplan(lock["keys"], lock["rows"], lock["anchors"], lock["edges"], 0)
            observer.incumbent(
                0, 0, [c for s in f.sites.values() for c in (s.left, s.center, s.flip)]
            )
            observer.sample(0, 0, 0, 0, 0, 0, "fixed")
    else:
        f.sites = anneal(
            f,
            f.banks,
            anchors,
            west=west,
            width=f.window_width,
            bottom=bottom,
            gap=f.settings["gap"],
            vertical=f.settings["vertical"],
            seed=f.seed,
            iterations=options["iterations"],
            balance=options["balance"],
            observer=observer,
            hotspots=hotspots,
        )
    west, bottom = f.origin
    if not f.sites:
        # A pure fluid design is laid out by the refinery/pipe planner,
        # with no item-production rows for the annealer.
        observer.floorplan([], [], dict(f.outlets), [], 0)
        observer.incumbent(0, 0, [])
        observer.sample(0, 0, 0, 0, 0, 0, "fluid")
    if f.extraction.get("provisional"):
        from .belts.extraction import bind_mines
        from .belts.ports import fit_edges

        fit_edges(f)

        send("stage", "Fitting mining rows around the placed production blocks")
        f.mine_pins = bind_mines(f, f.banks, f.sites)
        f.mine_pins.update(interfaces.install(f))
        anchors = observer.data["anchors"]
        anchors.update(f.outlets)
        anchors.update({k: pins[0][:2] for k, pins in f.mine_pins.items()})
        final = dict(
            collectors=observer.geometry(f.entities), resources=list(f.discovery), anchors=anchors
        )
        observer.data.update(final)
        send("collectors", final)
    observer.legalize(f.sites)
    top = min(
        (
            s.center
            + (mosaic.bounds(f.banks[k])[0] if s.flip == 1 else -mosaic.bounds(f.banks[k])[1])
            for k, s in f.sites.items()
        ),
        default=bottom,
    )
    if f.extraction.get("fixedHeight") and top < f.extraction["bounds"]["y"]:
        raise ValueError(
            f"Rows exceed the chosen floorplan by {f.extraction['bounds']['y'] - top} tiles. Increase height or width."
        )
    send("stage", "Binding row contacts, collection belts and fluids")
    f.nets = mosaic.pins(f, f.banks, f.mine_pins, f.sites, west, observer=observer)
    observer.data["resources"] = f.discovery
    send("resources", f.discovery)
    send("nets", _nets(f))
    send("stage", "Estimating congestion and checking electric coverage")
    f.estimate = estimate(f, f.nets)
    send("estimate", f.estimate)
    # Score placement on the same objective as the annealer, then penalize
    # blocked terminals, uncovered loads and excess routing demand.
    quality = observer.data["annealing"][-1]["best"]
    risk = f.estimate
    f.metrics = {
        "score": round(
            quality
            + _pressure(risk)[0]
            + 1000 * (len(risk["blocked_pins"]) + len(risk["blocked_power"])),
            3,
        )
    }


def _pressure(risk):
    return 20 * risk["congested"] + 3 * risk["contested"], risk["peak"]


def _reduce_congestion(f, record, options, send):
    """Repack from the same floorplan and retain only verified forecast improvements."""
    first = f.estimate
    regions = hotspots(first)
    report = dict(
        before={k: first[k] for k in ("congested", "contested", "peak")},
        regions=len(regions),
        accepted=False,
    )
    # Try the current spacing, then open horizontal routing channels and
    # finally both axes. Keep the seed, floorplan and fixed interfaces.
    original = f.settings
    for step, (across, down) in enumerate(((0, 0), (0, 1), (1, 1)), 1):
        if not regions or not _pressure(f.estimate)[0]:
            break
        send("stage", f"Repacking rows around {len(regions)} contested regions · pass {step}")
        trial = restore(deepcopy(record), f.tech, f.terrain)
        proposal = dict(
            options,
            gap=min(16, original["gap"] + across),
            vertical=min(8, original["vertical"] + down),
        )
        weighted = [(x, y, pitch, weight / (2 + 2 * across)) for x, y, pitch, weight in regions]
        try:
            place(trial, proposal, send, hotspots=weighted)
            risk = trial.estimate
            # Do not exchange fewer conflicts for broken terminals, missing
            # power sites or a less detailed forecast.
            if (
                _pressure(risk) < _pressure(f.estimate)
                and all(risk[k] <= first[k] for k in report["before"])
                and risk["probed"] >= first["probed"]
                and all(
                    len(risk[k]) <= len(first[k])
                    for k in ("issues", "blocked_pins", "blocked_power")
                )
            ):
                f = trial
                report["accepted"] = True
        except ValueError as exc:
            report["rejected"] = str(exc)
    if regions:
        send("stage", "Selected the placement with the lowest estimated congestion")
        send("floorplan", dict(f.generation, sinks=f.sinks, nets=_nets(f)))
    f.estimate["feedback"] = report
    send("estimate", f.estimate)
    return f


def route(f, settings, send):
    observer = _observe(f, send)
    send("stage", "Routing directed belts and negotiating crossings")
    mosaic.route_stage(
        f,
        f.banks,
        f.sites,
        f.nets,
        f.seed,
        observer=observer,
        retries=settings["retries"],
        repair=settings["repair"],
    )
    f.metrics = {
        "score": sum(
            path_length(path) + len(path) * 3 + sum(t[3] == "input" for t in path) * 8
            for _, path in f.connections
        )
    }


def refine(f, settings, send):
    observer = _observe(f, send)
    # Keep speculative edits out of the reusable routing replay if a late
    # substage (for example solar placement) rejects this candidate.
    observer.events = list(observer.events)
    send("stage", "Checking routed connections and fitting flow controls")
    mosaic.refine(
        f,
        f.banks,
        f.sites,
        observer=observer,
        repair=settings["repair"],
        cleanup=settings.get("cleanup", True),
        aesthetic=settings.get("aesthetic", False),
        downgrade=settings.get("downgrade", False),
        generation=settings.get("generation", False),
        progress=send,
    )
    send("stage", "Tracing material paths and pricing construction")
    f.metrics = cost(f)
    f.generation = dict(observer.data, events=observer.events)


def _physical_result(f):
    if hasattr(f, "connections"):
        f.routing_stats["actual"] = measured(f.connections, f.generation["events"], f.estimate)
    counts = Counter(e["name"] for e in f.entities)
    boxes = regions(f.tech, f.entities, core_bounds=f.extraction.get("interfaceBounds"))
    points = [(e["x"], e["y"]) for e in f.entities]
    wires = [[*points[a - 1], *points[b - 1]] for a, b in f.wires]
    f.generation.update(
        wires=wires,
        sinks=f.sinks,
        nets=_nets(f),
        demand={k: float(v) for k, v in f.raw.items()},
        resources=f.discovery,
    )
    stats = dict(
        entities=len(points),
        blocks=len(f.sites),
        nets=len(f.nets),
        belts=counts[BELT] + counts[UG] + counts[SPLIT],
        pipes=counts["pipe"] + counts["pipe-to-ground"],
        beacons=counts["beacon"],
        drills=counts["big-mining-drill"] + counts["electric-mining-drill"],
        tunnels=counts[UG] // 2,
        travel=sum(path_length(path) for _, path in getattr(f, "connections", ())),
        score=f.metrics["score"],
        area=boxes["core"]["area"],
        cost=f.metrics.get("raw_cost"),
        poles=counts["medium-electric-pole"],
    )
    return dict(
        seed=f.seed,
        stats=stats,
        settings=f.settings,
        regions=boxes,
        trace=f.generation,
        estimate=f.estimate,
        extraction={k: v for k, v in f.extraction.items() if k not in ("patches", "fullPatches")},
        repairs=getattr(f, "repairs", []),
        cleanup=getattr(f, "cleanup", None),
        refinement=getattr(f, "refinement", None),
        routing=getattr(f, "routing_stats", {}),
    )


def physical(stage, settings, records, tech, terrain, send):
    """Advance all surviving candidates. A rejection never destroys the previous stage."""
    if stage == "placement":
        lock = records[0].get("row_lock")
        if lock and lock["options"] != settings:
            records[0].pop("row_lock")
            records[0]["extraction"].pop("fixedCore", None)
            lock = None
        seeds = [
            (settings["seed"] + s.seed - DEFAULTS[0].seed - 1) % 999999 + 1
            for s in DEFAULTS[: settings["trials"]]
        ]
        jobs = [(records[0], dict(settings, seed=seed)) for seed in seeds]
        if lock:
            jobs = [(records[0], dict(settings, seed=lock["settings"]["seed"]))]
    else:
        jobs = [(record, record["settings"]) for record in records]
    metric = {"materials": "raw_cost", "area": "area", "balanced": "score"}[
        settings.get("objective", "balanced")
    ]
    viable = []
    trials = []
    for record, options in jobs:
        started = perf_counter()
        seed = options["seed"]
        send("candidate", options)
        try:
            f = restore(deepcopy(record) if stage == "placement" else record, tech, terrain)
            if stage == "placement":
                place(f, options, send)
                if options.get("reduceCongestion") and not lock:
                    f = _reduce_congestion(f, record, options, send)
            else:
                {"routing": route, "refinement": refine}[stage](f, settings, send)
            result = _physical_result(f)
            send(
                "geometry",
                dict(
                    regions=result["regions"], entities=len(f.entities), wires=f.generation["wires"]
                ),
            )
            send("repairs", result["repairs"])
            trial = dict(
                seed=seed,
                score=f.metrics[metric],
                state="complete",
                settings=f.settings,
                stats=result["stats"],
                reason=None,
            )
            viable.append((f.metrics[metric], f.metrics["score"], f, result))
        except ValueError as exc:
            trial = dict(
                seed=seed,
                score=None,
                state="rejected",
                settings=options,
                reason=str(exc),
                rejected=str(exc),
            )
        trial["seconds"] = round(perf_counter() - started, 3)
        send("trial", trial)
        trials.append(trial)
    if not viable:
        raise ValueError(" · ".join(dict.fromkeys(r["reason"] for r in trials)))
    viable.sort(key=lambda v: v[:2])
    if stage == "placement" and settings.get("reduceCongestion"):
        viable.sort(key=lambda v: (len(v[2].estimate["issues"]), _pressure(v[2].estimate)))
    _, _, winner, result = viable[0]
    result["trials"] = trials
    if stage == "refinement":
        result["macro"] = interfaces.macro_spec(winner)
        result["bill"] = measure(tech, winner.entities, 0)["bill"]
        result["raw_inputs"] = winner.metrics["raw_inputs"]
        # Cost and routing feasibility are already known. Export exactly this design.
        viable = viable[:1]
    send("selected", dict(seed=winner.seed, stage=stage, stats=result["stats"]))
    return result, [dump(f) for _, _, f, _ in viable]
