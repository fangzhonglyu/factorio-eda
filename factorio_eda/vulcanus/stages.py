"""Vulcanus passes for the shared Studio stage runner and checkpoint store."""

from collections import Counter, defaultdict
from math import floor
from types import SimpleNamespace

from ..equipment import ASSEMBLERS, fixed_equipment
from ..nauvis.area import regions
from ..nauvis.belts import audit
from ..nauvis.belts.generation import geometry
from ..nauvis.plan import Factory
from ..nauvis.policy import normalize
from ..optimization import module_bill
from . import belts, layout
from .extraction import extraction
from .plan import plan
from .refinement import refine
from .survey import _find_site


def terrain(data):
    """Normalize the game's compressed masks to Studio map geometry."""
    if not data.get("blank") and data.get("surface") != "vulcanus":
        raise ValueError("Load a Vulcanus map or start with a blank map")
    r = data.get("radius")
    if type(r) is not int or not 16 <= r <= 1024:
        raise ValueError("Invalid map radius")
    obstacles = data.get("obstacles")
    if data.get("blank"):
        if (obstacles and any(obstacles.values())) or any(
            data.get(k) for k in ("water", "cliffs", "nests")
        ):
            raise ValueError("A blank map cannot have terrain obstacles")
        obstacles = dict(lava=[], cliffs=[], territory=[])
    if not isinstance(obstacles, dict):
        raise ValueError("Missing Vulcanus terrain masks")
    for name in ("lava", "cliffs", "territory"):
        rows = obstacles.get(name)
        if not isinstance(rows, list):
            raise ValueError(f"Missing {name} mask")
        area = 0
        for row in rows:
            if not isinstance(row, list) or len(row) != 3 or any(type(v) is not int for v in row):
                raise ValueError(f"Invalid {name} coordinates")
            x, y, n = row
            area += n
            if not (-r <= x < x + n <= r and -r <= y < r and area <= 4 * r * r):
                raise ValueError(f"Invalid {name} mask")
    return dict(
        data,
        surface="vulcanus",
        peaceful=True,
        obstacles=obstacles,
        water=[[x + i, y] for x, y, n in obstacles["lava"] for i in range(n)],
        cliffs=[[x, y, x + n, y + 1] for x, y, n in obstacles["cliffs"]],
        nests=[],
    )


def order(tech, options, *, synthesis=None):
    if options.get("macros"):
        raise ValueError("Nauvis modules cannot be placed on Vulcanus")
    inputs = options.get("inputs", {})
    if not isinstance(inputs, dict) or any(q is not None for q in inputs.values()):
        raise ValueError("Select cargo pad imports by item. Shipment rates follow demand.")
    return plan(tech, options.get("targets"), list(inputs), synthesis=synthesis)


def planning(tech, options, send=None, *, synthesis=None):
    """Publish the same input/output graph and row rates as the other planet."""
    record = order(tech, options, synthesis=synthesis)
    recipes, rows = [], []
    for step in record["steps"]:
        key = next(iter(step["outputs"]))
        recipe = dict(key=key, rate=step["outputs"][key], machines=step["count"], **step)
        row = dict(id=key, coupled=None, **recipe)
        recipes.append(recipe)
        rows.append(row)
        if send:
            send("recipe", recipe)
            send("row", row)
    if send:
        send("demand", record["local"])
    return dict(
        targets=record["targets"],
        recipes=recipes,
        rows=rows,
        inputs=record["imports"],
        demand=record["local"],
        availableImports=record["availableImports"],
        byproducts=record["surplus"],
        surplus=record["surplus"],
        macros=[],
        macroOutputs={},
        macroShortfalls={},
    ), record


