"""Large solid production networks with a shared, interval-allocated belt bus."""

import json
from collections import Counter
from dataclasses import asdict, dataclass
from fractions import Fraction

from ..blueprint import blueprint, encode
from ..database import Design
from ..structures import Options as Equipment
from .build import LayoutBuilder
from .plan import banks, channel_plan


@dataclass
class Result:
    design: Design
    report: dict

    def write(self, directory, tech, measurement=None):
        from .view import render

        directory.mkdir(exist_ok=True, parents=True)
        analysis = self.design.validate(tech)
        self.design.write(directory / "factory.json", tech)
        bp = encode(blueprint(analysis, tech))
        (directory / "blueprint.txt").write_text(bp + "\n")
        report = dict(self.report)
        if measurement:
            report["measurement"] = measurement
        (directory / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        (directory / "index.html").write_text(render(analysis, tech, report, bp), encoding="utf-8")


def solve(source, tech, *, belt="express-transport-belt", margin=Fraction(11, 10)):
    if margin < 1:
        raise ValueError("Bank sizing margin must be at least one")
    if not source.implementation:
        raise ValueError("Expected a mapped design")
    source.validate(tech)
    eq = Equipment(dual_lane=True, long_handed=True, underground=True, belt=belt).equipment(tech)
    if tech.entities[eq.underground]["max_distance"] < 4:
        raise ValueError("The bus needs a tunnel span of four tiles")
    rows = channel_plan(source.problem, banks(source, tech, eq, margin))
    design = LayoutBuilder(source, tech, eq, rows).finish()
    machines = Counter(m.prototype for m in design.implementation.machines)
    bill = machines + Counter(p.prototype for p in design.layout.placements if p.prototype)
    report = {
        "algorithm": "interval-bus",
        "upstream_margin": str(margin),
        "recipes": len(design.production.processes),
        "machines": dict(machines),
        "entities": sum(bill.values()),
        "bill": dict(bill),
        "lane_capacity": str(eq.lane_rate),
        "banks": [
            {
                "id": b.key,
                "name": b.output.name,
                "quality": b.output.quality,
                "rate": str(b.rate),
                "count": len(b.machines),
                "side": b.side,
                "trunk": b.trunk,
                "start": b.y(b.output),
                "end": max(b.consumers.values()),
                "bounds": asdict(b.bounds),
                "consumers": {k: str(q) for k, q in b.demands.items()},
                "inputs": {m.name: str(q) for m, q in b.needs.items()},
            }
            for b in sorted(rows.values(), key=lambda b: b.center)
        ],
    }
    return Result(design, report)
