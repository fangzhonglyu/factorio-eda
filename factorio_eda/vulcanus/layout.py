"""Produce an importable belt factory on clear Vulcanus land."""

from collections import Counter
from math import ceil, sqrt

from ..blueprint import encode, version_number
from ..equipment import ASSEMBLERS, fixed_equipment
from ..nauvis.blueprint import _entity
from ..optimization import footprint
from .pipes import ROW_PITCH, route
from .plan import plan

# Every fourth column contains two roboports. Their orange zones overlap
# horizontally and vertically, including for a partly populated final group.
COLUMNS = [12 * i for i in range(16) if i % 4 != 1]


def _rows(tech, steps):
    machines = [s for s in steps for _ in range(s["count"])]
    # Try to keep the blueprint compact and the number of header lanes small.
    width = min(len(COLUMNS), ceil(sqrt(len(machines) * ROW_PITCH / 16)))
    for limit in range(width, len(COLUMNS) + 1):
        rows, row = [], []
        incoming, outgoing = set(), set()
        for step in machines:
            ins = tech.fluids.keys() & step["inputs"].keys()
            outs = tech.fluids.keys() & step["outputs"].keys()
            if len(row) == limit or len(incoming | ins) > 5 or len(outgoing | outs) > 5:
                rows.append(row)
                row, incoming, outgoing = [], set(), set()
            row.append(step)
            incoming.update(ins)
            outgoing.update(outs)
        rows.append(row)
        if len(rows) <= 10:
            return rows
    raise ValueError(
        "The fluid headers would exceed pipeline reach. Import more intermediates or reduce the rates."
    )


def _requests(items):
    filters = [
        dict(index=i, type="item", name=k, quality="normal", comparator="=", count=n)
        for i, (k, n) in enumerate(items.items(), 1)
    ]
    return dict(sections=[dict(index=1, filters=filters)])


