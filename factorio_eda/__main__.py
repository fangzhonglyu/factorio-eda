"""Command line entry point for the reproducible technology and map front end."""

import argparse
import json
import subprocess
from pathlib import Path

from .database import Design
from .problem import Problem
from .technology import engine
from .technology.library import Technology

DEFAULT_OUTPUT = Path("build/technology")


def extract(args: argparse.Namespace) -> None:
    if (args.dump is None) != (args.version is None):
        raise ValueError("--dump and --version must be supplied together.")
    if args.dump is not None and args.profile == "all":
        raise ValueError("Specify --profile base or --profile space-age for a single dump.")
    profiles = engine.PROFILES if args.profile == "all" else [args.profile]
    for profile in profiles:
        if args.dump is not None:
            version, payload = args.version, args.dump.read_bytes()
        else:
            version, payload = engine.dump(args.engine, profile)
        tech = Technology.from_dump(json.loads(payload), profile, version)
        dest = args.output / profile
        dest.mkdir(parents=True, exist_ok=True)
        coverage = tech.coverage()
        (dest / "prototypes.json").write_bytes(payload)
        tech.write(dest / "library.json")
        (dest / "coverage.json").write_text(json.dumps(coverage, indent=2, sort_keys=True) + "\n")
        print(
            f"{profile} {version} — {len(tech.recipes)} recipes, {len(tech.excluded)} excluded, "
            f"{len(tech.resources)} resources, {len(tech.surfaces)} surfaces → {dest}"
        )


def inspect(args: argparse.Namespace) -> None:
    tech = Technology.load(args.library)
    result = tech.coverage()
    if args.recipe:
        if args.recipe not in tech.recipes:
            raise ValueError(f"No recipe {args.recipe!r} in {tech.profile}.")
        if args.surface and args.surface not in tech.surfaces:
            raise ValueError(f"Unknown surface {args.surface!r} in {tech.profile}.")
        result = {
            "recipe": args.recipe,
            **tech.recipes[args.recipe],
            "candidate_machines": tech.machines_for(args.recipe, args.surface),
        }
    elif args.surface:
        raise ValueError("--surface requires --recipe.")
    print(json.dumps(result, indent=2, sort_keys=True))


def check_maps(args: argparse.Namespace) -> None:
    tech = Technology.load(args.library)
    for path in args.maps:
        problem = Problem.load(path, tech)
        print(
            f"{path} — {problem.surface} {problem.width}×{problem.height}, "
            f"patches={len(problem.patches)}, targets={len(problem.targets)}"
        )


def new_design(args: argparse.Namespace) -> None:
    if args.output.resolve() in (args.library.resolve(), args.map.resolve()):
        raise ValueError("The checkpoint output must be separate from the map and library.")
    tech = Technology.load(args.library)
    problem = Problem.load(args.map, tech)
    design = Design.start(problem, tech, args.seed)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    design.write(args.output, tech)
    print(f"Saved design to {args.output}")


def check_design(args: argparse.Namespace) -> None:
    tech = Technology.load(args.library)
    analysis = Design.inspect(args.checkpoint, tech)
    result = analysis.summary() if args.group is None else analysis.group_summary(args.group)
    print(json.dumps(result, sort_keys=True, indent=2))


def _protect_inputs(output, *inputs):
    if output and any(output.resolve() == source.resolve() for source in inputs):
        raise ValueError("Choose an output path separate from the input files.")


def export_blueprint(args: argparse.Namespace) -> None:
    from .blueprint import blueprint, encode

    _protect_inputs(args.output, args.library, args.checkpoint)
    tech = Technology.load(args.library)
    analysis = Design.inspect(args.checkpoint, tech)
    payload = encode(blueprint(analysis, tech, layout_only=args.layout_only))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload + "\n")
    else:
        print(payload)