def _synthesis(tech, record, transport, send):
    send("stage", "Mapping recipes to Vulcanus machines and sizing production rows")
    record["transport"] = transport
    buildings, modules = Counter(), Counter()
    cells, recipes = [], []
    for step in record["steps"]:
        name, recipe, n = step["machine"], step["recipe"], step["count"]
        buildings[name] += n
        # Use the same machine orientation and inserter sockets as the row emitter.
        sample = Factory(
            tech,
            dict(radius=1024, water=[], cliffs=[], nests=[], resources={}),
            1,
            targets=record["targets"],
            solution=({}, {}, {}, {}),
        )
        if transport == "belts":
            packed, _ = belts._pack(tech, [step], 120, 2)
            belts._cells(sample, packed, defaultdict(list))
        else:
            for i in range(n):
                sample.place(
                    name,
                    i * 6,
                    0,
                    2 if name in ("chemical-plant", *ASSEMBLERS) else 0,
                    recipe=recipe,
                    **fixed_equipment(step),
                )
        load = module_bill(sample.entities)
        modules.update(load)
        view = [list(e) for e in geometry(tech, sample.entities)]
        left = min(x - w / 2 for _, x, y, w, h, *_ in view)
        top = min(y - h / 2 for _, x, y, w, h, *_ in view)
        for e in view:
            e[1] -= left
            e[2] -= top
        cell = dict(
            id=recipe,
            recipe=recipe,
            machine=name,
            machines=n,
            kind="row",
            entities=view,
            buildings={name: n},
            modules=dict(load),
            coupled=None,
            width=int(max(e[1] + e[3] / 2 for e in view)),
            height=int(max(e[2] + e[4] / 2 for e in view)),
            inputs=step["inputs"],
            outputs=step["outputs"],
            rate=next(iter(step["outputs"].values())),
        )
        ingredient = tech.recipes[recipe]["ingredients"][0]
        crafts = step["inputs"][ingredient["name"]] / ingredient["amount"]
        assignment = dict(
            recipe=recipe,
            building=name,
            count=n,
            beacons=0,
            modules=dict(load),
            crafts=crafts,
            loadout=step.get("loadout"),
            custom=step.get("fixed_equipment", False),
        )
        cells.append(cell)
        recipes.append(assignment)
        send("cell", cell)
        send("synthesized", assignment)
    return dict(
        cells=cells,
        recipes=recipes,
        buildings=dict(buildings),
        modules=dict(modules),
        technologies=[],
        inputs=record["imports"],
        transport=transport,
    )


def _pins(ports, offset):
    result = {}
    for p in ports:
        key = p["name"]
        suffix = 2
        while key in result:
            key = f"{p['name']}#{suffix}"
            suffix += 1
        result[key] = [floor(p[k]) + offset[k] for k in "xy"]
    return result