def _robots(tech, result):
    entities, machines, wires, supplies, outputs = [], [], [], [], []
    occupied = set()
    consumed = {name for step in result["steps"] for name in step["inputs"]}

    def add(name, x, y, direction=0, **fields):
        w, h = footprint(tech, name, direction)
        x0, y0 = x - w / 2, y - h / 2
        tiles = {(int(x0) + i, int(y0) + j) for i in range(w) for j in range(h)}
        if x0 != int(x0) or y0 != int(y0) or occupied & tiles:
            raise ValueError(f"Invalid {name} placement at ({x}, {y})")
        occupied.update(tiles)
        entity = dict(name=name, x=x, y=y, direction=direction, **fields)
        entities.append(entity)
        return len(entities)

    def cell(step, x, y):
        name, recipe = step["machine"], step["recipe"]
        direction = 8 if name in ("chemical-plant", *ASSEMBLERS) else 0
        add(name, x, y, direction, recipe=recipe, **fixed_equipment(step))
        machines.append(entities[-1])
        radius = footprint(tech, name, direction)[0] // 2
        parts = {
            p["name"]: p["amount"]
            for p in tech.recipes[recipe]["ingredients"]
            if p["type"] == "item"
        }
        if parts:
            # Keep enough for a batch even when the machine is mostly idle.
            requests = {
                k: max(amount, ceil(step["inputs"][k] / step["count"] / 3))
                for k, amount in parts.items()
            }
            add("requester-chest", x - radius - 2, y, 0, request_filters=_requests(requests))
            add("bulk-inserter", x - radius - 1, y, 12)
        for k in step["outputs"]:
            if k in tech.fluids:
                continue
            arm = add("bulk-inserter", x + radius + 1, y, 12)
            outlet = dict(name=k, x=x + radius + 2, y=y)
            final = k in result["targets"] or k in result["surplus"]
            # Keep a small shared buffer when the order both consumes and
            # exports this material. An unlimited provider can starve siblings.
            limit = 1 if k in result["targets"] and k in consumed else (None if final else 2)
            chest = add(
                "passive-provider-chest",
                outlet["x"],
                y,
                material=k,
                **({"bar": limit} if limit else {}),
            )
            if not final and step["utilization"] < 0.5 and len(step["outputs"]) == 1:
                # A fast casting line can consume all molten metal filling
                # several stacks of a slow intermediate before steel gets any.
                # Keep 20 seconds of output plus the machine's own inventory.
                threshold = max(1, ceil(step["outputs"][k] / step["count"] / 3))
                entities[arm - 1]["control_behavior"] = dict(
                    circuit_enabled=True,
                    circuit_condition=dict(
                        first_signal=dict(name=k), constant=threshold, comparator="<"
                    ),
                )
                wires.append([arm, 1, chest, 1])
            if final:
                outputs.append(outlet)

    rows = _rows(tech, result["steps"])
    right = max(COLUMNS[len(row) - 1] for row in rows)
    # For a partial group its roboport column can extend past the machines.
    groups = right // 48 + 1
    east = max(right + 6, (groups - 1) * 48 + 18)
    previous = None
    for j, row in enumerate(rows):
        y = j * ROW_PITCH
        for x, step in zip(COLUMNS, row, strict=False):
            cell(step, x + 0.5, y + 0.5)
        for group in range(groups):
            for x in (10, 14):
                add("roboport", group * 48 + x, y)
        # The provider on a full final column lies up to two tiles beyond
        # the orange logistics area. Continue the network on that row.
        full_row = COLUMNS[len(row) - 1] == right and right % 48 == 36
        if full_row or (j == 0 and result["imports"]):
            add("roboport", east + 4, y)
        last = None
        for x in range(6, east + 1, 12):
            pole = add("substation", x, y)
            if last:
                wires.append([last, 5, pole, 5])
            last = pole
        if previous:
            bridge = add("substation", east, y - ROW_PITCH // 2)
            wires.extend([[previous, 5, bridge, 5], [bridge, 5, last, 5]])
        previous = last
    for i, material in enumerate(k for k in result["local"] if k in tech.items):
        x, y = 9.5 + 2 * i, 2.5
        supplies.append(dict(name=material, x=x, y=y))
        add("passive-provider-chest", x, y, material=material)
    if result["imports"]:
        # One passive provider for all shipments, inside the same orange zone.
        add("cargo-landing-pad", east + 12, 0)
    feeds = {k: v for k, v in result["local"].items() if k in tech.fluids}
    drains = {k: v for k, v in result["targets"].items() if k in tech.fluids}
    pipes, ports = route(tech, machines, feeds, drains)
    for p in pipes:
        add(**p)
    finish(tech, result, occupied, entities, wires, ports, supplies, outputs)


def finish(tech, result, occupied, entities, wires, ports, supplies, outputs):
    xs, ys = zip(*occupied, strict=True)
    result.update(
        entities=entities,
        wires=wires,
        ports=ports,
        supplies=supplies,
        outputs=outputs,
        bounds=dict(
            x=min(xs), y=min(ys), width=max(xs) - min(xs) + 1, height=max(ys) - min(ys) + 1
        ),
        bill=dict(sorted(Counter(e["name"] for e in entities).items())),
        sizes={k: footprint(tech, k, 0) for k in sorted({e["name"] for e in entities})},
    )


def _encode(tech, result):
    entries = []
    for i, e in enumerate(result["entities"], 1):
        row = _entity(tech, i, e)
        for k in ("bar", "request_filters", "control_behavior", "use_filters", "filters"):
            if k in e:
                row[k] = e[k]
        entries.append(row)
    icons = [
        dict(index=i, signal=dict(type="fluid" if k in tech.fluids else "item", name=k))
        for i, k in enumerate(list(result["targets"])[:4], 1)
    ]
    return encode(
        dict(
            blueprint=dict(
                item="blueprint",
                label="Vulcanus · " + ", ".join(result["targets"]),
                entities=entries,
                wires=result["wires"],
                icons=icons,
                version=version_number(tech.version),
            )
        )
    )


def implement(tech, result, *, transport="belts"):
    """Lay out a synthesized Vulcanus production order on clear land."""
    result = dict(result)
    result.update(version=tech.version, surface="vulcanus")
    result["transport"] = transport
    if transport == "belts":
        from .belts import build

        build(tech, result)
    elif transport == "robots":
        _robots(tech, result)
    else:
        raise ValueError("Choose belts or robots for transport")
    return result


def compile_factory(tech, targets, imports=(), *, transport="belts"):
    """Plan and build the same production order, without using the Nauvis map."""
    result = implement(tech, plan(tech, targets, imports), transport=transport)
    result["blueprint"] = _encode(tech, result)
    return result
