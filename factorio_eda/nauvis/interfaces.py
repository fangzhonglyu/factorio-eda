"""Typed factory boundaries and reusable, fixed-layout item modules."""

from collections import Counter
from fractions import Fraction
from graphlib import CycleError, TopologicalSorter

from ..optimization import footprint
from .belts.plan import Bank, _partition
from .belts.routes import BELT, SPLIT, UG, belt
from .plan import Factory, requirements

INPUT_FLUIDS = ("water", "crude-oil", "petroleum-gas", "lubricant", "sulfuric-acid")


def macro_spec(f):
    """A portable module has no dependence on the original resource field."""
    if (
        not f.inputs
        or f.raw
        or f.fluid_outputs
        or any(k in f.tech.fluids for k in f.targets)
        or set(f.inlets) != set(f.inputs)
        or set(f.outlets) != set(f.targets)
    ):
        return
    xs, ys = zip(*f.occupied, strict=True)
    left, top = min(xs), min(ys)
    return dict(
        left=left,
        top=top,
        width=max(xs) - left + 1,
        height=max(ys) - top + 1,
        inputs=f.inputs,
        outputs=f.targets,
        inlets={k: [x - left, y - top] for k, (x, y) in f.inlets.items()},
        outlets={k: [x - left, y - top] for k, (x, y) in f.outlets.items()},
    )


def _forwarded_outputs(record, selected):
    """Reopen direct exports that doubled back into a nested module's footprint.

    A child can sit east of the parent's public pin. Extending the old return
    run can be impossible when a pipe or another belt hugs the pin. Reuse the
    child's own eastbound outlet and drop only its dedicated run to the sink.
    """
    origins = {
        key: tuple(point)
        for child in record.get("macros", [])
        for key, point in child.get("outlets", {}).items()
        if key in child.get("outputs", {})
    }
    if not origins:
        return {}, set()
    belts = {
        (int(e["x"] - 0.5), int(e["y"] - 0.5)): e["item"]
        for e in record["entities"]
        if e["name"] in (BELT, UG) and not (e.get("macro") or e.get("counter") or e.get("inlet"))
    }
    outlets, remove = {}, set()
    for row, path in zip(record.get("nets", []), record.get("paths", []), strict=True):
        net = row["net"]
        item = net["item"]
        if item not in selected or item not in origins or row["branch"][1] != "sink":
            continue
        x, y = origins[item]
        if (
            x <= record["outlets"][item][0]
            or tuple(net["start"]) != (x + 1, y, 1)
            or tuple(net["end"][:2]) != tuple(record["outlets"][item])
        ):
            continue
        points = {tuple(p[:2]) for p in path}
        if points and all(belts.get(p) == item for p in points):
            outlets[item] = x, y
            remove.update(points)
    return outlets, remove


