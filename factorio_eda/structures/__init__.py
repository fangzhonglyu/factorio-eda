"""Discover locally routable, repeatable structures from an implementation graph."""

import json
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, replace
from fractions import Fraction
from math import floor
from pathlib import Path

from ..blueprint import blueprint, encode
from ..database import Design, operation
from ..technology.library import Technology
from . import periodic
from .groups import Network
from .physical import Equipment, Physical, build, physical
from .search import access, disjoint, patterns, repeat, shapes
from .tracks import Run, runs
from .transport import streams, terminal_streams


@dataclass(frozen=True)
class Options:
    max_machines: int = 5
    max_copies: int = 8
    beam: int = 80
    budget: int = 600
    variants: int = 3
    belt: str = "transport-belt"
    arm_rate: int = 120
    separate_outputs: bool = False
    long_handed: bool = False
    underground: bool = False
    dual_lane: bool = False
    shared_pickups: bool = False
    tracks: bool = False
    periodic: bool = False
    periodic_budget: int = 480

    def equipment(self, tech):
        if self.tracks and self.periodic:
            raise ValueError("Choose one structure search algorithm.")
        if (
            min(
                self.max_machines,
                self.max_copies,
                self.beam,
                self.budget,
                self.variants,
                self.periodic_budget,
            )
            <= 0
        ):
            raise ValueError("Search limits must be positive.")
        if not 1 <= self.arm_rate <= 120:
            raise ValueError("Use a fast inserter reservation between 1 and 120 items/min.")
        for name, kind in (
            (self.belt, "transport-belt"),
            ("fast-inserter", "inserter"),
            ("medium-electric-pole", "electric-pole"),
        ):
            if tech.entities.get(name, {}).get("type") != kind:
                raise ValueError(f"Missing {kind} prototype {name}.")
        speed = Fraction(str(tech.entities[self.belt]["speed"]))
        long = tech.entities.get("long-handed-inserter", {})
        if self.long_handed:
            offsets = [
                tuple(floor(v + 0.5) for v in long.get(field, ()))
                for field in ("pickup_position", "insert_position")
            ]
            if offsets != [(0, -2), (0, 2)]:
                raise ValueError("Expected standard long-handed inserter reach.")
        tunnel = (
            tech.entities[self.belt].get("related_underground_belt") if self.underground else None
        )
        if self.underground and tech.entities.get(tunnel, {}).get("type") != "underground-belt":
            raise ValueError(f"No underground counterpart for {self.belt}.")
        return Equipment(
            "fast-inserter",
            Fraction(self.arm_rate),
            self.belt,
            speed * 4 * 60 * 60,
            "medium-electric-pole",
            long_rate=Fraction(min(60, self.arm_rate)) if self.long_handed else Fraction(),
            underground=tunnel,
            dual_lane=self.dual_lane or self.shared_pickups,
            shared_pickups=self.shared_pickups,
        )


@dataclass
class Trial:
    plan: Physical
    units: tuple[tuple[str, ...], ...]
    columns: int = 1
    rows: int = 1
    mirror: tuple[int, int] = (0, 0)
    pitch: tuple[int | None, int | None] = (0, 0)
    contested: int = 0
    track: Run | None = None
    lattice: dict | None = None

    @property
    def terminal_tiles(self):
        return len(
            {path[0 if t.side == "in" else -1] for path, taps, _ in self.plan.lines for t in taps}
        )

    @property
    def interface(self):
        """Group equivalent contact geometries without merging distinct pinouts."""
        area = self.plan.area
        ports = set()
        for path, taps, turns in self.plan.lines:
            assignments = self.plan.assignments
            for (side, material, _), group in terminal_streams(taps, assignments).items():
                x, y = path[0 if side == "in" else -1]
                ports.add(
                    (
                        x - area.x,
                        y - area.y,
                        turns,
                        material,
                        side,
                        frozenset(assignments[t] for t in group),
                        sum(t.rate for t in group),
                    )
                )
        return area.width, area.height, frozenset(ports)


