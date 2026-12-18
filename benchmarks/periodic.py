"""Compare the same mapped graphs across the three structure searches."""

import argparse
import json
from dataclasses import replace
from pathlib import Path

from factorio_eda.structures import discover
from factorio_eda.technology.engine import DEFAULT_ENGINE
from factorio_eda.technology.library import Technology

from .tracks import TRACKS, furnaces
from .transport import BASE, circuits, compare, complete, science

ROOT = Path("build/periodic")
PERIODIC = replace(TRACKS, tracks=False, periodic=True)


def jobs(tech):
    for n in (12, 13, 24, 25):
        yield f"iron{n}", furnaces(tech, n), PERIODIC
    yield "science", science(tech, 4), PERIODIC
    yield (
        "circuits",
        circuits(tech, 2),
        replace(PERIODIC, long_handed=False, shared_pickups=False, dual_lane=True),
    )


def metrics(cells):
    """Keep the full retained set. Compare identical terminal budgets explicitly."""
    return [
        {
            key: c.info[key]
            for key in (
                "width",
                "height",
                "area",
                "terminal_tiles",
                "belts",
                "poles",
                "long_inserters",
                "contested_inputs",
            )
        }
        for c in cells
    ]


def candidates(tech, results):
    for label, graph, policy in jobs(tech):
        selected = {}
        for name, opts in (
            ("cell", replace(policy, periodic=False)),
            ("tracks", replace(policy, periodic=False, tracks=True)),
            ("periodic", policy),
        ):
            cells = complete(discover(graph, tech, opts))
            selected[name] = metrics(cells)
        results[label] = selected
        # Match the minimum number of external belt connections first.
        connected = min(cells, key=lambda c: (c.info["terminal_tiles"], c.info["area"]))
        if label == "iron25":
            yield "iron25-split", connected
            yield "iron25-dense", cells[0]
        elif label == "science":
            yield "science-two", connected
            yield "science-four", cells[0]
            yield "science-shift", next(c for c in cells if c.info["periodic"]["stagger"])
        else:
            yield label, connected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, default=DEFAULT_ENGINE)
    parser.add_argument("--simulate", action="store_true")
    args = parser.parse_args()
    tech = Technology.load(BASE)
    results = {}
    compare(
        ROOT,
        candidates(tech, results),
        {tech.profile: tech},
        args.engine if args.simulate else None,
        ticks=7200,
    )
    (ROOT / "searches.json").write_text(json.dumps(results, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
