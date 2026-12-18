"""Run the common physical refinement passes on a placed Vulcanus factory."""

from collections import defaultdict
from math import floor

from ..coverage import Coverage
from ..equipment import ASSEMBLERS, choices
from ..nauvis.belts import connections, trim
from ..nauvis.belts.mosaic import _commit_paths, _strip_paths
from ..nauvis.belts.path import Net
from ..nauvis.belts.plan import MARGIN
from ..nauvis.belts.power import POLE, electric_load, power
from ..nauvis.plan import Factory
from ..optimization import footprint
from .layout import finish


def _tile(e):
    return floor(e["x"]), floor(e["y"])


def _board(tech, record, terrain):
    # The Vulcanus masks already include the full cliff collision footprint.
    # Lava interrupts tunnels as well. Mask all routing layers just as
    # for pre-existing buildings and unexplored map tiles.
    blocked = list(terrain.get("buildings", ()))
    blocked.extend((x, y, n, 1) for x, y, n in terrain["obstacles"]["lava"])
    f = Factory(
        tech,
        dict(terrain, cliffs=[], water=[], resources={}, buildings=blocked),
        1,
        targets=record["targets"],
        solution=({}, {}, {}, {}),
    )
    for left, y, n in terrain["obstacles"]["cliffs"]:
        f.blocked.update((x, y) for x in range(left, left + n))
    f.entities = [dict(e) for e in record["entities"]]
    for e in f.entities:
        w, h = footprint(tech, e["name"], e["direction"])
        x, y = int(e["x"] - w / 2), int(e["y"] - h / 2)
        f.occupied.update((x + i, y + j) for i in range(w) for j in range(h))
    f.outlets = {p["name"]: _tile(p) for p in record["outputs"]}
    f.inlets = {p["name"]: _tile(p) for p in record["supplies"]}
    f.sinks = [dict(name=k, x=x, y=y) for k, (x, y) in f.outlets.items()]
    if record["transport"] == "belts":
        for e in f.entities:
            if _tile(e) in f.inlets.values():
                e["inlet"] = True
        for x, y in (*f.inlets.values(), *f.outlets.values()):
            f.blocked.update((x + i, y) for i in range(1, 4))
    for port in record["ports"]:
        x, y = _tile(port)
        (f.inlets if port["kind"] == "input" else f.outlets)[port["name"]] = x, y
        f.blocked.update((x - i, y) for i in range(1, 4))
    f.extraction = record["floorplan"]
    f.refinement = connections.report()
    return f