def shortlist(trials, limit, *, retain_interfaces=False):
    """Discard dominated costs only within a compatible interface. Preserve shape diversity."""
    buckets = defaultdict(list)
    for trial in trials:
        front = buckets[trial.interface]

        def dominates(a, b):
            return all(x <= y for x, y in zip(a.plan.cost, b.plan.cost, strict=True))

        if any(dominates(t, trial) for t in front):
            continue
        front[:] = [t for t in front if not dominates(trial, t)]
        front.append(trial)
    ordered = sorted(
        (t for bucket in buckets.values() for t in bucket), key=lambda t: (t.contested, t.plan.cost)
    )
    frontier, chosen, extra = [], [], []
    seen = set()
    if retain_interfaces:
        # Prefer a genuine area vs. boundary tradeoff over a rotated copy.
        ordered.sort(key=lambda t: (t.contested, t.plan.cost[0], t.terminal_tiles))
    fewest = float("inf")
    for t in ordered:
        shape = t.plan.area.width, t.plan.area.height, t.mirror, (t.lattice or {}).get("stagger")
        if retain_interfaces and t.contested == ordered[0].contested and t.terminal_tiles < fewest:
            fewest = t.terminal_tiles
            frontier.append(t)
        else:
            (extra if shape in seen else chosen).append(t)
        seen.add(shape)
    if 1 < limit < len(frontier):
        return frontier[: limit - 1] + frontier[-1:]
    if frontier and frontier[0].lattice and len(frontier) < limit:
        for i, t in enumerate(chosen):
            if t.lattice and t.lattice["stagger"]:
                chosen.insert(0, chosen.pop(i))
                break
    return (frontier + chosen + extra)[:limit]


@dataclass
class Candidate:
    design: Design
    info: dict

    @property
    def rank(self):
        i = self.info
        return (
            -Fraction(i["internal_per_minute"]),
            -len(self.design.implementation.machines),
            i["contested_inputs"],
            i["area"],
            len(i["ports"]),
            i["belts"],
            i["poles"],
        )


@dataclass
class Catalog:
    options: Options
    source: Design
    candidates: list[Candidate]
    fallback: dict[str, str]
    searched: int
    truncated: bool
    periodic_stats: periodic.Stats | None = None

    def write(self, directory: Path, tech: Technology):
        directory.mkdir(exist_ok=True, parents=True)
        records = []
        for i, candidate in enumerate(self.candidates, 1):
            stem = f"cell-{i:03d}"
            candidate.design.write(directory / (stem + ".json"), tech)
            records.append({"checkpoint": stem + ".json", **candidate.info})
        if self.candidates:
            best = self.candidates[0].design.validate(tech)
            (directory / "first.txt").write_text(encode(blueprint(best, tech)) + "\n")
        data = {
            "schema": 1,
            "technology": asdict(self.source.technology),
            "options": asdict(self.options),
            "searched_motifs": self.searched,
            "budget_exhausted": self.truncated,
            "fallback": self.fallback,
            "candidates": records,
        }
        if self.periodic_stats:
            data["periodic_stats"] = asdict(self.periodic_stats)
        (directory / "catalog.json").write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


def _units(net, motif, eq, opts):
    # Give short-reach alternatives their own beam so enabling long arms
    # cannot crowd the best near-belt arrangements out of partial search.
    modes = [None]
    dedicated = replace(eq, shared_pickups=False)
    if eq.long_rate and eq.dual_lane:
        modes.append(replace(dedicated, long_rate=Fraction()))
    if eq.long_rate or eq.underground or eq.dual_lane:
        modes.append(dedicated)
    if eq.shared_pickups:
        modes.append(replace(eq, long_rate=Fraction()))
        if eq.long_rate:
            modes.append(eq)
    for boxes in shapes(net, motif, eq.arm_rate, opts.beam):
        seen = set()
        for mode in modes:
            for sketch in access(net, boxes, eq.arm_rate, eq.lane_rate, 12, equipment=mode):
                if sketch.taps in seen:
                    continue
                seen.add(sketch.taps)
                plan = physical(sketch, eq, net.tech)
                if plan:
                    yield Trial(plan, (motif.members,))


