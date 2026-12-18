"""Serialize a refined belt factory directly to a Factorio 2.x blueprint."""

from ..blueprint import encode, version_number
from ..optimization import module_bill
from .belts.audit import check_export, trace


def _entity(tech, number, e):
    proto = tech.entities[e["name"]]
    kind = proto["type"]
    entry = dict(entity_number=number, name=e["name"], position=dict(x=e["x"], y=e["y"]))
    if e["direction"]:
        entry["direction"] = e["direction"]
    if e.get("underground"):
        entry["type"] = e["underground"]
    if kind == "splitter":
        for field in ("input_priority", "output_priority"):
            if field in e:
                if e[field] not in ("left", "right"):
                    raise ValueError(f"Invalid splitter {field}")
                entry[field] = e[field]
    # Furnaces determine their process from the belt contents.
    if kind == "assembling-machine" and e.get("recipe"):
        entry.update(recipe=e["recipe"], recipe_quality="normal")
    if modules := module_bill([e]):
        inventory = {"beacon": 1, "mining-drill": 2}.get(kind, 4)
        if any(type(n) is not int or n < 1 for n in modules.values()) or sum(
            modules.values()
        ) > proto.get("module_slots", 0):
            raise ValueError(f"Invalid module load for {e['name']} at {entry['position']}")
        requests = []
        slot = 0
        for name, count in modules.items():
            stacks = [dict(inventory=inventory, stack=i) for i in range(slot, slot + count)]
            requests.append(dict(id=dict(name=name), items=dict(in_inventory=stacks)))
            slot += count
        entry["items"] = requests
    return entry


def _meter(e, belt, positions, wires):
    """Match control.lua's belt pulse counter, credit limit and feedback circuit."""
    x, y = e["counter"]
    mul, total, clamp = (positions[x + offset, y] for offset in (0.5, 1.5, 2.5))
    parts = belt, mul, total, clamp
    ids = tuple(p["entity_number"] for p in parts)
    meter_circuit(parts, ids, wires, e["item"], e["quota"], e.get("quota_scale", 1))


def meter_circuit(parts, ids, wires, item, quota, scale=1, *, inserter=False):
    """Pulse-count a belt or pickup arm at a fractional items-per-minute rate."""
    source, mul, total, clamp = parts
    b, m, t, c = ids
    # Connectors 1/2 are red/green inputs and 3/4 are red/green combinator outputs.
    wires.extend(
        (
            [b, 1, m, 1],
            [m, 3, t, 1],
            [t, 4, t, 2],
            [t, 4, b, 2],
            [t, 3, c, 1],
            [c, 3, m, 1],
        )
    )
    q = dict(type="virtual", name="signal-Q")
    material = dict(name=item)
    mode = "circuit_hand_read_mode" if inserter else "circuit_contents_read_mode"
    source["control_behavior"] = dict(
        circuit_enabled=True,
        circuit_condition=dict(first_signal=q, constant=1, comparator="<"),
        circuit_read_hand_contents=True,
        **{mode: 0},
    )
    for obj, signal, number, operation in (
        (mul, material, 3600 * scale, "*"),
        (total, q, quota, "-"),
    ):
        obj["control_behavior"] = dict(
            arithmetic_conditions=dict(
                first_signal=signal, second_constant=number, operation=operation, output_signal=q
            )
        )
    clamp["control_behavior"] = dict(
        decider_conditions=dict(
            conditions=[dict(first_signal=q, constant=-quota * 240 - 10800 * scale)],
            outputs=[dict(signal=material, copy_count_from_input=False)],
        )
    )


def export_blueprint(factory, label):
    """Keep one-based entity IDs so the compiler's pole connections remain valid."""
    trace(factory)
    tech = factory.tech
    entities = [_entity(tech, i, e) for i, e in enumerate(factory.entities, 1)]
    wires = [[a, 5, b, 5] for a, b in factory.wires]
    positions = {
        (e["x"], e["y"]): entry for e, entry in zip(factory.entities, entities, strict=True)
    }
    for e in factory.entities:
        if e.get("counter"):
            _meter(e, positions[e["x"], e["y"]], positions, wires)
    icons = [
        dict(index=i, signal=dict(name=key, type="fluid" if key in tech.fluids else "item"))
        for i, key in enumerate(list(factory.targets)[:4], 1)
    ]
    bp = dict(
        item="blueprint",
        label=label,
        icons=icons,
        entities=entities,
        version=version_number(tech.version),
    )
    if wires:
        bp["wires"] = wires
    text = encode(dict(blueprint=bp))
    check_export(dict(robots=0, entities=factory.entities), text)
    return text
