"""Typed factory boundaries and reusable, fixed-layout item modules."""

from collections import Counter
from fractions import Fraction

from ..optimization import footprint
from .belts.plan import Bank, _partition
from .belts.routes import BELT, SPLIT, belt
from .plan import Factory, requirements

INPUT_FLUIDS = ("water", "crude-oil", "petroleum-gas", "lubricant", "sulfuric-acid")


def macro_spec(f):
    """A portable module has no dependence on the original resource field."""
    if (
        len(f.targets) != 1
        or not f.inputs
        or f.raw
        or f.fluid_outputs
        or any(k in f.tech.fluids for k in f.inputs)
        or any(k in f.tech.fluids for k in f.targets)
        or any(e.get("fluid") for e in f.entities)
    ):
        return
    xs, ys = zip(*f.occupied, strict=True)
    return dict(
        left=min(xs),
        top=min(ys),
        width=max(xs) - min(xs) + 1,
        height=max(ys) - min(ys) + 1,
        inputs=f.inputs,
        outputs=f.targets,
    )


def make_macro(record, spec, placement):
    """Freeze public ports and translate all hardware including limiter references."""
    x, y = placement["x"], placement["y"]
    dx, dy = x - spec["left"], y - spec["top"]
    key = next(iter(spec["outputs"]))
    entities = []
    for old in record["entities"]:
        e = dict(old, x=old["x"] + dx, y=old["y"] + dy, macro=placement["id"])
        e.pop("inlet", None)
        e.pop("bank", None)
        if "counter" in e:
            a, b = e["counter"]
            e["counter"] = [a + dx, b + dy]
        entities.append(e)
    a, b = record["outlets"][key]
    return dict(
        placement,
        width=spec["width"],
        height=spec["height"],
        inputs=spec["inputs"],
        product=key,
        capacity=spec["outputs"][key],
        entities=entities,
        inlets={k: [u + dx, v + dy] for k, (u, v) in record["inlets"].items()},
        outlet=[a + dx, b + dy],
    )


def _box(m):
    return {
        (x, y)
        for x in range(m["x"] - 2, m["x"] + m["width"] + 3)
        for y in range(m["y"] - 1, m["y"] + m["height"] + 1)
    }


def reserve_macros(f):
    radius = f.terrain["radius"]
    for m in f.macros:
        if not (
            0 < m["width"] <= 2 * radius
            and 0 < m["height"] <= 2 * radius
            and -radius + 2 <= m["x"] <= radius - m["width"] - 3
            and -radius + 1 <= m["y"] <= radius - m["height"] - 1
        ):
            raise ValueError(f"Move the {m['product']} macro and its ports inside the survey")
        keep = _box(m)
        if not keep.isdisjoint(f.blocked):
            raise ValueError(f"The {m['product']} macro overlaps terrain or another macro")
        f.blocked.update(keep)


def compose(tech, terrain, targets, inputs, macros, progress):
    """Solve across module boundaries. Each fixed module draws at its actual load.

    Each iteration propagates all new loads up one level of the module DAG.
    Refuse recirculation rather than assume the module supplies itself.
    """
    suppliers = {m["product"]: m for m in macros}
    if len(suppliers) != len(macros):
        raise ValueError("Use one macro per supplied product")
    if set(inputs) & suppliers.keys() or (set(inputs) | suppliers.keys()) & targets.keys():
        raise ValueError("Choose different materials for inputs, macro sources and outputs")
    sources = dict.fromkeys([*inputs, *suppliers])
    demand = Counter(targets)
    receivers = {}
    for _ in range(len(macros) + 1):
        solution = requirements(
            tech,
            60,
            terrain["radius"],
            targets=dict(demand),
            inputs=sources,
            progress=None if macros else progress,
        )
        raw = solution[1]
        adjusted = Counter(targets)
        receivers = {}
        for i, m in enumerate(macros):
            key = m["product"]
            amount = raw.get(key, 0)
            if amount > m["capacity"]:
                raise ValueError(
                    f"{key} needs {float(amount):g}/min, above this macro's {m['capacity']}/min"
                )
            if not amount:
                continue
            for port, qty in m["inputs"].items():
                item = port.split("#")[0]
                need = Fraction(str(qty)) * amount / m["capacity"]
                adjusted[item] += need
                x, y = m["inlets"][port]
                receivers[f"macro/{i}/{port}"] = dict(item=item, x=x - 1, y=y, rate=str(need))
        if adjusted == demand:
            break
        demand = adjusted
    else:
        raise ValueError("Cyclic dependency between macros")
    if macros:
        solution = requirements(
            tech, 60, terrain["radius"], targets=dict(demand), inputs=sources, progress=progress
        )
    f = Factory(tech, terrain, 60, targets=targets, solution=solution)
    f.macros = macros
    f.receivers = receivers
    for name in sources:
        q = f.raw.pop(name, 0)
        if not q:
            raise ValueError(f"{name} is not consumed by this order")
        if inputs.get(name) is not None and q > Fraction(str(inputs[name])):
            raise ValueError(f"Supply at least {float(q):g} {name}/min or reduce the order")
        f.external[name] = str(q)
        if name in inputs:
            f.inputs[name] = float(q)
    for m in f.macros:
        m["rate"] = float(Fraction(f.external[m["product"]]))
    reserve_macros(f)
    return f


