"""Physically uncommitted production synthesis and a replaceable machine mapper."""

import json
from dataclasses import asdict

from ..database import Design, PassInfo
from ..problem import Problem
from ..technology.library import Technology
from ..technology.quality import tiers
from .candidates import Options, activities
from .mapping import map_machines, materialize
from .solver import Infeasible, SynthesisError, solve

__all__ = ["Infeasible", "Options", "SynthesisError", "synthesize", "remap"]


def synthesize(
    problem: Problem,
    tech: Technology,
    options: Options | None = None,
    *,
    seed: int = 0,
    production_only: bool = False,
) -> Design:
    options = options or Options()
    if options.localize and production_only:
        raise ValueError("Localization requires machine mapping.")
    root = Design.start(problem, tech, seed)
    columns = activities(tech, problem, options)
    rates = solve(problem, columns, options.objective)
    production = materialize(problem, columns, rates)
    config = asdict(options)
    localize = config.pop("localize")
    metadata = tuple((k, json.dumps(v)) for k, v in config.items())
    result = root.with_stage(production, PassInfo("highs", "1", metadata))
    if production_only:
        result.validate(tech)
        return result
    return remap(result, tech, localize=localize)


def remap(
    design: Design, tech: Technology, *, machines=None, machine_quality=None, localize=()
) -> Design:
    """Branch at the production stage without requiring an LP solution or solver state."""
    if design.production is None:
        raise ValueError("Machine mapping requires a production checkpoint.")
    previous = design.history[0][1]
    config = dict(previous.options) if previous.algorithm == "highs" else {}
    if machines is None:
        machines = json.loads(config.get("machines", "[]"))
    if machine_quality is None:
        machine_quality = json.loads(config.get("machine_quality", '"normal"'))
    if machine_quality not in tiers(tech, design.problem.quality_cap):
        raise ValueError(f"Unavailable machine quality {machine_quality!r}.")
    if unknown := set(machines) - tech.entities.keys():
        raise ValueError(f"Unknown equipment {sorted(unknown)}.")
    opts = Options(
        machines=tuple(machines), machine_quality=machine_quality, localize=tuple(localize)
    )
    mapped = map_machines(tech, design.problem, design.production, opts)
    metadata = tuple(
        (name, json.dumps(getattr(opts, name)))
        for name in ("machines", "machine_quality", "localize")
    )
    result = design.with_stage(mapped, PassInfo("balanced-split", "1", metadata))
    result.validate(tech)
    return result
