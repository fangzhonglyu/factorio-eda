"""Search the seed-77 manufacturing districts under per-output throughput constraints."""

import argparse
import json
from dataclasses import asdict, replace
from itertools import islice
from math import ceil
from os.path import relpath
from pathlib import Path
from shutil import copyfile

from ..optimization import OBJECTIVES, footprint, frontier, measure
from ..technology.engine import DEFAULT_ENGINE
from ..technology.library import Technology
from .area import regions
from .plan import OUTLET_Y, SCIENCES
from .run import build, layout, replay
from .sizing import Tuning
from .view import publish, summary

# Retain the exploration points too. Low projected build cost can hide
# a charge bottleneck, a slow cold start or starvation of a single recipe.
SITE_OBJECTIVES = (*OBJECTIVES, "core")
PACKED = Tuning(
    beacon=3,
    local=3,
    wet=3,
    drill=3,
    reserve=180,
    fast_limit=40,
    fleet=3650,
    pipe_min=6,
    compact=True,
)
INTERLEAVED = replace(PACKED, cell_height=10, utility_height=2, buffer_seconds=25, route_weight=4)
PROFILES = {
    "interlock": INTERLEAVED,
    "cluster": replace(INTERLEAVED, cell_height=12, buffer_seconds=32),
    "packed": PACKED,
    "packed-south": replace(PACKED, south_limit=OUTLET_Y[-1]),
    "shared": Tuning(3, 1, 2, 2, 190, 60, 16, 4800, pipe_min=7),
    "economical": Tuning(1, 1, 2, 2, 185, 80, 18, 4420, pipe_min=9),
    "small": Tuning(3, 2, 3, 3, 190, 40, 16, 5400, pipe_min=6),
    "dense": Tuning(3, 1, 3, 3, 190, 40, 16, 5800),
    "frugal": Tuning(1, 1, 2, 2, 185, 80, 18, 5300),
    "balanced": Tuning(2, 1, 3, 2, 190, 40, 18, 5600),
    "compact": Tuning(3, 2, 2, 2),
    "lean": Tuning(),
    "economy": Tuning(2, 0, 1, 1, 160, 115, 28, 4300),
}


def placements(tech, data):
    """For each refinement sweep the row alignment before invoking the engine."""
    yield from PROFILES.items()
    for name, objective, point in [
        ("footprint", "occupied", replace(PROFILES["small"], local=3, reserve=180)),
        (
            "inventory",
            "build_items",
            replace(PROFILES["shared"], reserve=182, fast_limit=45, fleet=4450, pipe_min=5),
        ),
        (
            "ore",
            "solids",
            replace(
                PROFILES["economical"], drill=1, local=0, reserve=155, fast_limit=95, pipe_min=0
            ),
        ),
    ]:
        proposals = []
        for origin in (-56, -52, -60, -64, -70):
            policy = replace(point, origin=origin, pack_bounds=True)
            factory = layout(tech, data, tuning=policy)
            robots = policy.robots_per_port(factory) * sum(
                e["name"] == "roboport" for e in factory.entities
            )
            m = measure(tech, factory.entities, robots)
            proposals.append(((m[objective], m["envelope"]), policy))
        yield name, min(proposals, key=lambda pair: pair[0])[1]


def assess(tech, folder, name, policy):
    plan = json.loads((folder / "plan.json").read_text())
    logs = [json.loads(line) for line in (folder / "audit.jsonl").read_text().splitlines()]
    report = summary(plan, logs)
    costs = measure(tech, plan["entities"], report["robots"])
    geometry = regions(tech, plan["entities"])
    costs.update(core=geometry["core"]["area"], regions=geometry)
    if report["robots"] != plan["robots"] * report["bill"]["roboport"]:
        raise ValueError("Robot inventory does not match the candidate")
    if policy:
        (folder / "construction.json").write_text(
            json.dumps(costs, indent=2, sort_keys=True) + "\n"
        )
        if report["passed"]:
            publish(folder, logs, geometry=geometry)
    return {
        **costs,
        "name": name,
        "parameters": asdict(policy) if policy else None,
        "peak_busy": max(r["robots"] - r["available"] for r in logs),
        "passed": report["passed"],
        "rate": plan["rate"],
        "sinks": plan["sinks"],
        "outputs": report["outputs"],
        "seed": plan["seed"],
    }


def select(rows, objective="balanced"):
    baseline = rows[0]
    if not baseline["passed"]:
        raise ValueError("The reference must pass the full replay. Run make verify-nauvis.")
    if any(b[k] != baseline[k] for b in rows for k in ("rate", "seed", "sinks")):
        raise ValueError("Cannot compare different map seeds, targets or outlets")
    valid = frontier([row for row in rows if row["passed"]], SITE_OBJECTIVES)

    def score(row):
        # Equal importance to fractions of the original materials, inventory,
        # occupied tiles and site envelope. Avoid counting entity totals twice.
        return (
            sum(row[k] / baseline[k] for k in ("solids", "build_items", "occupied", "envelope")) / 4
        )

    def key(row):
        return (score(row) if objective == "balanced" else row[objective], score(row), row["name"])

    return sorted(valid, key=key)