def partition_ports(f, key, loads, banks, capacity):
    """Split oversubscribed material imports into independent physical belts."""
    macro = next((m for m in f.macros if m["product"] == key), None)
    groups = _partition(loads, capacity, fanout=None if macro else 2)
    if macro and len(groups) > 1:
        raise ValueError(f"The {key} macro needs a wider output")
    for i, group in enumerate(groups):
        pin = key if not i else f"{key}#{i + 1}"
        source = "input/" + pin
        if macro is None:
            f.inputs[pin] = float(sum(group.values()))
        f.links[source] = dict(item=key, port=pin, consumers={k: str(q) for k, q in group.items()})
        for dst in group:
            if dst in banks:
                banks[dst].sources[key] = source


def fixed_sources(f):
    """Emit anchor and netlist records without stamping provisional hardware."""
    anchors = {}
    origins = {m["product"]: m["outlet"] for m in f.macros}
    for source, link in f.links.items():
        key = link["item"]
        loads = {k: Fraction(q) for k, q in link["consumers"].items()}
        f.banks[source] = Bank(source, key, sum(loads.values()), {}, loads, rails={key: 0})
        x, y = origins.get(key) or f.inlets[link["port"]]
        anchors[source] = [(x + 1, y, 1)]
    return anchors


def install(f):
    """Stamp fixed modules and real input belts after collector re-binding."""
    pins = fixed_sources(f)
    for m in f.macros:
        f.blocked.difference_update(_box(m))
        for e in m["entities"]:
            w, h = footprint(f.tech, e["name"], e["direction"])
            x, y = int(e["x"] - w / 2), int(e["y"] - h / 2)
            if not f.free(x, y, w, h):
                raise ValueError(f"Macro collision at {(x, y)}")
            f.occupied.update((x + i, y + j) for i in range(w) for j in range(h))
            f.entities.append(dict(e))
    f.group = "input"
    for port, (x, y) in f.inlets.items():
        key = port.split("#")[0]
        if key not in f.tech.fluids:
            f.place(BELT, x, y, 1, item=key, inlet=True)
        # Keep the arrival side free for the upstream belt or pipe.
        f.blocked.add((x - 1, y))
    for source, starts in pins.items():
        b = f.banks[source]
        if len(b.consumers) == 1:
            continue
        x, y, _ = starts[0]
        taps = []
        for _ in range(len(b.consumers) - 1):
            side = next((d for d in (1, -1) if f.free(x, min(y, y + d), 2, 2)), None)
            if side is None:
                raise ValueError(f"No room for a splitter east of the {b.key} port")
            f.place(SPLIT, x, y + (side == 1), 1, item=b.key)
            taps.append((x + 1, y + side, 1))
            x += 1
            if len(taps) < len(b.consumers) - 1:
                belt(f, x, y, 1, b.key)
                x += 1
        pins[source] = [*taps, (x, y, 1)]
    return pins
