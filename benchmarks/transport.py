"""Reproducible comparisons of local transport options on matched machine graphs."""

import argparse
import json
from dataclasses import replace
from pathlib import Path

from factorio_eda.blueprint import blueprint, encode
from factorio_eda.problem import Problem, Target
from factorio_eda.structures import Options, discover
from factorio_eda.synthesis import Options as Policy
from factorio_eda.synthesis import synthesize
from factorio_eda.technology.engine import DEFAULT_ENGINE
from factorio_eda.technology.library import Technology
from factorio_eda.verification import simulate
from factorio_eda.visualization import bundle, scene

ROOT = Path("build/transport")
BASE = Path("build/technology/base/library.json")
EXPANSION = Path("build/technology/space-age/library.json")
ADVANCED = Options(long_handed=True, underground=True, dual_lane=True)


def science(tech, count, quality="normal"):
    """Each normal assembling machine 2 makes nine automation science packs per minute."""
    demand = count * 9
    p = Problem(
        "nauvis",
        100,
        100,
        (),
        (),
        (Target("packs", "item", "automation-science-pack", demand, (99, 50), quality),),
        (
            Target("gears", "item", "iron-gear-wheel", demand, (0, 20), quality),
            Target("copper", "item", "copper-plate", demand, (0, 30), quality),
        ),
        quality_cap=quality if quality != "normal" else None,
    )
    return synthesize(
        p, tech, Policy(recipes=("automation-science-pack",), machines=("assembling-machine-2",))
    )


def circuits(tech, count):
    p = Problem(
        "nauvis",
        100,
        100,
        (),
        (),
        (Target("out", "item", "electronic-circuit", 180 * count, (99, 50)),),
        (
            Target("fe", "item", "iron-plate", 180 * count, (0, 20)),
            Target("cu", "item", "copper-plate", 270 * count, (0, 30)),
        ),
    )
    return synthesize(
        p,
        tech,
        Policy(recipes=("copper-cable", "electronic-circuit"), machines=("assembling-machine-2",)),
    )


def complete(catalog):
    """Exclude subgraphs, which have different production obligations."""
    total = len(catalog.source.implementation.machines)
    return [c for c in catalog.candidates if len(c.design.implementation.machines) == total]


def cases(tech):
    single = science(tech, 1)
    for name, opts in [
        ("compact", ADVANCED),
        ("surface", Options()),
        ("long", Options(long_handed=True)),
        ("dual", Options(dual_lane=True)),
    ]:
        yield name, complete(discover(single, tech, opts))[0]

    four = science(tech, 4)
    for name, opts in [
        ("array-surface", Options()),
        ("array-tunnels", Options(underground=True)),
        ("array-compact", ADVANCED),
    ]:
        yield name, complete(discover(four, tech, opts))[0]

    primary = complete(discover(circuits(tech, 1), tech, replace(ADVANCED, variants=12)))
    yield "circuits-compact", primary[0]
    # An illustrative alternative, deliberately selected to exercise all resources.
    yield (
        "circuits-combined",
        next(
            c
            for c in primary
            if all(c.info[k] for k in ("long_inserters", "underground_pairs", "shared_belts"))
        ),
    )
    yield (
        "circuits-row",
        complete(
            discover(
                circuits(tech, 4), tech, Options(belt="express-transport-belt", dual_lane=True)
            )
        )[0],
    )


def pickup_cases(tech, expansion):
    """Compare single contacts, uniform copies and alternative array interfaces."""
    options = Options(shared_pickups=True)
    for name, n in (("shared", 1), ("pair", 2)):
        yield name, complete(discover(science(tech, n), tech, options))[0]
    four = science(tech, 4)
    pool = complete(discover(four, tech, replace(options, variants=12)))
    yield (
        "inline",
        next(
            c
            for c in pool
            if c.info["shared_pickups"] == 4 and not (c.info["mirror_x"] or c.info["mirror_y"])
        ),
    )
    frontier = complete(discover(four, tech, options))
    for name, tiles in (("folded", 4), ("opposed", 3), ("through", 2)):
        yield name, next(c for c in frontier if c.info["terminal_tiles"] == tiles)
    fast = Options(dual_lane=True, belt="fast-transport-belt")
    yield "fast-row", complete(discover(circuits(tech, 4), tech, fast))[0]
    rare = science(expansion, 4, quality="rare")
    yield "rare-pair-row", complete(discover(rare, expansion, options))[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, default=DEFAULT_ENGINE)
    parser.add_argument("--simulate", action="store_true")
    parser.add_argument("--pickups", action="store_true", help="Run the shared pickup study")
    args = parser.parse_args()
    base = Technology.load(BASE)
    libraries = {base.profile: base}
    if args.pickups:
        expansion = Technology.load(EXPANSION)
        libraries[expansion.profile] = expansion
        selected = pickup_cases(base, expansion)
    else:
        selected = cases(base)
    root = Path("build/cell-study") if args.pickups else ROOT
    compare(root, selected, libraries, args.engine if args.simulate else None)


def compare(root, selected, libraries, engine, *, ticks=3600):
    """Publish routed snapshots, blueprint strings and per-terminal test results."""
    root.mkdir(parents=True, exist_ok=True)
    entries = []
    scenes = []
    ok = True
    for name, c in selected:
        d = c.design
        tech = libraries[d.technology.profile]
        analysis = d.validate(tech)
        d.write(root / (name + ".json"), tech)
        (root / (name + ".txt")).write_text(encode(blueprint(analysis, tech)) + "\n")
        data = scene(analysis, tech, name)
        data["structure"] = c.info
        entry = {"name": name, **c.info}
        if engine is not None:
            report = simulate(analysis, tech, engine, warmup=ticks, window=ticks, windows=3)
            entry["measurement"] = data["verification"] = report
            ok &= report["passed"]
        print(
            name,
            c.info["area"],
            [row["counts"] for row in entry.get("measurement", {}).get("targets", [])],
            flush=True,
        )
        entries.append(entry)
        scenes.append(data)
    (root / "comparison.json").write_text(json.dumps(entries, indent=2, sort_keys=True) + "\n")
    (root / "index.html").write_text(bundle(scenes), encoding="utf-8")
    if not ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