def _contested(plan, unit_index, loads):
    """Flag shared feeds whose realized split can starve a parallel branch."""
    outlets = defaultdict(set)
    feeds = defaultdict(set)
    headroom = set()
    for i, (_, taps, _) in enumerate(plan.lines):
        for tap in taps:
            unit = unit_index[tap.owner]
            if tap.side == "out":
                outlets[unit].add(i)
                if loads[tap.owner] < 1:
                    headroom.add(unit)
            else:
                feeds[unit].add(i)
    count = 0
    for _, line, _ in plan.lines:
        for (side, _material), taps in streams(line).items():
            if side != "in":
                continue
            units = {unit_index[t.owner] for t in taps}
            # Separate output contracts need independent feeds. Even with one
            # shared outlet, an over-consuming unit can strand a second ingredient
            # on its neighbor's dedicated input when output machines have slack.
            split_outputs = len({frozenset(outlets[u]) for u in units}) > 1
            split_inputs = len({frozenset(feeds[u]) for u in units}) > 1
            if split_outputs or (split_inputs and units & headroom):
                count += 1
    return count


def _variants(net, motif, eq, opts, loads, stats):
    targets = {t.id for t in net.analysis.design.problem.targets}

    def compatible(trial):
        if not opts.separate_outputs:
            return True
        for _, line, _ in trial.plan.lines:
            for (side, _), taps in streams(line).items():
                if side != "out":
                    continue
                sinks = {
                    e.destination
                    for t in taps
                    for e in net.analysis.connectivity.outgoing[t.owner]
                    if e.material == t.material and e.destination in targets
                }
                if len(sinks) > 1:
                    return False
        return True

    if opts.periodic:
        by_count = defaultdict(list)
        for plan, units, grid, unit in periodic.search(net, motif, eq, opts, stats):
            index = {mid: i for i, ids in enumerate(units) for mid in ids}
            trial = Trial(
                plan,
                units,
                grid.lengths[0],
                len(grid.lengths),
                grid.mirror,
                (grid.x.pitch, grid.y.pitch),
                _contested(plan, index, loads),
                lattice=grid.describe(unit.taps),
            )
            if compatible(trial):
                by_count[len(units)].append(trial)
        for count in sorted(by_count, reverse=True):
            yield from shortlist(by_count[count], opts.variants, retain_interfaces=True)
        return
    if opts.tracks:
        by_count = defaultdict(list)
        for run in runs(net, motif, eq, opts):
            index = {mid: i for i, ids in enumerate(run.units) for mid in ids}
            trial = Trial(
                run.plan,
                run.units,
                run.columns,
                run.banks * len(run.sizes),
                (0, run.banks - 1),
                run.pitch,
                _contested(run.plan, index, loads),
                run,
            )
            if compatible(trial):
                by_count[len(run.units)].append(trial)
        for count in sorted(by_count, reverse=True):
            yield from shortlist(by_count[count], opts.variants, retain_interfaces=True)
        return

    # Keep a wider set of unit interfaces for tiling than for final output.
    units = shortlist(_units(net, motif, eq, opts), max(opts.variants, 12))
    yield from [u for u in units if compatible(u)][: opts.variants]
    occurrences = tuple(disjoint(motif))
    if not units or len(occurrences) < 2:
        return
    by_count = defaultdict(list)
    for cols, rows, mirror in patterns(len(occurrences), opts.max_copies):
        copies = occurrences[: cols * rows]
        inside, _ = net.partition(mid for ids in copies for mid in ids)
        if len(inside) != len(units[0].plan.sketch.direct) * len(copies):
            continue  # An inter-copy transfer would change the interface.
        unit_index = {mid: i for i, ids in enumerate(copies) for mid in ids}
        for unit in units:
            sk, pitch = repeat(net, motif, unit.plan.sketch, copies, cols, rows, mirror)
            plan = physical(sk, eq, net.tech)
            if not plan:
                continue
            contested = _contested(plan, unit_index, loads)
            by_count[len(copies)].append(Trial(plan, copies, cols, rows, mirror, pitch, contested))
            if contested:
                # Reserve independent feeds at the original pitch or separate
                # the facing inserters by one more tile for parallel belts.
                for extra in (0, 1):
                    if extra:
                        sk, pitch = repeat(
                            net, motif, unit.plan.sketch, copies, cols, rows, mirror, extra
                        )
                    isolated = physical(sk, eq, net.tech, isolate=unit_index)
                    if isolated:
                        by_count[len(copies)].append(
                            Trial(isolated, copies, cols, rows, mirror, pitch)
                        )
                        break
    for count in sorted(by_count, reverse=True):
        yield from shortlist(
            filter(compatible, by_count[count]), opts.variants, retain_interfaces=True
        )


