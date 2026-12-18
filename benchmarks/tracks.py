"""Throughput and terminal cost for generated track cross-sections."""

import argparse
from fractions import Fraction
from pathlib import Path

from factorio_eda.problem import Problem, Target
from factorio_eda.structures import Options, discover
from factorio_eda.synthesis import Options as Policy
from factorio_eda.synthesis import synthesize
from factorio_eda.technology.engine import DEFAULT_ENGINE
from factorio_eda.technology.library import Technology

from .transport import BASE, circuits, compare, complete, science

ROOT = Path("build/tracks")
TRACKS = Options(tracks=True, long_handed=True, shared_pickups=True, max_copies=32, variants=5)


def furnaces(tech, n):
    """Supply exactly enough ore for n fully loaded electric furnaces."""
    rate = Fraction(75 * n, 2)
    problem = Problem(
        "nauvis",
        100,
        100,
        (),
        (),
        (Target("plate", "item", "iron-plate", rate, (99, 0)),),
        (Target("ore", "item", "iron-ore", rate, (0, 0)),),
    )
    return synthesize(
        problem, tech, Policy(recipes=("iron-plate",), machines=("electric-furnace",))
    )


def cases(tech):
    """Select whole graphs by topology, without specifying contact coordinates."""
    for n in (12, 13, 24, 25):
        choices = complete(discover(furnaces(tech, n), tech, TRACKS))
        yield f"iron{n}", choices[0]
        if n == 12:
            local = Options(dual_lane=True, max_copies=n, variants=24)
            independent = complete(discover(furnaces(tech, n), tech, local))
            yield "iron12-local", next(c for c in independent if c.info["terminal_tiles"] == 2 * n)
            yield "iron12-two", next(c for c in choices if c.info["rows"] == 2)
            yield (
                "iron12-separate",
                next(
                    c for c in choices if not (c.info["shared_belts"] or c.info["long_inserters"])
                ),
            )
        if n == 25:
            yield "iron25-pairs", next(c for c in choices if c.info["track"]["banks"] == 2)

    choices = complete(discover(science(tech, 4), tech, TRACKS))
    yield "science4", choices[0]
    yield "science4-single", next(c for c in choices if c.info["rows"] == 1)
    yield "science4-short", next(c for c in choices if not c.info["long_inserters"])

    for n in range(1, 5):
        belt = "transport-belt" if n < 3 else "fast-transport-belt"
        options = Options(tracks=True, dual_lane=True, belt=belt)
        yield f"circuits{n}", complete(discover(circuits(tech, n), tech, options))[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, default=DEFAULT_ENGINE)
    parser.add_argument("--simulate", action="store_true")
    args = parser.parse_args()
    tech = Technology.load(BASE)
    compare(
        ROOT, cases(tech), {tech.profile: tech}, args.engine if args.simulate else None, ticks=7200
    )


if __name__ == "__main__":
    main()
