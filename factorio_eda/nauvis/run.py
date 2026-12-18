"""Compile a peaceful, surveyed Nauvis demonstration and verify the exported save."""

import argparse
import json
from pathlib import Path
from shutil import copyfile

from ..technology.engine import DEFAULT_ENGINE, isolated
from ..technology.library import Technology
from ..verification.live import benchmark
from .compact import pack
from .pipes import bury_runs, plumb
from .plan import SCIENCES, Factory
from .terrain import ROOT, generate
from .utilities import utilities


def layout(tech, data, rate=60, *, tuning=None, objective="balanced"):
    if tuning is None:
        from .belts.compact import layout as belt_layout

        return belt_layout(tech, data, rate, objective=objective)
    f = Factory(tech, data, rate, tuning)
    f.mines()
    if tuning and tuning.compact:
        pack(f)
    else:
        f.sciences()
        plumb(f)
        f.solids()
        utilities(f)
    if tuning and tuning.pipe_min:
        bury_runs(f, tuning.pipe_min)
    return f


def build(
    folder_path,
    rate=60,
    engine=DEFAULT_ENGINE,
    robots=32,
    *,
    tuning=None,
    factory=None,
    test_inputs=False,
    live=False,
):
    t = Technology.load(Path("build/technology/space-age/library.json"))
    data = json.loads((folder_path / "terrain.json").read_text())
    f = factory or layout(t, data, rate, tuning=tuning)
    if hasattr(f, "banks"):
        from .belts.audit import trace

        trace(f)
        robots = 0
    elif tuning:
        robots = tuning.robots_per_port(f)
    name = "Nauvis-Science"
    spec = dict(
        belt_only=hasattr(f, "banks"),
        probes=getattr(f, "probes", []),
        seed=data["seed"],
        imported=data.get("imported", False),
        blank=data.get("blank", False),
        live=live,
        radius=data["radius"],
        rate=rate,
        robots=robots,
        power=f.power,
        test_pole=getattr(f, "test_pole", None),
        input_pins=getattr(f, "inlets", {}),
        entities=f.entities,
        wires=f.wires,
        sinks=f.sinks,
        demands={k: float(v) for k, v in f.raw.items()},
        cycles={k: float(v) for k, v in f.cycles.items()},
    )
    if test_inputs:
        spec["test_inputs"] = [
            dict(name=port.split("#")[0], x=x, y=y, rate=f.inputs[port])
            for port, (x, y) in f.inlets.items()
        ]
    if getattr(f, "targets", None) and f.targets != dict.fromkeys(SCIENCES, rate):
        spec["targets"] = f.targets
        spec["rate"] = next(iter(f.targets.values())) if len(set(f.targets.values())) == 1 else None
    print("Placing", len(f.entities), "entities on seed", data["seed"], flush=True)
    with isolated(engine, "space-age") as game:
        folder = game.path / "scenarios" / name
        folder.mkdir(parents=True)
        if not spec["blank"]:
            copyfile(folder_path / "terrain.zip", folder / "blueprint.zip")
        for script in ("control.lua", "terrain.lua"):
            copyfile(ROOT / script, folder / script)
        (folder / "plan.lua").write_text("return " + json.dumps(json.dumps(spec)))
        game.run("--scenario2map", name)
        out = game.path / "script-output"
        for p in out.glob("*"):
            copyfile(p, folder_path / p.name)
        copyfile(game.path / "saves" / (name + ".zip"), folder_path / (name + ".zip"))
    if spec["belt_only"]:
        from .belts.audit import check_export

        check_export(spec, (folder_path / "blueprint.txt").read_text())
    (folder_path / "plan.json").write_text(json.dumps(spec))
    return folder_path / (name + ".zip")


def replay(folder, ticks, engine=DEFAULT_ENGINE, *, on_sample=None):
    archive = folder / "factory.zip"
    if not archive.exists():
        archive = folder / "Nauvis-Science.zip"
    with isolated(engine, "space-age") as game:
        benchmark(game, archive.resolve(), ticks, on_sample)
        p = game.path / "script-output/audit.jsonl"
        copyfile(p, folder / "audit.jsonl")
        return [json.loads(line) for line in p.read_text().splitlines()]


def main():
    from .view import publish, summary

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, default=DEFAULT_ENGINE)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--verify", action="store_true", help="Run the saved factory for 12 game minutes"
    )
    parser.add_argument(
        "--bus-reference", action="store_true", help="Reproduce the earlier fixed-bus comparison"
    )
    parser.add_argument(
        "--objective",
        choices=("balanced", "materials", "area"),
        default="balanced",
        help="Rank fully routed alternatives by combined cost, nominal mined inputs, or production footprint",
    )
    args = parser.parse_args()
    from .belts.audit import report as audit_belts

    if args.output is None:
        label = (
            "belts"
            if args.bus_reference
            else {"balanced": "resource", "materials": "materials", "area": "area"}[args.objective]
        )
        args.output = Path("build") / f"nauvis-{label}"
    data = generate(77, args.output, args.engine)
    from .belts import layout as reference_layout

    tech = Technology.load(Path("build/technology/space-age/library.json"))
    from .belts.compact import ranked

    proposals = (
        [reference_layout(tech, data)]
        if args.bus_reference
        else ranked(tech, data, objective=args.objective, record_generation=True)
    )
    measurements = []
    for f in proposals:
        build(args.output, engine=args.engine, factory=f)
        records = replay(args.output, 43200 if args.verify else 1800, args.engine)
        if not args.verify:
            break
        spec = json.loads((args.output / "plan.json").read_text())
        outcome = summary(spec, records)
        measurements.append(dict(seed=f.seed, passed=outcome["passed"], outputs=outcome["outputs"]))
        if hasattr(f, "placement"):
            f.placement["replays"] = measurements
        if outcome["passed"]:
            break
    audit_belts(f, args.output, records)
    if hasattr(f, "generation"):
        (args.output / "generation.json").write_text(
            json.dumps(f.generation, separators=(",", ":"))
        )
    report = publish(args.output, records)
    print(json.dumps(report, indent=2))
    if args.verify and not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