def _paths(f, lengths):
    # Meters and poles follow the last routed belt. Keep their sites reserved.
    fixed = (POLE, "arithmetic-combinator", "decider-combinator")
    controls = [e for e in f.entities if e["name"] in fixed]
    f.entities = [e for e in f.entities if e["name"] not in fixed]
    f.connections = []
    i = len(f.entities) - sum(lengths)
    for n in lengths:
        path = tuple(
            (*_tile(e), e["direction"] // 4, e.get("underground")) for e in f.entities[i : i + n]
        )
        net = Net(
            f.entities[i]["item"],
            path[0][:3],
            path[-1][:3],
            tunnel_start=bool(path[0][3]),
            tunnel_end=bool(path[-1][3]),
        )
        f.connections.append((net, path))
        i += n
    return controls


def _polish(f, record, cleanup, aesthetic, send):
    stats = f.refinement
    belts = record["transport"] == "belts"
    controls = _paths(f, record.get("routeLengths", ())) if belts else []
    if cleanup:
        send("stage", "Removing unused belts and pipes and shortening routed connections")
        if belts:
            stats["beltsRemoved"] = len(trim.trim_cells(f))
        stats["pipesRemoved"] = len(connections.prune_pipes(f))
    nets, paths = _strip_paths(f) if belts else ([], [])
    if cleanup and paths:
        before = sum(map(len, paths))
        paths = trim.clean_routes(f, nets, paths)
        stats["beltsRemoved"] += max(0, before - sum(map(len, paths)))
    stats["removed"] = stats["beltsRemoved"] + stats["pipesRemoved"]
    if aesthetic:
        send("stage", "Aligning belts and pipes without increasing length or turns")
        aligned = trim.align_routes(f, nets, paths)
        stats["beltsAligned"] = sum(a != b for a, b in zip(paths, aligned, strict=True))
        stats["turnsSaved"] = sum(map(trim.turns, paths)) - sum(map(trim.turns, aligned))
        paths = aligned
        moved, saved = connections.align_pipes(f, paths)
        stats["pipesAligned"] = moved
        stats["aligned"] = stats["beltsAligned"] + moved
        stats["turnsSaved"] += saved
    _commit_paths(f, nets, paths)
    f.entities.extend(controls)
    return list(map(len, paths))


def _downgrade(f, steps):
    """Keep every machine footprint, recipe, fluid socket and throughput margin."""
    by_recipe = defaultdict(list)
    for e in f.entities:
        if "recipe" in e:
            by_recipe[e["recipe"]].append(e)
    for step in steps:
        name, recipe = step["machine"], step["recipe"]
        row = by_recipe[recipe]
        if name not in ASSEMBLERS or any(e.get("fixed_equipment") for e in row):
            continue
        options = choices(f.tech, recipe, name, "vulcanus")
        needs_pipe = any(k in f.tech.fluids for k in step["inputs"] | step["outputs"])
        before = f.tech.entities[name]
        required = step["utilization"] * before["crafting_speed"]
        for candidate in ASSEMBLERS[: ASSEMBLERS.index(name)]:
            if candidate not in options:
                continue
            after = f.tech.entities[candidate]
            if after["crafting_speed"] < MARGIN * required:
                continue
            if needs_pipe and after.get("fluid_boxes") != before.get("fluid_boxes"):
                continue
            for e in row:
                e["name"] = candidate
            step.update(machine=candidate, utilization=required / after["crafting_speed"])
            f.refinement["downgraded"] += len(row)
            f.refinement["downgrades"].append(
                dict(
                    recipe=recipe,
                    count=len(row),
                    before=dict(machine=name, modules={}),
                    after=dict(machine=candidate, modules={}),
                )
            )
            break


def refine(tech, record, terrain, options, send):
    """Keep the routing checkpoint intact until all late physical edits succeed."""
    f = _board(tech, record, terrain)
    original = list(f.entities)
    result = dict(record, steps=[dict(s) for s in record["steps"]])
    cleanup = options.get("cleanup", True)
    aesthetic = options.get("aesthetic", False)
    generation = options.get("generation", False)
    if cleanup or aesthetic:
        # Restrict polishing to the accepted floorplan. Restore the real
        # map before searching for space for a solar field.
        coverage = f.coverage
        b = f.extraction["bounds"]
        x, y, w, h = (b[k] for k in ("x", "y", "width", "height"))
        r = terrain["radius"]
        perimeter = [
            (-r, -r, r + x, 2 * r),
            (x + w, -r, r - x - w, 2 * r),
            (x, -r, w, r + y),
            (x, y + h, w, r - y - h),
        ]
        f.coverage = Coverage(dict(f.terrain, buildings=f.terrain["buildings"] + perimeter))
        result["routeLengths"] = _polish(f, record, cleanup, aesthetic, send)
        f.coverage = coverage
    if options.get("downgrade"):
        send("stage", "Checking assembler tiers against planned Vulcanus rates")
        _downgrade(f, result["steps"])
    if generation:
        # Replace the optional robot grid with the common medium pole grid.
        # Existing belt poles retain their reserved, collision-free sites.
        for e in f.entities:
            if e["name"] == "substation":
                x, y = _tile(e)
                f.occupied.difference_update((x + i, y + j) for i in (-1, 0) for j in (-1, 0))
        f.entities = [e for e in f.entities if e["name"] != "substation"]
        report = power(f, generation=True, progress=send)
    else:
        report = dict(
            poles=sum(e["name"] in (POLE, "substation") for e in f.entities),
            panels=0,
            accumulators=0,
            loadKW=round(electric_load(f), 2),
            averageKW=0,
            peakKW=0,
            storageMJ=0,
        )
    # Circuit endpoints are fixed arms, chests and cell belts. Re-index
    # these after inserting or removing entities earlier in the blueprint.
    ids = {id(e): i for i, e in enumerate(f.entities, 1)}
    wires = [
        [ids[id(original[a - 1])], src, ids[id(original[b - 1])], dst]
        for a, src, b, dst in record["wires"]
        if not (generation and src == dst == 5)
    ]
    wires.extend([a, 5, b, 5] for a, b in f.wires)
    f.refinement["power"] = report
    result.update(refinement=f.refinement, power=report, cleanup=getattr(f, "cleanup", None))
    finish(
        tech,
        result,
        f.occupied,
        f.entities,
        wires,
        record["ports"],
        record["supplies"],
        record["outputs"],
    )
    send("refinement_stats", f.refinement)
    return result
