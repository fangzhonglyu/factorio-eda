"""Choose routed cell hierarchies, place on the source map and connect their pins."""

import json
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from heapq import heappop, heappush

from ..blueprint import blueprint, encode
from ..composition.cover import exact_covers
from ..database import Design
from ..optimization import OBJECTIVES, design_cost, frontier
from ..structures import Options as Equipment
from ..structures import discover
from ..structures.groups import Network
from .build import build
from .model import connect, drill_row, template
from .place import anneal
from .router import branch_groups, route


@dataclass(frozen=True)
class Options:
    seed: int = 7
    iterations: int = 1600
    placements: int = 3
    retries: int = 5
    covers: int = 3
    max_cells: int = 5
    variants: int = 4
    belt: str = "transport-belt"
    underground: bool = True
    objective: str = "routing"


@dataclass
class Result:
    design: Design | None
    report: dict

    def write(self, directory, tech, measurement=None):
        from ..visualization import bundle, scene

        directory.mkdir(exist_ok=True, parents=True)
        report = dict(self.report)
        if self.design:
            analysis = self.design.validate(tech)
            self.design.write(directory / "factory.json", tech)
            (directory / "blueprint.txt").write_text(encode(blueprint(analysis, tech)) + "\n")
            data = scene(analysis, tech, "Routed factory")
            data["floorplan"] = report["selected"]
            if measurement is not None:
                data["verification"] = report["measurement"] = measurement
            (directory / "index.html").write_text(bundle([data]), encoding="utf-8")
        (directory / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")


def _combinations(pool, limit):
    """Visit low-cost combinations without expanding an exponential product."""
    origin = (0,) * len(pool)
    queue = [(sum(group[0][0] for group in pool), origin)]
    seen = {origin}
    for _ in range(limit):
        if not queue:
            break
        cost, positions = heappop(queue)
        yield [pool[i][j][1] for i, j in enumerate(positions)]
        for i, j in enumerate(positions):
            if j + 1 == len(pool[i]):
                continue
            neighbor = positions[:i] + (j + 1,) + positions[i + 1 :]
            if neighbor not in seen:
                seen.add(neighbor)
                heappush(queue, (cost + pool[i][j + 1][0] - pool[i][j][0], neighbor))


def _choices(net, cells, options, eq):
    mines = [drill_row(net, op, eq) for op in net.analysis.design.production.mining]
    supported = set(net.graph) | {mid for m in mines for mid in m.members}
    if missing := set(net.machines) - supported:
        raise ValueError("Unsupported mapped machines: " + ", ".join(sorted(missing)))
    library = defaultdict(list)
    for i, c in enumerate(cells, 1):
        m = template(net, c, c.info.get("origin", f"cell-{i:03d}"))
        cost = m.size[0] * m.size[1] + 2 * len({tuple(p["tile"]) for p in c.info["ports"]})
        library[tuple(sorted(m.members))].append((cost, m))
    for group in library.values():
        group.sort(key=lambda item: item[0])
    for cover in exact_covers(library, set(net.graph), options, minimum=1):
        pool = [library[k][: options.variants] for k in cover.groups]
        # Try low proxy costs first, retaining shape changes as independent
        # annealing starts. Geometry and routing can reverse the cover order.
        for picked in _combinations(pool, options.variants):
            yield mines + picked


def _metrics(design, tech):
    by_type = Counter(
        tech.entities[p.prototype]["type"] for p in design.layout.placements if p.prototype
    )
    return {
        "belts": by_type["transport-belt"],
        "tunnels": by_type["underground-belt"] // 2,
        "splitters": by_type["splitter"],
        "poles": by_type["electric-pole"],
    }


def solve(source, tech, cells=None, options=None, *, placer=anneal, router=route):
    """Route a supplied library or request new output geometry after a failed cover."""
    if cells is None:
        initial = discover(source, tech).candidates
        result = solve(source, tech, initial, options, placer=placer, router=router)
        if not result.design and len(source.problem.targets) > 1:
            separate = discover(source, tech, Equipment(separate_outputs=True)).candidates
            retry = solve(source, tech, separate, options, placer=placer, router=router)
            retry.report["separate_outputs"] = True
            retry.report["previous_search"] = result.report["search"]
            return retry
        return result
    opts = options or Options()
    if opts.objective not in ("routing", *OBJECTIVES):
        raise ValueError(f"Unknown placement objective {opts.objective}")
    if (
        min(opts.placements, opts.retries, opts.covers, opts.max_cells, opts.variants) < 1
        or opts.iterations < 0
    ):
        raise ValueError("Use positive floorplan search limits and nonnegative iterations")
    eq = Equipment(belt=opts.belt, dual_lane=True, underground=opts.underground).equipment(tech)
    reach = tech.entities[eq.underground]["max_distance"] if eq.underground else 0
    net = Network(source.validate(tech), tech)
    report = {"options": asdict(opts), "search": []}
    best = None
    for macros in _choices(net, cells, opts, eq):
        log = {"macros": [m.name for m in macros], "routes": []}
        report["search"].append(log)
        try:
            nets = connect(source, macros, eq)
            branch_groups(nets)
        except ValueError as exc:
            log["rejected"] = str(exc)
            continue

        def probe(sites, estimate, macros=macros, nets=nets, log=log):
            nonlocal best
            attempt = {"estimate": estimate, "greedy": not log["routes"]}
            log["routes"].append(attempt)
            paths = router(source.problem, macros, sites, nets, reach, opts.retries)
            if not paths:
                attempt["rejected"] = "external routing exhausted"
                return False
            try:
                design, posts = build(source, tech, macros, sites, nets, paths, eq, opts)
            except ValueError as exc:
                attempt["rejected"] = str(exc)
                return False
            metrics = _metrics(design, tech)
            # Charge existing cell belts once. External bend/tunnel penalties
            # are included in the router cost.
            internal = sum(
                1
                for m in macros
                for p in m.layout.placements
                if p.prototype
                and tech.entities[p.prototype]["type"] in ("transport-belt", "underground-belt")
            )
            cost = (
                paths.cost
                + 10 * internal
                + 15 * metrics["poles"]
                + sum(w * h for w, h in (m.size for m in macros))
            )
            bom = design_cost(tech, design)
            attempt.update(
                metrics,
                cost=cost,
                bridge_poles=posts,
                retries=paths.retries,
                **{k: bom[k] for k in OBJECTIVES},
            )
            rank = (cost,) if opts.objective == "routing" else (bom[opts.objective], cost)
            if best is None or rank < best[0]:
                best = rank, design
                report["selected"] = {
                    **attempt,
                    "construction": bom,
                    "placements": [
                        {"name": m.name, "machines": len(m.members), **asdict(s)}
                        for m, s in zip(macros, sites, strict=True)
                    ],
                    "connections": [
                        {
                            "source": n.start.index,
                            "destination": n.end.index,
                            "per_minute": str(n.rate),
                            "tiles": len(path),
                            "transfers": [f.edge for f in n.flows],
                        }
                        for n, path in zip(nets, paths.runs, strict=True)
                    ],
                }
            return True

        sampled, stats = placer(source.problem, macros, nets, opts, probe)
        log["placement"] = stats
        for sites, estimate in sampled:
            probe(sites, estimate)
        if not log["routes"]:
            log["rejected"] = "legal placement search exhausted"
    report["status"] = "routed" if best else "search exhausted"
    successes = [
        dict(r, topology=i, probe=j)
        for i, entry in enumerate(report["search"])
        for j, r in enumerate(entry["routes"])
        if "cost" in r
    ]
    report["frontier"] = frontier(successes, (*OBJECTIVES, "cost"))
    report["greedy_cost"] = min(
        (
            r["cost"]
            for entry in report["search"]
            for r in entry["routes"]
            if r["greedy"] and "cost" in r
        ),
        default=None,
    )
    if best:
        report["selected"]["greedy_cost"] = report["greedy_cost"]
    return Result(best[1] if best else None, report)
