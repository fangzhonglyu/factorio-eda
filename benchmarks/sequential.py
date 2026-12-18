"""Compare Nauvis placement estimates with built routes, holding synthesis fixed."""

import argparse
import json
from collections import Counter
from pathlib import Path
from shutil import copyfile

from factorio_eda.nauvis.area import regions
from factorio_eda.nauvis.belts import audit, channels, layout
from factorio_eda.nauvis.belts.plan import mapping
from factorio_eda.nauvis.belts.routes import BELT, COLS, SEEDS, SPLIT, UG, placement_score
from factorio_eda.nauvis.plan import Factory
from factorio_eda.nauvis.run import build, replay
from factorio_eda.nauvis.view import publish, summary
from factorio_eda.optimization import frontier
from factorio_eda.technology.engine import DEFAULT_ENGINE
from factorio_eda.technology.library import Technology


def read(folder, name):
    return json.loads((folder / name).read_text())


def fixed_entities(f):
    """Power and circuit control are legalized again after a route changes."""
    return [
        e
        for e in f.entities
        if e["name"]
        not in (
            BELT,
            UG,
            SPLIT,
            "substation",
            "arithmetic-combinator",
            "decider-combinator",
            "pipe",
            "pipe-to-ground",
        )
    ]


def metrics(f):
    proof = audit.trace(f)
    counts = Counter(e["name"] for e in f.entities)
    nets = channels.netlist(f, f.banks)
    boxes = regions(f.tech, f.entities)
    return {
        "surface_belts": counts[BELT],
        "underground_pairs": proof["underground_pairs"],
        "splitters": counts[SPLIT],
        "belt_entities": proof["belt_entities"],
        "substations": counts["substation"],
        "core_area": boxes["core"]["area"],
        "routed_area": boxes["routed"]["area"],
        "site_area": boxes["site"]["area"],
        "horizontal_estimate": sum(n.distance(f.banks[n.source.bank].col) for n in nets),
        "columns": {n.source.bank: f.banks[n.source.bank].col for n in nets},
    }


# These describe the physical comparison. Placement estimates never break ties.
COSTS = ("core_area", "routed_area", "belt_entities", "underground_pairs", "splitters")


def verify_saved(folder, f, terrain):
    """Only attach throughput to a reconstruction of the measured design."""
    plan = read(folder, "plan.json")
    if (
        plan["entities"] != f.entities
        or plan["sinks"] != f.sinks
        or plan["rate"] != f.rate
        or plan["wires"] != [list(edge) for edge in f.wires]
        or plan["power"] != list(f.power)
        or read(folder, "terrain.json") != terrain
        or read(folder, "missing.json")
    ):
        raise ValueError(f"Saved plan differs from the reconstruction in {folder}")
    audit.check_export(plan, (folder / "blueprint.txt").read_text())
    records = [json.loads(s) for s in (folder / "audit.jsonl").read_text().splitlines()]
    check = summary(plan, records)
    if any(len(o["counts"]) != 4 for o in check["outputs"]):
        raise ValueError(f"{folder} lacks all four output windows")
    return records, {
        "passed": check["passed"],
        "counts": {o["name"]: o["counts"] for o in check["outputs"]},
        "minimum": min(min(o["counts"]) for o in check["outputs"]),
    }