def discover(design: Design, tech: Technology, options: Options | None = None) -> Catalog:
    """Produce alternatives, not a floorplan. Candidates can overlap in parent membership."""
    opts = options or Options()
    eq = opts.equipment(tech)
    net = Network(design.validate(tech), tech)
    motifs = net.motifs(opts.max_machines, opts.budget)
    operations = {p.id: operation(tech, design.problem, p) for p in design.production.processes}
    loads = {
        k: m.cycles_per_minute / operations[m.operation].capacity(tech, m.prototype, m.quality)
        for k, m in net.machines.items()
        if k in net.graph
    }
    candidates = []
    supported = set()
    stats = periodic.Stats() if opts.periodic else None
    for motif in motifs:
        composition = Counter(net.machines[mid].operation for mid in motif.members)
        for trial in _variants(net, motif, eq, opts, loads, stats):
            plan = trial.plan
            cell, ports = build(net, plan, trial.units, eq)
            if len(motif.members) == 1:
                supported.update(x[0] for x in motif.occurrences)
            area, _, belts, poles = plan.cost
            info = {
                "unit_counts": dict(composition),
                "mean_utilization": str(
                    sum(loads[mid] for mid in motif.members) / len(motif.members)
                ),
                "occurrences": motif.occurrences,
                "units": trial.units,
                "columns": trial.columns,
                "rows": trial.rows,
                "pitch": trial.pitch,
                "unit_origins": [(g.pose.x2 // 2, g.pose.y2 // 2) for g in cell.layout.groups],
                "mirror_x": bool(trial.mirror[0]),
                "mirror_y": bool(trial.mirror[1]),
                "width": plan.area.width,
                "height": plan.area.height,
                "area": area,
                "contested_inputs": trial.contested,
                "belts": belts,
                "underground_pairs": len(plan.tunnels) // 2,
                "long_inserters": len({t.arm for t in plan.sketch.taps if t.reach == 2}),
                "shared_belts": sum(len(streams(taps)) > 1 for _, taps, _ in plan.lines),
                "shared_pickups": plan.sketch.shared_pickups,
                "terminal_tiles": trial.terminal_tiles,
                "poles": poles,
                "ports": ports,
                "direct": sorted(plan.sketch.direct),
                "internal_per_minute": str(motif.internal_rate * len(trial.units)),
                "direct_inserters": sum(map(len, plan.sketch.direct.values())),
            }
            if trial.track:
                info["track"] = trial.track.describe(eq)
            if trial.lattice:
                info["periodic"] = trial.lattice
            candidates.append(Candidate(cell, info))
    fallback = dict(net.unsupported)
    for mid in sorted(net.graph.nodes - supported):
        fallback[mid] = "no routed singleton within search bounds"
    return Catalog(
        opts,
        design,
        sorted(candidates, key=lambda c: c.rank),
        fallback,
        len(motifs),
        net.truncated,
        stats,
    )