def run_simulation(args: argparse.Namespace) -> None:
    from .verification import simulate

    tech = Technology.load(args.library)
    report = simulate(
        Design.inspect(args.checkpoint, tech),
        tech,
        args.engine,
        layout_only=args.layout_only,
        warmup=args.warmup,
        window=args.window,
        windows=args.windows,
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    if not report["passed"]:
        raise SystemExit(1)


def view(args: argparse.Namespace) -> None:
    from .visualization import render

    _protect_inputs(args.output, args.library, *args.checkpoints)
    reports = render(
        Technology.load(args.library),
        args.checkpoints,
        args.output,
        args.engine if args.simulate else None,
    )
    print(f"Saved viewer to {args.output}")
    for report in reports:
        print(json.dumps(report, sort_keys=True))
    if any(not r["passed"] for r in reports):
        raise SystemExit(1)


def run_synthesis(args: argparse.Namespace) -> None:
    from .synthesis import Options, synthesize

    _protect_inputs(args.output, args.library, args.map)
    tech = Technology.load(args.library)
    problem = Problem.load(args.map, tech)
    options = Options(
        objective=args.objective,
        machines=tuple(args.machines),
        recipes=tuple(args.recipes),
        machine_quality=args.machine_quality,
        quality_module=args.quality_module,
        module_quality=args.module_quality,
        localize=tuple(args.localize),
    )
    design = synthesize(problem, tech, options, production_only=args.production_only)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    design.write(args.output, tech)
    print(json.dumps(design.validate(tech).summary(), sort_keys=True, indent=2))


def run_mapping(args: argparse.Namespace) -> None:
    from .synthesis import remap

    _protect_inputs(args.output, args.library, args.checkpoint)
    tech = Technology.load(args.library)
    design = remap(
        Design.load(args.checkpoint, tech),
        tech,
        machines=args.machines,
        machine_quality=args.machine_quality,
        localize=args.localize,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    design.write(args.output, tech)
    print(json.dumps(design.validate(tech).summary(), sort_keys=True, indent=2))


def run_discovery(args: argparse.Namespace) -> None:
    from .structures import Options, discover
    from .verification import simulate
    from .visualization import render_catalog

    tech = Technology.load(args.library)
    source = Design.load(args.checkpoint, tech)
    options = Options(
        args.max_machines,
        args.max_copies,
        args.beam,
        args.budget,
        args.variants,
        args.belt,
        args.arm_rate,
        args.separate_outputs,
        long_handed=args.long_handed or args.advanced,
        underground=args.underground or args.advanced,
        dual_lane=args.dual_lane or args.advanced,
        shared_pickups=args.shared_pickups,
        tracks=args.tracks,
        periodic=args.periodic,
        periodic_budget=args.periodic_budget,
    )
    catalog = discover(source, tech, options)
    directory = args.output
    for n in range(1, len(catalog.candidates) + 1):
        _protect_inputs(directory / f"cell-{n:03d}.json", args.library, args.checkpoint)
    catalog.write(directory, tech)
    print(
        f"{len(catalog.candidates)} candidates from {catalog.searched} motifs, "
        f"{len(catalog.fallback)} individual machines. Catalog in {directory}"
    )
    if catalog.truncated:
        print("Connected subset budget exhausted. Results are partial.")
    if counts := catalog.periodic_stats:
        print(
            f"Periodic search routed {counts.routed} of {counts.proposed} proposals. "
            f"{counts.capped_batches} batches reached the proposal limit."
        )
    report = None
    if catalog.candidates and args.simulate_first:
        first = catalog.candidates[0].design
        # Longer rows need time to fill. Two minutes also make half-item
        # furnace rates integral in every measurement window.
        timing = (
            {"warmup": 7200, "window": 7200} if args.tracks or args.periodic else {"warmup": 1800}
        )
        report = simulate(first.validate(tech), tech, args.engine, **timing)
        (directory / "measurements.json").write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n"
        )
        print(json.dumps(report, sort_keys=True))
    render_catalog(catalog, tech, directory / "index.html", report)
    if args.simulate_first and (not report or not report["passed"]):
        raise SystemExit(1)


def run_composition(args: argparse.Namespace) -> None:
    from .composition import Options, compose, load_cells
    from .structures import Options as Equipment
    from .verification import simulate

    tech = Technology.load(args.library)
    source = Design.load(args.checkpoint, tech)
    if not source.implementation:
        raise ValueError("Composition requires a mapped parent design")
    cells = []
    for directory in args.catalogs:
        _protect_inputs(args.output, directory)
        cells.extend(load_cells(directory, source, tech))
    members = None
    if args.operations:
        found = {m.operation for m in source.implementation.machines}
        missing = set(args.operations) - found
        if missing:
            raise ValueError("Unknown mapped operations: " + ", ".join(sorted(missing)))
        members = [m.id for m in source.implementation.machines if m.operation in args.operations]
    blocks = compose(
        source,
        tech,
        cells,
        Options(args.max_cells, args.covers, args.beam, args.variants, args.budget),
        members=members,
        equipment=Equipment(
            belt=args.belt,
            arm_rate=args.arm_rate,
            shared_pickups=True,
            long_handed=True,
            underground=True,
        ),
    )
    for i in range(1, len(blocks.candidates) + 1):
        for suffix in ("json", "txt"):
            _protect_inputs(args.output / f"block-{i:03d}.{suffix}", args.checkpoint, args.library)
    for name in ("catalog.json", "index.html"):
        _protect_inputs(args.output / name, args.checkpoint, args.library)
    blocks.write(args.output, tech)
    print(
        f"{len(blocks.report['covers'])} exact covers, {len(blocks.candidates)} routed blocks, "
        f"{len(blocks.report['outside_scope'])} machines outside the block. Catalog in {args.output}",
        flush=True,
    )
    if not blocks.candidates:
        raise ValueError(blocks.report["status"])
    reports = {}
    tested = set()
    for i, c in enumerate(blocks.candidates, 1):
        cover = c.info["block"]["cover"]
        if (args.simulate_first and i == 1) or (args.simulate_covers and cover not in tested):
            tested.add(cover)
            reports[i] = simulate(
                c.design.validate(tech), tech, args.engine, warmup=7200, window=7200, windows=3
            )
            print(f"Block {i:03d}", json.dumps(reports[i], sort_keys=True), flush=True)
    if reports:
        blocks.write(args.output, tech, reports)
        if not all(r["passed"] for r in reports.values()):
            raise SystemExit(1)


def run_floorplan(args: argparse.Namespace) -> None:
    from .composition import load_cells
    from .floorplan import Options, solve
    from .synthesis import Options as Policy
    from .synthesis import synthesize
    from .verification import simulate

    tech = Technology.load(args.library)
    if args.from_map:
        source = synthesize(
            Problem.load(args.checkpoint, tech),
            tech,
            Policy(machines=tuple(args.machines), recipes=tuple(args.recipes)),
        )
    else:
        if args.machines or args.recipes:
            raise ValueError("--machines and --recipes apply only to --from-map")
        source = Design.load(args.checkpoint, tech)
    cells = []
    for directory in args.catalogs:
        _protect_inputs(args.output, directory)
        cells.extend(load_cells(directory, source, tech))
    files = ["factory.json", "blueprint.txt", "index.html", "report.json"]
    if args.demo_save:
        files.append("Ore-to-Science.zip")
    if args.from_map:
        files.append("mapped.json")
    for file in files:
        _protect_inputs(args.output / file, args.checkpoint, args.library)
    if args.from_map:
        args.output.mkdir(parents=True, exist_ok=True)
        source.write(args.output / "mapped.json", tech)
    if args.strategy == "bus":
        from .bus import solve as plan_bus
        from .verification.demo import replay, save

        if args.optimize != "routing":
            raise ValueError("The fixed bus planner has no placement candidates to rank")
        if cells or args.surface_only:
            raise ValueError(
                "Bus planning remaps the source directly and requires underground belts"
            )
        result = plan_bus(source, tech, belt=args.belt or "express-transport-belt")
        result.write(args.output, tech)
        print(
            f"Generated {result.report['entities']} entities in {len(result.report['banks'])} banks",
            flush=True,
        )
        analysis = result.design.validate(tech)
        if args.demo_save:
            save(analysis, tech, args.engine, args.output / "Ore-to-Science.zip")
        if args.simulate:
            report = simulate(
                analysis,
                tech,
                args.engine,
                warmup=108000,
                window=7200,
                windows=6,
                peaceful=True,
                audit=True,
            )
            if args.demo_save:
                report["demo_minutes"] = replay(
                    args.output / "Ore-to-Science.zip", tech, args.engine
                )
            result.write(args.output, tech, report)
            print(json.dumps(report["targets"], indent=2))
            if not report["passed"]:
                raise SystemExit(1)
        return
    if args.demo_save:
        raise ValueError("--demo-save is available with --strategy bus")
    options = Options(
        seed=args.seed,
        iterations=args.iterations,
        placements=args.placements,
        retries=args.retries,
        covers=args.covers,
        max_cells=args.max_cells,
        variants=args.variants,
        belt=args.belt or "transport-belt",
        underground=not args.surface_only,
        objective=args.optimize,
    )
    result = solve(source, tech, cells if args.catalogs else None, options)
    result.write(args.output, tech)
    if not result.design:
        raise ValueError(
            f"No complete route within search limits. See {args.output / 'report.json'}"
        )
    selected = result.report["selected"]
    print(
        f"Routed {len(result.design.implementation.machines)} machines, "
        f"{selected['belts']} belts, {selected['tunnels']} underground pairs, "
        f"{selected['splitters']} splitters. Saved {args.output / 'blueprint.txt'}",
        flush=True,
    )
    if args.simulate:
        report = simulate(
            result.design.validate(tech), tech, args.engine, warmup=10800, window=7200, windows=3
        )
        result.write(args.output, tech, report)
        print(json.dumps(report, indent=2, sort_keys=True))
        if not report["passed"]:
            raise SystemExit(1)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m factorio_eda", description=__doc__)
    commands = parser.add_subparsers(required=True)
    cmd = commands.add_parser("extract", help="Build technology libraries from Factorio or a dump")
    source = cmd.add_mutually_exclusive_group()
    source.add_argument(
        "--engine",
        type=Path,
        default=engine.DEFAULT_ENGINE,
        help="Factorio root with bin/x64 and data (default .tools/factorio)",
    )
    source.add_argument("--dump", type=Path, help="Offline data-raw-dump.json")
    cmd.add_argument("--version", help="Version of an offline dump")
    cmd.add_argument("--profile", choices=[*engine.PROFILES, "all"], default="all")
    cmd.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    cmd.set_defaults(run=extract)
    cmd = commands.add_parser("inspect", help="Validate a library and show coverage or one recipe")
    cmd.add_argument("library", type=Path)
    cmd.add_argument("--recipe")
    cmd.add_argument("--surface")
    cmd.set_defaults(run=inspect)
    cmd = commands.add_parser("check-maps", help="Validate problem definitions against a library")
    cmd.add_argument("library", type=Path)
    cmd.add_argument("maps", type=Path, nargs="+")
    cmd.set_defaults(run=check_maps)
    cmd = commands.add_parser("new-design", help="Create a design checkpoint from a map")
    cmd.add_argument("library", type=Path)
    cmd.add_argument("map", type=Path)
    cmd.add_argument("--output", type=Path, required=True)
    cmd.add_argument("--seed", type=int, default=0)
    cmd.set_defaults(run=new_design)
    cmd = commands.add_parser("check-design", help="Validate and summarize a checkpoint")
    cmd.add_argument("library", type=Path)
    cmd.add_argument("checkpoint", type=Path)
    cmd.add_argument("--group", help="Show a group's members and external transfers")
    cmd.set_defaults(run=check_design)
    cmd = commands.add_parser(
        "synthesize", help="Balance rates and size machines from a problem map"
    )
    cmd.add_argument("library", type=Path)
    cmd.add_argument("map", type=Path)
    cmd.add_argument("--output", type=Path, required=True)
    cmd.add_argument("--production-only", action="store_true", help="Stop before machine mapping")
    cmd.add_argument("--objective", choices=["work", "resources", "machines"], default="work")
    cmd.add_argument(
        "--machines", nargs="+", default=[], help="Allowed crafting and mining prototypes"
    )
    cmd.add_argument("--recipes", nargs="+", default=[], help="Restrict synthesis to named recipes")
    cmd.add_argument(
        "--localize",
        nargs="+",
        default=[],
        help="Give each consumer dedicated producers for these items",
    )
    cmd.add_argument("--machine-quality", default="normal", help="Installed equipment grade")
    cmd.add_argument(
        "--quality-module", default="auto", help="Quality module prototype, auto or none"
    )
    cmd.add_argument(
        "--module-quality", default="normal", help="Quality grade of installed modules"
    )
    cmd.set_defaults(run=run_synthesis)
    cmd = commands.add_parser(
        "map-machines", help="Remap a saved production graph without re-solving"
    )
    cmd.add_argument("library", type=Path)
    cmd.add_argument("checkpoint", type=Path)
    cmd.add_argument("--output", type=Path, required=True)
    cmd.add_argument("--machines", nargs="+", help="Override the equipment list")
    cmd.add_argument("--machine-quality", help="Override installed equipment grade")
    cmd.add_argument(
        "--localize", nargs="+", default=[], help="Dedicate intermediate producers per consumer"
    )
    cmd.set_defaults(run=run_mapping)
    cmd = commands.add_parser(
        "discover", help="Search an implementation graph for locally routed cells and arrays"
    )
    cmd.add_argument("library", type=Path)
    cmd.add_argument("checkpoint", type=Path)
    cmd.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Directory for the catalog, checkpoints, blueprint and offline viewer",
    )
    cmd.add_argument(
        "--max-machines", type=int, default=5, help="Maximum machines in a unit before repetition"
    )
    cmd.add_argument(
        "--max-copies", type=int, default=8, help="Maximum repetitions from disjoint occurrences"
    )
    cmd.add_argument("--beam", type=int, default=80, help="Partial layouts retained per expansion")
    cmd.add_argument(
        "--budget", type=int, default=600, help="Maximum connected subsets beyond singletons"
    )
    cmd.add_argument(
        "--variants",
        type=int,
        default=3,
        help="Alternatives retained per motif and repetition count",
    )
    cmd.add_argument(
        "--arm-rate", type=int, default=120, help="Fast inserter reservation in items/min (1–120)"
    )
    cmd.add_argument("--belt", default="transport-belt", help="Surface belt prototype")
    algorithms = cmd.add_mutually_exclusive_group()
    algorithms.add_argument(
        "--periodic", action="store_true", help="Search contacts and repeat geometry together"
    )
    cmd.add_argument(
        "--periodic-budget", type=int, default=480, help="Patch proposals per motif and size"
    )
    algorithms.add_argument(
        "--tracks",
        action="store_true",
        help="Synthesize linear tracks with continuous shared belts",
    )
    cmd.add_argument("--long-handed", action="store_true", help="Search two-tile inserter reaches")
    cmd.add_argument(
        "--underground", action="store_true", help="Tunnel under obstacles and crossing tracks"
    )
    cmd.add_argument(
        "--dual-lane", action="store_true", help="Pack independent streams on opposite belt lanes"
    )
    cmd.add_argument(
        "--shared-pickups",
        action="store_true",
        help="Search two ingredients on one filtered inserter (enables dual lanes)",
    )
    cmd.add_argument(
        "--advanced",
        action="store_true",
        help="Enable long-handed, underground and dual-lane search",
    )
    cmd.add_argument(
        "--separate-outputs",
        action="store_true",
        help="Exclude cells combining distinct parent targets on one output",
    )
    cmd.add_argument(
        "--simulate-first", action="store_true", help="Measure the first ranked cell in Factorio"
    )
    cmd.add_argument("--engine", type=Path, default=engine.DEFAULT_ENGINE)
    cmd.set_defaults(run=run_discovery)
    cmd = commands.add_parser(
        "compose", help="Cover mapped machines and stitch connected cell groups"
    )
    cmd.add_argument("library", type=Path)
    cmd.add_argument("checkpoint", type=Path)
    cmd.add_argument("catalogs", type=Path, nargs="+", help="Cell or block catalog directories")
    cmd.add_argument("--output", type=Path, required=True)
    cmd.add_argument(
        "--operations", nargs="+", help="Only cover machines belonging to these operation IDs"
    )
    cmd.add_argument("--max-cells", type=int, default=5)
    cmd.add_argument("--covers", type=int, default=4)
    cmd.add_argument(
        "--beam", type=int, default=4, help="Surviving placements per connected subset"
    )
    cmd.add_argument(
        "--variants", type=int, default=3, help="Input layouts tried per membership set"
    )
    cmd.add_argument("--budget", type=int, default=600, help="Routing attempts per pair of layouts")
    cmd.add_argument("--belt", default="transport-belt")
    cmd.add_argument("--arm-rate", type=int, default=120)
    cmd.add_argument("--engine", type=Path, default=engine.DEFAULT_ENGINE)
    mode = cmd.add_mutually_exclusive_group()
    mode.add_argument("--simulate-first", action="store_true")
    mode.add_argument(
        "--simulate-covers", action="store_true", help="Measure the best routed block per cover"
    )
    cmd.set_defaults(run=run_composition)
    cmd = commands.add_parser(
        "floorplan", help="Place a hierarchy on its original map and route the factory"
    )
    cmd.add_argument("library", type=Path)
    cmd.add_argument("checkpoint", type=Path, help="Mapped checkpoint, or map JSON with --from-map")
    cmd.add_argument(
        "catalogs",
        type=Path,
        nargs="*",
        help="Optional cell or block catalogs. Omit to discover automatically",
    )
    cmd.add_argument("--from-map", action="store_true", help="Synthesize and map the input first")
    cmd.add_argument("--strategy", choices=("anneal", "bus"), default="anneal")
    cmd.add_argument(
        "--demo-save",
        action="store_true",
        help="Build an offline Factorio demonstration save for the bus",
    )
    cmd.add_argument("--machines", nargs="+", default=[], help="Allowed equipment for synthesis")
    cmd.add_argument("--recipes", nargs="+", default=[], help="Allowed recipes for synthesis")
    cmd.add_argument("--output", type=Path, required=True)
    cmd.add_argument("--seed", type=int, default=7)
    cmd.add_argument(
        "--iterations",
        type=int,
        default=1600,
        help="Annealing steps per topology, 0 for greedy only",
    )
    cmd.add_argument(
        "--placements", type=int, default=3, help="Detailed placement probes beyond the seed"
    )
    cmd.add_argument("--retries", type=int, default=5, help="Routing orders per placement")
    cmd.add_argument("--max-cells", type=int, default=5)
    cmd.add_argument("--covers", type=int, default=3)
    cmd.add_argument("--variants", type=int, default=4)
    cmd.add_argument(
        "--optimize",
        choices=("routing", "solids", "build_items", "entities", "occupied", "envelope"),
        default="routing",
        help="Objective used to compare legal routed factories",
    )
    cmd.add_argument(
        "--belt", help="Transport tier. Defaults to express for bus and yellow for annealing"
    )
    cmd.add_argument(
        "--surface-only", action="store_true", help="Disable undergrounds on new connections"
    )
    cmd.add_argument("--engine", type=Path, default=engine.DEFAULT_ENGINE)
    cmd.add_argument("--simulate", action="store_true")
    cmd.set_defaults(run=run_floorplan)
    cmd = commands.add_parser("view", help="Bundle checkpoints into an offline HTML inspector")
    cmd.add_argument("library", type=Path)
    cmd.add_argument("checkpoints", type=Path, nargs="+")
    cmd.add_argument("--output", type=Path, default=Path("build/viewer.html"))
    cmd.add_argument(
        "--simulate", action="store_true", help="Run headless checks and include results"
    )
    cmd.add_argument("--engine", type=Path, default=engine.DEFAULT_ENGINE)
    cmd.set_defaults(run=view)
    cmd = commands.add_parser("blueprint", help="Export a Factorio import string")
    cmd.add_argument("library", type=Path)
    cmd.add_argument("checkpoint", type=Path)
    cmd.add_argument("--output", type=Path, help="Write to this file instead of stdout")
    cmd.add_argument(
        "--layout-only", action="store_true", help="Allow incomplete, unrouted layouts"
    )
    cmd.set_defaults(run=export_blueprint)
    cmd = commands.add_parser("simulate", help="Build a blueprint and measure output in Factorio")
    cmd.add_argument("library", type=Path)
    cmd.add_argument("checkpoint", type=Path)
    cmd.add_argument("--engine", type=Path, default=engine.DEFAULT_ENGINE)
    cmd.add_argument("--warmup", type=int, default=1200, help="Warmup ticks")
    cmd.add_argument("--window", type=int, default=3600, help="Ticks per measurement window")
    cmd.add_argument("--windows", type=int, default=3, help="Measurement window count")
    cmd.add_argument(
        "--layout-only", action="store_true", help="Check placement without measuring output"
    )
    cmd.set_defaults(run=run_simulation)
    args = parser.parse_args()
    try:
        args.run(args)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