def run(base, out, engine=DEFAULT_ENGINE, verify=False):
    tech = Technology.load(Path("build/technology/space-age/library.json"))
    terrain = read(base, "terrain.json")
    reference = layout(tech, terrain)
    _, baseline = verify_saved(base, reference, terrain)
    if not baseline["passed"]:
        raise ValueError("The reference must pass all output checks")
    if base.resolve() == out.resolve() or out.resolve() in base.resolve().parents:
        raise ValueError("Keep the audit separate from the reference")
    out.mkdir(parents=True, exist_ok=True)
    problem = Factory(tech, terrain, reference.rate)
    banks = mapping(problem)
    proposals = []
    for seed in SEEDS:
        peak, score = placement_score(problem, banks, seed)
        proposals.append(dict(seed=seed, peak=peak, estimate=score))
    results = []
    layouts = {}
    for proposal in sorted(proposals, key=lambda p: (p["estimate"], p["seed"])):
        if proposal["peak"] > len(COLS):
            continue
        seed = proposal["seed"]
        original = reference if seed == reference.seed else None
        for assign in (channels.greedy, channels.shorten):
            candidate = dict(**proposal, assignment=assign.__name__)
            results.append(candidate)
            try:
                if assign is channels.greedy and original is not None:
                    f = original
                else:
                    f = layout(tech, terrain, router=assign, seeds=(seed,))
                candidate.update(metrics(f))
            except ValueError as error:
                candidate["rejected"] = str(error)
                continue
            if assign is channels.greedy:
                original = f
            if (
                original is None
                or fixed_entities(original) != fixed_entities(f)
                or original.sinks != f.sinks
                or original.cycles != f.cycles
            ):
                raise ValueError("A routing comparison changed the fixed inputs")
            name = f"{assign.__name__}-{seed}"
            if seed == reference.seed:
                name = "reference" if assign is channels.greedy else "fixed-rows"
            candidate["name"] = name
            layouts[name] = f

    feasible = [r for r in results if "rejected" not in r]
    shortlist = frontier(feasible, COSTS)
    for row in feasible:
        name = row["name"]
        if name == "reference":
            row["replay"] = baseline
            continue
        # Qualify the fixed-placement control and the static Pareto choices.
        # No engine result changes a placement or restarts an earlier pass.
        trial = out / name
        f = layouts[name]
        if verify and (row in shortlist or name == "fixed-rows"):
            trial.mkdir(exist_ok=True)
            for filename in ("terrain.zip", "terrain.json", "Nauvis-77-unbuilt.zip"):
                copyfile(base / filename, trial / filename)
            build(trial, engine=engine, factory=f)
            replay(trial, 43200, engine)
        if (trial / "audit.jsonl").is_file():
            records, row["replay"] = verify_saved(trial, f, terrain)
            if row["replay"]["passed"]:
                audit.report(f, trial, records)
                publish(trial, records)
    passed = [r for r in feasible if r.get("replay", {}).get("passed")]
    report = {
        "map_seed": terrain["seed"],
        "rate": reference.rate,
        "tracks": len(COLS),
        "selected_seed": reference.seed,
        "objectives": COSTS,
        "static_frontier": [r["name"] for r in shortlist],
        "verified_frontier": [r["name"] for r in frontier(passed, COSTS)],
        "proposals": proposals,
        "routes": results,
    }
    (out / "comparison.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reference", type=Path, default=Path("build/nauvis-belts"))
    p.add_argument("--output", type=Path, default=Path("build/sequential-audit"))
    p.add_argument("--engine", type=Path, default=DEFAULT_ENGINE)
    p.add_argument(
        "--verify",
        action="store_true",
        help="Replay the fixed-row comparison and the static frontier",
    )
    args = p.parse_args()
    data = run(args.reference, args.output, args.engine, args.verify)
    print(
        "Placement peak tracks:",
        dict(sorted(Counter(r["peak"] for r in data["proposals"]).items())),
    )
    print("Seed  Assignment  Surface  Pairs  Splitters  Total  Core area  Lowest packs/min")
    for row in data["routes"]:
        if "rejected" in row:
            print(row["seed"], row["assignment"], row["rejected"])
        else:
            print(
                f"{row['seed']:4}  {row['assignment']:10} {row['surface_belts']:6}  "
                f"{row['underground_pairs']:5} {row['splitters']:10} {row['belt_entities']:6} "
                f"{row['core_area']:10}  {row.get('replay', {}).get('minimum', 'unmeasured')}"
            )

    print("Static frontier", *data["static_frontier"])
    print("Verified frontier", *data["verified_frontier"])
    failed = [r["name"] for r in data["routes"] if r.get("replay", {}).get("passed") is False]
    if failed:
        print("Failed throughput:", *failed)
    # Rejection is a legitimate search result. The fixed-row comparison
    # itself is the regression test, so its replay must still qualify.
    if args.verify and not any(
        r.get("name") == "fixed-rows" and r.get("replay", {}).get("passed") for r in data["routes"]
    ):
        raise SystemExit("The fixed-row alternative did not qualify")


if __name__ == "__main__":
    main()