def make_macro(record, spec, placement):
    """Freeze public ports and translate all hardware including limiter references."""
    x, y = placement["x"], placement["y"]
    dx, dy = x - spec["left"], y - spec["top"]
    selected = placement.get("outputs", list(spec["outputs"]))
    if (
        not isinstance(selected, list)
        or not selected
        or any(not isinstance(k, str) or k not in spec["outputs"] for k in selected)
        or len(set(selected)) != len(selected)
    ):
        raise ValueError("Choose one or more distinct item outputs of the saved module")
    key = selected[0]
    forwarded, remove = _forwarded_outputs(record, selected)
    entities = []
    for old in record["entities"]:
        if old["name"] in (BELT, UG) and (old["x"] - 0.5, old["y"] - 0.5) in remove:
            continue
        e = dict(old, x=old["x"] + dx, y=old["y"] + dy, macro=placement["id"])
        if e.pop("inlet", None):
            e["macro_inlet"] = True
        e.pop("bank", None)
        if "counter" in e:
            a, b = e["counter"]
            e["counter"] = [a + dx, b + dy]
        entities.append(e)
    outlets = {k: [a + dx, b + dy] for k, (a, b) in (record["outlets"] | forwarded).items()}
    return dict(
        id=placement["id"],
        x=x,
        y=y,
        width=spec["width"],
        height=spec["height"],
        inputs=spec["inputs"],
        outputs={k: spec["outputs"][k] for k in selected},
        product=key,
        capacity=spec["outputs"][key],
        entities=entities,
        inlets={k: [u + dx, v + dy] for k, (u, v) in record["inlets"].items()},
        outlet=outlets[key],
        outlets=outlets,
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
            raise ValueError(f"Move the {m['product']} macro and its ports inside the map")
        if getattr(f, "coverage", None):
            f.coverage.require(f"The {m['product']} macro", m["x"], m["y"], m["width"], m["height"])
        keep = _box(m)
        if not keep.isdisjoint(f.blocked):
            raise ValueError(f"The {m['product']} macro overlaps terrain or another macro")
        f.blocked.update(keep)


def _rate(q):
    """Recover recipe fractions from the numeric ports of a saved module."""
    return Fraction(str(q)).limit_denominator(10**9)


def _numeric(q):
    return int(q) if q.denominator == 1 else float(q)


def public_targets(requested, surplus):
    """Coalesce the requested amount and surplus onto a single public pin."""
    return {**requested, **{k: requested.get(k, 0) + q for k, q in surplus.items()}}


def _module_loads(tech, region, targets, inputs, macros, sources):
    """Run fixed modules at capacity, respecting explicit upstream supply limits."""

    def imports(load):
        if load.keys() <= sources.keys():
            return load
        return requirements(tech, 60, region, targets=dict(load), inputs=sources)[1]

    owners = {key: i for i, m in enumerate(macros) for key in m["outputs"]}
    loads = []
    dependencies = {}
    for i, m in enumerate(macros):
        load = Counter()
        for port, amount in m["inputs"].items():
            load[port.split("#")[0]] += _rate(amount)
        raw = imports(load)
        # A previously supplemented item can cross both sides of a saved
        # module. Its own input is supplied from outside, never from itself.
        dependencies[i] = {
            owners[key]
            for key in raw
            if key in owners and raw[key] > (load.get(key, 0) if owners[key] == i else 0)
        }
        loads.append(raw)
    try:
        TopologicalSorter(dependencies).prepare()
    except CycleError as exc:
        raise ValueError("Cyclic dependency between macros") from exc

    utilization = [Fraction(1)] * len(macros)
    # The ordinary order has first claim on capped ingredients. Distribute
    # any remaining allowance only among modules that use that ingredient.
    caps = {k: _rate(q) for k, q in inputs.items() if q is not None and k not in owners}
    if caps:
        base = imports(targets)
        for key, limit in caps.items():
            used = sum(load.get(key, 0) for load in loads)
            if not used:
                continue
            share = (limit - base.get(key, 0)) / used
            if share <= 0:
                raise ValueError(f"Increase the {key} supply to run the selected macros")
            for i, load in enumerate(loads):
                if load.get(key):
                    utilization[i] = min(utilization[i], share)
    return utilization


def compose(tech, terrain, targets, inputs, macros, progress):
    """Reserve macro inputs once and balance each output against all consumers."""
    suppliers = {k: m for m in macros for k in m["outputs"]}
    if len(suppliers) != sum(len(m["outputs"]) for m in macros):
        raise ValueError("Use one macro per supplied product")
    if (inputs.keys() & targets.keys()) - suppliers.keys():
        raise ValueError("Choose different materials for external inputs and fixed outputs")
    sources = dict.fromkeys([*inputs, *suppliers])
    demand, direct = Counter(targets), Counter()
    receivers, available = {}, {}
    utilization = (
        _module_loads(tech, terrain["radius"], targets, inputs, macros, sources) if macros else []
    )
    for i, (m, scale) in enumerate(zip(macros, utilization, strict=True)):
        rates = {k: _rate(q) * scale for k, q in m["outputs"].items()}
        available.update(rates)
        key = next(iter(rates))
        m.update(
            product=key,
            rate=_numeric(rates[key]),
            capacity=m["outputs"][key],
            rates={k: _numeric(q) for k, q in rates.items()},
            outlet=m["outlets"][key],
        )
        for port, qty in m["inputs"].items():
            item = port.split("#")[0]
            need = _rate(qty) * scale
            demand[item] += need
            if item not in tech.fluids:
                x, y = m["inlets"][port]
                receivers[f"macro/{i}/{port}"] = dict(item=item, x=x - 1, y=y, rate=str(need))
                if item in m["outputs"]:
                    receivers[f"macro/{i}/{port}"]["direct"] = True
                    direct[item] += need

    solution = requirements(
        tech, 60, terrain["radius"], targets=dict(demand), inputs=sources, progress=progress
    )
    # Every macro product is a boundary source in the material solver.
    # Its load includes requested exports and downstream modules. Export
    # only the remainder, or import just the deficit on a second belt.
    raw = solution[1]
    balance = {k: q - (raw.get(k, 0) - direct[k]) for k, q in available.items()}
    surplus = {k: _numeric(q) for k, q in balance.items() if q > 0}
    shortfalls = {k: _numeric(-q) for k, q in balance.items() if q < 0}
    f = Factory(tech, terrain, 60, targets=public_targets(targets, surplus), solution=solution)
    f.macros = macros
    f.macro_outputs = surplus
    f.macro_shortfalls = shortfalls
    f.receivers = receivers
    # Module fluid inputs leave via fixed pipe contacts, never via extra outlets.
    for key in list(f.fluid_outputs):
        q = f.fluid_outputs[key] - (demand.get(key, 0) - targets.get(key, 0))
        if q > 0:
            f.fluid_outputs[key] = q
        else:
            del f.fluid_outputs[key]
            f.outlets.pop(key, None)
    for name in sources:
        q = f.raw.pop(name, 0)
        if not q and name not in suppliers:
            raise ValueError(f"{name} is not consumed by this order")
        external = max(direct[name], q - available.get(name, 0))
        if inputs.get(name) is not None and external > _rate(inputs[name]):
            raise ValueError(f"Supply at least {float(external):g} {name}/min or reduce the order")
        f.external[name] = str(external + available.get(name, 0))
        if external:
            f.inputs[name] = float(external)
    reserve_macros(f)
    return f


def partition_ports(f, key, loads, banks, capacity):
    """Split oversubscribed material imports into independent physical belts."""

    def connect(source, pin, group, **attributes):
        f.links[source] = dict(
            item=key, port=pin, consumers={k: str(q) for k, q in group.items()}, **attributes
        )
        for dst in group:
            if dst in banks:
                banks[dst].sources[key] = source

    macro = next((m for m in f.macros if key in m.get("outputs", [m["product"]])), None)
    external = loads
    if macro:
        # A nested design may itself need a supplement of an item it exports.
        # Wire that input from outside, never from its own output.
        receiver = "merge/" + key
        external = {k: q for k, q in loads.items() if f.receivers.get(k, {}).get("direct")}
        downstream = {k: q for k, q in loads.items() if k not in external and k != receiver}
        groups = _partition(downstream, capacity)
        group = max(groups, key=lambda row: sum(row.values()))
        extra = _rate(getattr(f, "macro_shortfalls", {}).get(key, 0))
        # Additional full belts can feed unrelated rows directly. Only the
        # deficit on the belt carrying the module's production needs a merge.
        for row in groups:
            if row is not group:
                external.update(row)
                extra -= sum(row.values())
        if extra < 0:
            raise ValueError(f"The {key} macro needs a wider output")
        options = {}
        if extra:
            external[receiver] = extra
            options.update(merge=receiver, mergeRate=str(extra))
        if "sink" in group and len(group) > 1:
            options["overflow"] = True
        connect(("fixed/" if external else "input/") + key, key, group, **options)
    for i, group in enumerate(_partition(external, capacity, fanout=2)):
        pin = key if not i else f"{key}#{i + 1}"
        f.inputs[pin] = float(sum(group.values()))
        connect("input/" + pin, pin, group, supplement=bool(macro))


def fixed_sources(f):
    """Emit anchor and netlist records without stamping provisional hardware."""
    anchors = {}
    origins = {
        k: pos
        for m in f.macros
        for k, pos in m.get("outlets", {m["product"]: m["outlet"]}).items()
        if k in m.get("outputs", [m["product"]])
    }
    for source, link in f.links.items():
        key = link["item"]
        loads = {k: Fraction(q) for k, q in link["consumers"].items()}
        f.banks[source] = Bank(source, key, sum(loads.values()), {}, loads, rails={key: 0})
        x, y = (
            origins[key]
            if key in origins and not link.get("supplement")
            else f.inlets[link["port"]]
        )
        if receiver := link.get("merge"):
            # Use the expected eastern approach during placement. Installation
            # chooses a free side once all the fixed hardware is in place.
            f.receivers[receiver] = dict(item=key, x=x + 1, y=y + 1, rate=link["mergeRate"])
        direct = source in getattr(f, "extraction", {}).get("directInputs", [])
        anchors[source] = [(x if direct else x + 1, y, 1)]
    return anchors


def _approach_inlets(f, index):
    """Tunnel under fixed belts and pipes to open up recessed input pins."""
    from .belts.path import _existing

    reach = f.tech.entities[UG]["max_distance"]
    _, incoming, buried = _existing(f, reach)
    reserved = set(f.inlets.values()) | set(f.outlets.values())
    reserved.update((r["x"], r["y"]) for r in f.receivers.values())
    for port in f.macros[index]["inlets"]:
        receiver = f.receivers.get(f"macro/{index}/{port}")
        if receiver is None:
            continue
        x, y = receiver["x"], receiver["y"]
        if not f.free(x, y) or (x, y) in incoming:
            continue
        for span in range(4, reach + 1):
            u = x - span
            if u <= -f.terrain["radius"] or any((j, y, 1) in buried for j in range(u, x + 1)):
                break
            if getattr(f, "coverage", None) and not f.coverage.contains(u, y, span + 1):
                break
            if not f.free(u - 1, y, 2, 1) or any(
                (j, y) in incoming or (j, y) in reserved for j in (u - 1, u)
            ):
                continue
            belt(f, u, y, 1, receiver["item"], "input")
            belt(f, x, y, 1, receiver["item"], "output")
            buried.update((j, y, 1) for j in range(u, x + 1))
            receiver["x"] = u - 1
            reserved.add((u - 1, y))
            break


def _splitter_side(f, claimed, x, y, width):
    """Preserve both lanes and all neighboring terminal approaches."""
    for side in (1, -1):
        if f.free(x, min(y, y + side), width, 2) and all(
            (i, j) not in claimed for i in range(x, x + width) for j in (y, y + side)
        ):
            return side


def _remote_splitter(f, source, claimed, width, y):
    """A recessed output can reach an edge splitter on its own routed belt."""
    bank = f.banks[source]
    module = next((m for m in f.macros if bank.key in m["outputs"]), None)
    if module and not f.links[source].get("supplement"):
        x = min(module["x"] + module["width"] + 1, f.terrain["radius"] - width)
        for offset in sorted(range(-module["height"], module["height"]), key=abs):
            v = y + offset
            if not module["y"] <= v < module["y"] + module["height"]:
                continue
            if (x - 1, v) in claimed or not f.free(x - 1, v):
                continue
            side = _splitter_side(f, claimed, x, v, width)
            if side:
                contact = "splitter/" + source
                f.receivers[contact] = dict(item=bank.key, x=x - 1, y=v, rate=str(bank.rate))
                claimed.add((x - 1, v))
                feeder = "feed/" + source
                f.banks[feeder] = Bank(
                    feeder, bank.key, bank.rate, {}, {contact: bank.rate}, rails={bank.key: 0}
                )
                return x, v, side, feeder
    raise ValueError(f"No room for a splitter east of the {bank.key} port")


def install(f):
    """Stamp fixed modules and real input belts after collector re-binding."""
    pins = fixed_sources(f)
    recessed = []
    for index, m in enumerate(f.macros):
        f.blocked.difference_update(_box(m))
        idle = {tuple(pos) for k, pos in m.get("outlets", {}).items() if not m["rates"].get(k)}
        right = max(x for x, _ in m["inlets"].values())
        top = min(y for _, y in m["inlets"].values()) - 3
        bottom = max(y for _, y in m["inlets"].values()) + 3
        access = right - f.tech.entities[UG]["max_distance"] - 4
        moved = 0
        for e in m["entities"]:
            # A surrounding solar field can entomb the child factory's
            # inputs. Repack only the units crossing its service corridor.
            if (
                e["name"] in ("solar-panel", "accumulator")
                and access < e["x"] < right
                and top <= e["y"] <= bottom
            ):
                moved += 1
                continue
            w, h = footprint(f.tech, e["name"], e["direction"])
            x, y = int(e["x"] - w / 2), int(e["y"] - h / 2)
            if not f.free(x, y, w, h):
                raise ValueError(f"Macro collision at {(x, y)}")
            f.occupied.update((x + i, y + j) for i in range(w) for j in range(h))
            f.entities.append(dict(e, idle_outlet=True) if (x, y) in idle else dict(e))
        if moved:
            recessed.append(index)
    f.group = "input"
    for port, (x, y) in f.inlets.items():
        key = port.split("#")[0]
        if key not in f.tech.fluids and "input/" + port not in f.extraction.get("directInputs", []):
            f.place(BELT, x, y, 1, item=key, inlet=True)
        # Keep the arrival side free for the upstream belt or pipe.
        f.blocked.add((x - 1, y))
    for index in recessed:
        _approach_inlets(f, index)
    claimed = {starts[0][:2] for starts in pins.values()}
    feeders = {}
    for source, starts in pins.items():
        b = f.banks[source]
        link = f.links[source]
        merge = link.get("merge")
        if len(b.consumers) == 1 and not merge:
            continue
        x, y, _ = starts[0]
        claimed.remove((x, y))
        taps = []
        for index in range(max(1, len(b.consumers) - 1)):
            extra = bool(merge and not index)
            width = 3 if extra else 2
            # A nearby module output may itself need the adjacent tile.
            # Leave every other route endpoint clear of the splitter body.
            side = _splitter_side(f, claimed, x, y, width)
            if side is None and not index:
                claimed.add((x, y))
                x, y, side, feeder = _remote_splitter(f, source, claimed, width, y)
                feeders[feeder] = starts
            if side is None:
                raise ValueError(f"No room for a splitter east of the {b.key} port")
            priority = "left" if side == 1 else "right"
            options = {}
            if extra:
                # The fixed belt and the supplemental branch meet from the
                # west. Draw the fixed module's full production first.
                belt(f, x, y, 1, b.key)
                f.receivers[merge].update(x=x, y=y + side)
                claimed.add((x, y + side))
                x += 1
                options["input_priority"] = priority
            if not index and link.get("overflow"):
                # The first side tap is the public outlet. Its through lane
                # continues to every production row before spilling outside.
                options["output_priority"] = priority
            f.place(SPLIT, x, y + (side == 1), 1, item=b.key, **options)
            x += 1
            if len(b.consumers) > 1:
                taps.append((x, y + side, 1))
            claimed.add((x, y + side))
            if len(taps) < len(b.consumers) - 1:
                belt(f, x, y, 1, b.key)
                x += 1
        claimed.add((x, y))
        pins[source] = [*taps, (x, y, 1)]
    pins.update(feeders)
    return pins
