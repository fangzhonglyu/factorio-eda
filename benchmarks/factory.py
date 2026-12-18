"""Run the full circuit-map suite plus independent quality and merger cases."""

import argparse
import json
from dataclasses import replace
from pathlib import Path

from factorio_eda.floorplan import Options, solve
from factorio_eda.problem import Problem
from factorio_eda.structures import discover
from factorio_eda.synthesis import Infeasible, synthesize
from factorio_eda.synthesis import Options as Policy
from factorio_eda.technology.engine import DEFAULT_ENGINE
from factorio_eda.technology.library import Technology
from factorio_eda.verification import simulate
from factorio_eda.visualization import bundle, scene

from .transport import BASE, EXPANSION

ROOT = Path("build/factory")
MAPS = Path("benchmarks/circuits.json")
EQUIPMENT = ("electric-mining-drill", "electric-furnace", "assembling-machine-2")


def jobs():
    tech = Technology.load(BASE)
    for row in json.loads(MAPS.read_text())["cases"]:
        path = MAPS.parent / row["map"]
        yield path.stem, tech, path, Policy(machines=EQUIPMENT), Options(), row["material_feasible"]
    yield (
        "merge",
        tech,
        Path("examples/composition/merge.json"),
        Policy(recipes=("iron-plate",), machines=("electric-furnace",)),
        Options(max_cells=1),
        True,
    )
    yield (
        "rare",
        Technology.load(EXPANSION),
        Path("examples/space-age/rare-circuits.json"),
        Policy(recipes=("copper-cable", "electronic-circuit"), machines=("assembling-machine-2",)),
        Options(max_cells=1),
        True,
    )


def run(measure=None, additional_seeds=()):
    ROOT.mkdir(exist_ok=True, parents=True)
    scenes, summary = [], {}
    passed = True
    for name, tech, path, policy, opts, expected in jobs():
        out = ROOT / name
        out.mkdir(exist_ok=True)
        try:
            mapped = synthesize(Problem.load(path, tech), tech, policy)
        except Infeasible as error:
            if expected:
                raise
            summary[name] = {"status": "material infeasible", "diagnostic": str(error)}
            (out / "report.json").write_text(json.dumps(summary[name], indent=2) + "\n")
            print(name, error, flush=True)
            continue
        if not expected:
            raise RuntimeError(f"Unexpected feasible material balance for {name}")
        mapped.write(out / "mapped.json", tech)
        catalog = discover(mapped, tech)
        result = solve(mapped, tech, catalog.candidates, opts)
        entry = {"status": result.report["status"], "seeds": []}
        summary[name] = entry
        for seed in dict.fromkeys((opts.seed, *additional_seeds)):
            report = (
                result.report
                if seed == opts.seed
                else solve(mapped, tech, catalog.candidates, replace(opts, seed=seed)).report
            )
            entry["seeds"].append(
                {
                    "seed": seed,
                    "greedy": report["greedy_cost"],
                    "selected": report.get("selected", {}).get("cost"),
                }
            )
        if not result.design:
            result.write(out, tech)
            passed = False
            continue
        a = result.design.validate(tech)
        measurement = measure(name, a, tech) if measure else None
        result.write(out, tech, measurement)
        data = scene(a, tech, name)
        data["floorplan"] = entry["selected"] = result.report["selected"]
        if measurement:
            data["verification"] = entry["measurement"] = measurement
            passed &= measurement["passed"]
        scenes.append(data)
        print(name, entry["seeds"], flush=True)
    (ROOT / "comparison.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    if scenes:
        (ROOT / "index.html").write_text(bundle(scenes), encoding="utf-8")
    if not passed:
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, default=DEFAULT_ENGINE)
    parser.add_argument("--simulate", action="store_true")
    parser.add_argument("--additional-seeds", type=int, nargs="*", default=[])
    args = parser.parse_args()

    def measure(_name, analysis, tech):
        return simulate(analysis, tech, args.engine, warmup=10800, window=7200, windows=3)

    run(measure if args.simulate else None, args.additional_seeds)


if __name__ == "__main__":
    main()
