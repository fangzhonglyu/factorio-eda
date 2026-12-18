"""Measure the quality split of the synthesized cable operation, independent of routing."""

import json
import sys
from math import sqrt
from pathlib import Path

from factorio_eda.blueprint import blueprint, encode
from factorio_eda.database import Design, Layout, PassInfo, Placement, Pose
from factorio_eda.technology.library import Technology
from factorio_eda.technology.quality import tiers
from factorio_eda.verification import run_fixture


def measure(root: Path):
    tech = Technology.load(Path("build/technology/space-age/library.json"))
    d = Design.load(Path("build/checkpoints/graded-cable.json"), tech)
    (machine,) = d.implementation.machines
    placed = d.with_stage(Layout((Placement(machine.id, Pose.tile(8, 8)),)), PassInfo("probe", "1"))
    data = {
        "blueprint": encode(blueprint(placed.validate(tech), tech, layout_only=True)),
        "tiers": tiers(tech, d.problem.quality_cap),
    }
    counts = run_fixture(tech, root, Path(__file__).with_suffix(".lua"), data, 3602)
    total = sum(counts.values())
    if total < 10000:
        raise RuntimeError(f"Too few cable samples ({total})")
    demand = sum(t.per_minute for t in d.problem.targets)
    expected = {t.quality: float(t.per_minute / demand) for t in d.problem.targets}
    # Two cables per craft. Conservatively treat each pair as one quality roll.
    passed = not (counts.keys() - expected.keys()) and all(
        abs(counts.get(k, 0) / total - p) <= 6 * sqrt(p * (1 - p) / (total / 2))
        for k, p in expected.items()
    )
    return {
        "counts": counts,
        "expected": expected,
        "observed": {k: v / total for k, v in counts.items()},
        "passed": passed,
        "engine": tech.version,
    }


if __name__ == "__main__":
    result = measure(Path(sys.argv[1]))
    report = json.dumps(result, sort_keys=True, indent=2)
    Path("build/quality-measurements.json").write_text(report + "\n")
    print(report)
    if not result["passed"]:
        raise SystemExit(1)