def refinements(rows):
    """Use observed fleet utilization to propose a smaller fleet, then test it again."""
    seen = set()
    for metric in ("balanced", "occupied", "solids"):
        leader = select(rows, metric)[0]
        if not leader["parameters"] or leader["name"] in seen:
            continue
        seen.add(leader["name"])
        fleet = ceil(leader["peak_busy"] * 115 / 100)
        if fleet <= leader["robots"] - leader["bill"]["roboport"]:
            yield leader["name"] + "-trim", replace(Tuning(**leader["parameters"]), fleet=fleet)


def drawing(tech, plan):
    """Compact vector data for comparing placements at the same map scale."""
    colors = {
        "electric-furnace": 1,
        "assembling-machine-3": 2,
        "chemical-plant": 3,
        "oil-refinery": 3,
        "big-mining-drill": 4,
        "pumpjack": 4,
        "offshore-pump": 4,
        "transport-belt": 5,
        "pipe": 6,
        "pipe-to-ground": 6,
    }
    for e in plan["entities"]:
        w, h = footprint(tech, e["name"], e["direction"])
        category = 5 if e.get("recipe") in SCIENCES else colors.get(e["name"], 0)
        yield [int(e["x"] - w / 2), int(e["y"] - h / 2), w, h, category]


def write_comparison(base, out, rows, objective, drawings):
    best = select(rows, objective)
    result = {
        "objective": objective,
        "winner": best[0]["name"],
        "frontier": [r["name"] for r in best],
        "reference": relpath(base, out),
        "winners": {k: select(rows, k)[0]["name"] for k in ("balanced", *SITE_OBJECTIVES)},
        "candidates": rows,
    }
    (out / "comparison.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    template = Path(__file__).with_name("compare.html").read_text()
    (out / "index.html").write_text(
        template.replace(
            "/*DATA*/",
            json.dumps(dict(result, drawings=drawings), separators=(",", ":")).replace(
                "<", "\\u003c"
            ),
        )
    )
    return result


def search(base, out, objective, budget, engine, resume=False, refine=False):
    tech = Technology.load(Path("build/technology/space-age/library.json"))
    terrain = json.loads((base / "terrain.json").read_text())
    if terrain["seed"] != 77 or not terrain["peaceful"]:
        raise ValueError("The Nauvis optimization benchmark uses peaceful seed 77")
    rows = [assess(tech, base, "reference", None)]
    select(rows)
    drawings = {"reference": list(drawing(tech, json.loads((base / "plan.json").read_text())))}
    if out.resolve() == base.resolve():
        raise ValueError("Use a separate output directory for candidate saves")
    out.mkdir(exist_ok=True, parents=True)

    def trials():
        yield from islice(placements(tech, terrain), budget)
        if refine:
            yield from refinements(rows.copy())

    for name, policy in trials():
        dest = out / name
        dest.mkdir(exist_ok=True)
        reuse = resume and (dest / "audit.jsonl").is_file()
        if reuse:
            saved = json.loads((dest / "plan.json").read_text())
            replica = layout(tech, terrain, tuning=policy)
            if (
                saved["entities"] != replica.entities
                or saved["robots"] != policy.robots_per_port(replica)
                or saved["wires"] != [list(w) for w in replica.wires]
                or saved["sinks"] != replica.sinks
                or json.loads((dest / "terrain.json").read_text()) != terrain
            ):
                print(f"Rebuilding {name} because placement or terrain changed.", flush=True)
                reuse = False
        if not reuse:
            for file in ("terrain.json", "terrain.zip", "Nauvis-77-unbuilt.zip"):
                copyfile(base / file, dest / file)
            build(dest, engine=engine, tuning=policy)
            replay(dest, 43200, engine)
        row = assess(tech, dest, name, policy)
        rows.append(row)
        print(
            name,
            "pass" if row["passed"] else "fail",
            row["build_items"],
            "items",
            row["occupied"],
            "tiles",
            flush=True,
        )
        drawings[name] = list(drawing(tech, json.loads((dest / "plan.json").read_text())))
        result = write_comparison(base, out, rows, objective, drawings)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, default=Path("build/nauvis-science"))
    parser.add_argument("--output", type=Path, default=Path("build/nauvis-opt"))
    parser.add_argument("--engine", type=Path, default=DEFAULT_ENGINE)
    parser.add_argument("--objective", choices=("balanced", *SITE_OBJECTIVES), default="balanced")
    parser.add_argument("--trials", type=int, default=3, choices=range(1, len(PROFILES) + 4))
    parser.add_argument("--resume", action="store_true", help="Reuse matching existing engine runs")
    parser.add_argument(
        "--refine",
        action="store_true",
        help="Retest smaller fleets inferred from up to three leaders",
    )
    args = parser.parse_args()
    result = search(
        args.reference,
        args.output,
        args.objective,
        args.trials,
        args.engine,
        args.resume,
        args.refine,
    )
    print("Selected", result["winner"], "from", result["frontier"])


if __name__ == "__main__":
    main()