def _floorplan(tech, record, terrain, center, send):
    send("substage", dict(id="bounds", state="running"))
    send("stage", "Packing rows with room for shared fluid lines and belt crossings")
    # Routing feasibility determines the envelope. Reserve the successful candidate
    # before fixing any pin or site, and reuse it across all subsequent passes.
    record.update(layout.implement(tech, record, transport=record["transport"]))
    if terrain.get("blank") and center is None:
        center = [0, 0]
    offset, danger = _find_site(record, terrain, center)
    if not offset:
        if center is not None:
            raise ValueError(
                "The factory would cross lava, cliffs or the map boundary at this center. Move it or clear the center for automatic placement."
            )
        raise ValueError(
            "No clear Vulcanus site fits this layout. Try another seed or a blank map."
        )
    b = record["bounds"].copy()
    for axis in "xy":
        b[axis] += offset[axis]
    result = dict(
        bounds=b,
        interfaceBounds=b,
        width=b["width"],
        height=b["height"],
        center=[b["x"] + b["width"] // 2, b["y"] + b["height"] // 2],
        offset=offset,
        territoryOverlap=danger,
        patches=[],
        snap=True,
    )
    send("window", result.copy())
    send("substage", dict(id="bounds", state="complete"))
    send("substage", dict(id="discovery", state="running"))
    send("stage", "Sizing drills, sulfuric acid wells and lava pumps")
    result["extraction"] = extraction(
        tech, record["local"], transport=record["transport"], terrain=terrain, bounds=b
    )
    send("extraction", result.copy())
    send("substage", dict(id="discovery", state="complete"))
    send("substage", dict(id="pins", state="running"))
    send("stage", "Binding the factory interface to physical belts and pipes")
    for kind, field, target in (("input", "supplies", "inputPins"), ("output", "outputs", "pins")):
        result[target] = _pins(
            record[field] + [p for p in record["ports"] if p["kind"] == kind], offset
        )
    send("window", result)
    send("substage", dict(id="pins", state="complete"))
    record["floorplan"] = result
    return result


def _place(record):
    offset = record["floorplan"]["offset"]
    for key in ("entities", "ports", "supplies", "outputs"):
        for entity in record[key]:
            for axis in "xy":
                entity[axis] += offset[axis]
    record["bounds"] = record["floorplan"]["bounds"]


def _audit_belts(tech, record):
    sources = {(p["x"], p["y"]): p["name"] for p in record["supplies"]}
    entities = []
    for e in record["entities"]:
        material = sources.get((e["x"], e["y"]))
        if material is not None and e.get("item") != material:
            raise ValueError(f"Missing {material} inlet belt")
        entities.append(dict(e, inlet=True) if material else e)
    sinks = [dict(name=p["name"], x=floor(p["x"]), y=floor(p["y"])) for p in record["outputs"]]
    return audit.trace(SimpleNamespace(tech=tech, entities=entities, sinks=sinks))


def _wires(record):
    entities = record["entities"]
    positions = [(e["x"], e["y"]) for e in entities]
    grid = defaultdict(set)
    lines = []
    for a, src, b, dst in record["wires"]:
        if src == dst == 5:
            grid[a].add(b)
            grid[b].add(a)
            lines.append([*positions[a - 1], *positions[b - 1]])
    poles = {
        i for i, e in enumerate(entities, 1) if e["name"] in ("medium-electric-pole", "substation")
    }
    pending = list(poles)[:1]
    while pending:
        pole = pending.pop()
        if pole in poles:
            poles.remove(pole)
            pending.extend(grid[pole])
    if poles:
        raise ValueError("Disconnected Vulcanus power network")
    return lines


def _physical(tech, record, stage, seed, send):
    if stage == "placement":
        send("stage", "Placing production rows and binding cargo pad unloaders")
        _place(record)
    elif stage == "routing":
        send("stage", "Tracing materials through inserters, belts and underground crossings")
        if record["transport"] == "belts":
            record["audit"] = _audit_belts(tech, record)
    else:
        send("stage", "Connecting power and checking the final blueprint footprint")
    wires = _wires(record) if stage == "refinement" else []
    groups = defaultdict(list)
    visible = []
    for e in record["entities"]:
        name = e["name"]
        if name in ("medium-electric-pole", "substation", "solar-panel", "accumulator"):
            if stage != "refinement":
                continue
            key = ("power", None)
        elif "belt" in name or name.startswith("pipe"):
            if stage == "placement":
                continue
            key = ("pipes", None) if name.startswith("pipe") else ("route", e.get("item"))
        else:
            key = ("block", e.get("recipe") or e.get("group") or name)
        groups[key].append(e)
        visible.append(e)
    events = []
    for kind in ("block", "route", "pipes", "power"):
        for (category, key), parts in groups.items():
            if category != kind:
                continue
            event = dict(kind=kind, add=geometry(tech, parts))
            if kind == "block":
                event.update(
                    key=key, machines=sum("recipe" in e for e in parts), coupled=None, pair=[]
                )
            if kind == "route":
                event.update(item=key)
            events.append(event)
    sinks = [
        dict(name=k, x=x, y=y, **({"kind": "fluid"} if k in tech.fluids else {}))
        for k, (x, y) in record["floorplan"]["pins"].items()
    ]
    trace = dict(
        events=events,
        sinks=sinks,
        demand=record["local"],
        wires=wires,
        collectors=[],
        resources=[],
        annealing=[],
        nets=[],
        keys=[],
        rows=[],
        anchors={},
        edges=[],
        iterations=0,
    )
    boxes = regions(tech, visible, core_bounds=record["floorplan"]["bounds"])
    counts = Counter(e["name"] for e in visible)
    area = boxes["core"]["area"]
    stats = dict(
        entities=len(visible),
        blocks=sum(e["kind"] == "block" for e in events),
        nets=sum(e["kind"] == "route" for e in events),
        belts=sum(n for k, n in counts.items() if "belt" in k),
        beacons=0,
        drills=0,
        tunnels=sum(e.get("underground") == "input" for e in visible),
        area=area,
        score=area,
        cost=None,
        poles=counts["medium-electric-pole"] + counts["substation"],
        pipes=counts["pipe"] + counts["pipe-to-ground"],
    )
    return dict(
        seed=seed,
        trace=trace,
        regions=boxes,
        stats=stats,
        extraction=record["floorplan"],
        trials=[],
        repairs=[],
        bill=dict(counts),
        routing=record.get("audit", {}),
        power=record.get("power") if stage == "refinement" else None,
        refinement=record.get("refinement"),
        cleanup=record.get("cleanup"),
        finished=True,
        **{k: record[k] for k in ("bounds", "sizes", "ports", "supplies", "outputs", "transport")},
    )


def advance(tech, terrain, settings, stage, record, send):
    if stage == "planning":
        return planning(tech, settings[stage], send)
    if stage == "synthesis":
        policy = normalize(settings[stage])
        flow, record = planning(tech, settings["planning"], synthesis=policy)
        result = _synthesis(tech, record, settings[stage]["transport"], send)
        result.update(policy=policy, flow=flow)
    elif stage == "floorplan":
        center = settings["floorplan"].get("center", settings["planning"].get("center"))
        result = _floorplan(tech, record, terrain, center, send)
    else:
        if stage == "refinement":
            record = refine(tech, record, terrain, settings[stage], send)
            if record["transport"] == "belts":
                record["audit"] = _audit_belts(tech, record)
        result = _physical(tech, record, stage, terrain["seed"], send)
    return result, record


def blueprint(tech, record):
    encoded = layout._encode(tech, record)
    if record["transport"] == "belts":
        audit.check_export(dict(entities=record["entities"], robots=0), encoded)
    return encoded
