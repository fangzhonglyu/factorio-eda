"""Materialize independent production banks and emit free routing pins."""

from collections import Counter
from dataclasses import dataclass
from math import ceil, sqrt

from ..pipes import bury_runs
from ..plan import RAW, SCIENCES, Factory
from ..policy import ASSEMBLERS, beacon_mode, productivity_module, speed_bonus
from .economy import equip, price_smelters
from .fluids import header_clearance, plumb, refinery_width
from .path import Net, route
from .plan import MARGIN, items, mapping, speed
from .routes import SPLIT, belt
from .sites import Survey


@dataclass(frozen=True)
class Site:
    left: int
    center: int
    flip: int = 1


def bank_width(b):
    if b.pair_broadcast:
        return b.n // 2 * 9
    return b.n * 3 + ((b.n - 1) // 5 * 2 if b.coupled else 0)


def bounds(b):
    lo, hi = b.low, b.high
    if len(b.consumers) > 1:
        if b.rails[b.key] < 0:
            lo -= 2
        else:
            hi += 2
    return lo, hi


def configure_banks(f, bs, *, paired, share):
    """Finalize cell geometry and loadouts once, before selecting any sites."""
    shared = beacon_mode(f) == "shared"
    f.share = share and shared
    # A bank can rely on the weakest productivity bonus among its
    # consumers' machines. Keep the full unbonused belt demand as a floor.
    productivity = {}
    for key, bank in bs.items():
        if bank.n and bank.key in bank.rails:
            productivity[key] = min(
                productive(f, bank, slots) for slots in provision(f, bank, bank.key)
            )
    module = productivity_module(f)
    bonus = f.tech.items[module]["effect"]["productivity"] if module else 0
    credits = {key: 1 + bonus * count for key, count in productivity.items()}
    price_smelters(f, bs, credits)
    if paired and shared:
        from .economy import share_pairs

        share_pairs(f, bs)
    f.sockets = set()
    for b in bs.values():
        if not b.n:
            continue
        if f.fluid(b.key):
            if b.low == -6 and b.key in b.rails:
                b.low = -5
            if b.key not in b.rails:
                b.high = 2
        # Branches leave the outside rail, never cutting across a pickup.
        if len(b.consumers) > 1:
            y = b.rails[b.key]
            other = next(
                (a for a, off in b.rails.items() if off * y > 0 and abs(off) > abs(y)), None
            )
            if other:
                b.rails[other], b.rails[b.key] = y, b.rails[other]


def prepare(
    tech,
    data,
    rate=60,
    *,
    share=False,
    paired=False,
    targets=None,
    survey=None,
    window=None,
    auto_width=False,
    factory=None,
    banks=None,
    floorplan=None,
    progress=None,
    advance=None,
):
    f = factory if factory is not None else Factory(tech, data, rate, targets=targets)
    bs = banks if banks is not None else mapping(f)
    if floorplan is None and (f.policy or f.inputs):
        floorplan = {}
    if banks is None or not getattr(f, "policy", None):
        configure_banks(f, bs, paired=paired, share=share)
    f.survey = survey or Survey(tech, data, f.blocked)
    west, bottom, width, gap = window or (-82, -15, 116, 4)
    blocks = [b for b in bs.values() if b.key not in RAW]
    clearance = header_clearance(f)
    has_refinery = "advanced-oil-processing" in f.cycles
    area = sum(
        (bank_width(b) + gap + 6 * bool(b.pair)) * (bounds(b)[1] - bounds(b)[0] + 1) for b in blocks
    )
    refinery = refinery_width(f) if has_refinery else 0
    f.external_refinery = refinery > 35 or (
        has_refinery and (bool(f.fluid_outputs) or not any(f.fluid(b.key) for b in blocks))
    )
    density = 0.8
    if floorplan is not None:
        from .extraction import extract, floorplan_settings

        settings = floorplan_settings(floorplan, f.outlets, data["radius"])
        density = settings["density"]
        if settings["width"] is not None:
            west, width = west + width - settings["width"], settings["width"]
            auto_width = False
    if auto_width:
        east = west + width
        # Estimate the square side with service space and round up by a
        # shelf pitch. A large plant needs more independent crossing tracks.
        width = (
            max(width, refinery, 8 * ceil(sqrt(area * 1.4) / 8))
            if f.external_refinery
            else max(width, ceil(sqrt(area * 1.15)))
        )
        west = east - width
    pinned = floorplan is not None and settings["center"] is not None
    if auto_width and pinned and has_refinery and not blocks:
        width = max(6, refinery)
        west = east - width
    if auto_width and (f.inputs or pinned) and not has_refinery:
        # The default survey-scale width can rule out a perfectly clear
        # pinned site for a small factory. Size the rows independently of mines.
        width = max(
            [6, ceil(sqrt(area / density))] + [bank_width(b) + 6 * bool(b.pair) for b in blocks]
        )
        if len(blocks) == 1 and not f.fluid(blocks[0].key):
            width = bank_width(blocks[0]) + 6 * bool(blocks[0].pair)
        west = east - width
    f.window_width = width
    f.window_gap = max(gap, 6) if f.external_refinery else gap
    f.window_vertical = 0
    if floorplan is not None:
        if width < max([refinery] + [bank_width(b) + 6 * bool(b.pair) for b in blocks]):
            raise ValueError("The requested width cannot fit the widest production row")
        # Split the requested packing slack between row and column separations.
        scale = sqrt(0.8 / density) - 1
        f.window_gap = max(
            3,
            f.window_gap + round(scale * sum(bank_width(b) for b in blocks) / max(1, len(blocks))),
        )
        f.window_vertical = max(0, round(10 * scale))
    area += (f.window_gap - gap) * sum(bounds(b)[1] - bounds(b)[0] + 1 for b in blocks)
    height = ceil((area + 1050 * (has_refinery and not f.external_refinery)) / density / width) + 15
    if f.external_refinery:
        height += 31
    if (f.inputs or (pinned and len(blocks) == 1)) and not clearance:
        height = max(
            [ceil(area / (width * density))] + [bounds(b)[1] - bounds(b)[0] + 1 for b in blocks]
        )
        if len(blocks) == 1:
            height = bounds(blocks[0])[1] - bounds(blocks[0])[0] + 1
    if floorplan is None:
        mines = f.survey.bind(f, bs, west, bottom, width, height, clearance)
    else:
        if settings.get("snap"):
            from .sites import inlet_spacing, outlet_spacing

            inputs = [key for key in f.inputs if key not in settings["inputPins"]]
            outputs = [key for key in f.outlets if key not in settings["pins"]]
            needed = max(
                sum(inlet_spacing(inputs, f.links).values()),
                sum(outlet_spacing(outputs, f.tech.fluids).values()),
            )
            if settings["height"] is not None and settings["height"] < needed:
                raise ValueError(f"Increase floorplan height to {needed} to fit the interface pins")
            height = max(height, needed)
        height = settings["height"] or height
        minimum = sum(bank_width(b) * (bounds(b)[1] - bounds(b)[0] + 1) for b in blocks)
        if width * (height - 31 * int(f.external_refinery)) < minimum:
            raise ValueError(
                f"Floorplan {width}×{height} cannot contain {minimum:,} production tiles"
            )
        mines = extract(
            f, bs, west, bottom, width, height, clearance, settings, progress, advance, minimum
        )

    if f.external_refinery:
        x, y = f.origin
        f.origin = x, y - 31
    return f, bs, mines


def direction(s):
    return 1 if s == 1 else 3


def provision(f, b, key):
    """Match the speed of a bank to its allocated crafts and paired stage."""
    bonus = speed_bonus(f)
    slots = f.tech.entities[f.types[key]].get("module_slots", 0)
    if key in f.loadouts or not slots or not bonus:
        return (0,) * b.n
    output = items(f, b.key, "results").get(b.key, 1)
    cycles = b.rate / output
    if key != b.key:
        cycles *= items(f, b.key)[key] / items(f, key, "results")[key]
    if b.coupled:
        # Individual pairs cannot borrow throughput from the next inserter.
        required = max(0, ceil((MARGIN * cycles / (speed(f, key, 0) * b.n) - 1) / bonus))
        return (required,) * b.n
    if key in SCIENCES or b.beacons or (f.fluid(key) and len(b.consumers) > 1):
        return b.mods
    # When taps outnumber producers the early splitters draw from a
    # partial bank. Give those producers headroom for unequal fanout.
    if len(b.consumers) > b.n:
        required = max(0, ceil((MARGIN * cycles / speed(f, key, 0) - 1) / bonus))
        return (min(required, slots),) * b.n
    total = max(0, ceil((MARGIN * cycles / speed(f, key, 0) - b.n) / bonus))
    return tuple(total // b.n + (i < total % b.n) for i in range(b.n))


def productive(f, b, slots):
    # Use spare slots where extra yield relieves a busy intake without
    # reducing target rate. Direct pairs must still cover their own share.
    k = b.key
    module = productivity_module(f)
    if (
        not module
        or k in f.loadouts
        or b.pair_broadcast
        or not f.tech.recipes[k].get("allow_productivity")
        or f.types[k] not in ASSEMBLERS
    ):
        return 0
    # Reserve a slot for productivity on heavily accelerated shared
    # intermediates. The speed check below includes its speed penalty.
    limit = f.tech.entities[f.types[k]].get("module_slots", 0) - slots
    shared = len(b.consumers) > 1 and limit == 1 and not b.coupled
    if not shared and k not in SCIENCES and (slots or sum(b.needs.values()) < b.rate * 2):
        return 0
    effects = f.tech.items[module]["effect"]
    result = items(f, k, "results")[k]
    required = (1.09 if k in SCIENCES else float(MARGIN)) * float(b.rate) / b.n
    for n in range(min(2, limit), 0, -1):
        bonus = 1 + n * effects["productivity"]
        capacity = (
            (float(speed(f, k, slots)) + float(speed(f, k, 0)) * n * effects["speed"])
            * bonus
            * float(result)
        )
        if capacity >= required or (
            k in SCIENCES and capacity >= float(speed(f, k, slots)) * float(result)
        ):
            return n
    return 0


def stage(f, b, site, out, inputs):
    """Place each rail only as far as its bank edge. Taps are on the delivery rail."""
    f.group = b.key
    left, cy, flip = site.left, site.center, site.flip
    b.center = cy
    b.side = -out
    k = b.key
    length = bank_width(b)
    centers = [left + 3 * j + 1 + (2 * (j // 5) if b.coupled else 0) for j in range(b.n)]

    # Combine two two-tile service openings into a 3+1 pair.
    # A beacon in the wider opening reaches both stages on either side.
    if b.pair_broadcast:
        centers = [left + (j // 2) * 9 + 1 + 6 * (j % 2) for j in range(b.n)]
    elif (
        f.share
        and b.coupled
        and min(provision(f, b, k)) > 0
        and min(provision(f, b, b.coupled)) > 0
    ):
        for j in range(5, b.n - 5, 10):
            for i in range(j, j + 5):
                centers[i] += 1
            f.sockets.update(
                (centers[j] - 3 + a, cy + 2 * flip + v) for a in (-1, 0, 1) for v in (-1, 0, 1)
            )

    def tile(i):
        return left + i if out == 1 else left + length - 1 - i

    ends = []
    # Reserve the outer lane of the splitter on the free side of the belt.
    splitters = set()
    if k in b.rails:
        y = cy + flip * b.rails[k]
        vertical = 1 if y > cy else -1
        branches = len(b.consumers) - 1
        # One splitter near each of the last product drops. Leave a tile
        # between consecutive branches to turn out of the bank.
        splitters = {tile(length - 1 - i * 2) for i in range(branches)}
        if branches and min(length - 1 - i * 2 for i in range(branches)) <= 0:
            raise ValueError(b.id)
        for i in range(length):
            x = tile(i)
            if x in splitters:
                f.place(SPLIT, x, y + (vertical == 1), direction(out), item=k)
                belt(f, x + out, y + vertical, 2 if vertical == 1 else 0, k)
                ends.append((x + out, y + 2 * vertical, 2 if vertical == 1 else 0))
            else:
                belt(f, x, y, direction(out), k)
        ends.append((tile(length), y, direction(out)))
    mods = provision(f, b, k)
    if b.coupled:
        upstream = provision(f, b, b.coupled)
    for i, x in enumerate(centers):
        count = productive(f, b, mods[i])
        module = {"productivity": count} if count else {}
        f.place(f.types[k], x, cy, recipe=k, modules=mods[i], bank=b.id, **module)
        if b.pair_broadcast:
            equip(f.entities[-1], b.pair_load[0])
            f.entities[-1]["shared_stage"] = True
        if b.local_load:
            equip(f.entities[-1], b.local_load[i])
        if b.coupled:
            p = f.types[b.coupled]
            f.place(p, x, cy + 4 * flip, recipe=b.coupled, modules=upstream[i])
            if b.pair_broadcast:
                equip(f.entities[-1], b.pair_load[1])
                f.entities[-1]["shared_stage"] = True
                if i % 2 == 0:
                    f.place("beacon", x + 3, cy + 2 * flip)
                    equip(f.entities[-1], b.pair_broadcast)
            f.place("bulk-inserter", x, cy + 2 * flip, 2 if flip == 1 else 0)
        elif i in b.beacons:
            f.place("beacon", x, cy - 3 * flip, modules=2)
            if b.broadcast_load:
                equip(f.entities[-1], b.broadcast_load)
        taken = set()
        if f.fluid(k):
            for port in f.tech.entities[f.types[k]]["fluid_boxes"]:
                if port["production_type"] == "input":
                    taken.add((port["pipe_connections"][0]["position"][0], -2))
                    break
        for item, offset in sorted(b.rails.items(), key=lambda pair: pair[0] != k):
            if b.pair and item == b.pair[-1]:
                continue
            if item in b.pair:
                offset = -4
            dy = 1 if offset > 0 else -1
            ay = 2 * dy + (4 if offset == 7 else 0)
            priorities = (-out, 0, out) if item == k and splitters else (0, -1, 1)
            dx = next(
                j
                for j in priorities
                if (j, ay) not in taken and (item != k or x + j not in splitters)
            )
            taken.add((dx, ay))
            arm = "long-handed-inserter" if abs(offset) == 4 else "bulk-inserter"
            f.place(arm, x + dx, cy + ay * flip, 2 if (dy * flip == 1) != (item == k) else 0)
    receive = {}
    for item, s in inputs.items():
        off = b.rails[item]
        y = cy + flip * off
        front = left if s == 1 else left + length - 1
        if item in b.pair:
            front -= s * 3
            belt(f, front, y, (2 if (off == -7) == (flip == 1) else 0), item)
        else:
            for x in range(left, left + length):
                belt(f, x, y, direction(s), item)
        receive[item] = (front - s, y, direction(s))
    if b.pair:
        a, b2 = b.pair
        s = inputs[a]
        tag = [a, b2]
        front = left - 3 if s == 1 else left + length + 2
        for i in range(2):
            belt(f, front + i * s, cy - 6 * flip, direction(s), tag)
        for off in (-6, -5):
            belt(f, front + 2 * s, cy + off * flip, 2 if flip == 1 else 0, tag)
        for i in range(2, length + 3):
            belt(f, front + i * s, cy - 4 * flip, direction(s), tag)
    return ends, receive, centers


def _outlet_pins(f, bs, sites):
    """Collect parallel target rows onto a single, lane-budgeted output."""
    pins = {}
    for key, (x, y) in f.outlets.items():
        if key in f.tech.fluids:
            continue
        rows = [k for k, b in bs.items() if b.key == key and "sink" in b.consumers]
        if sum(bs[k].consumers["sink"] for k in rows) != f.targets[key]:
            raise ValueError(f"Unbalanced outlet for {key}")
        if len(rows) == 1:
            pins[rows[0]] = (x, y, 1)
            continue
        # Pick a clear approach above or below the outlet. Independent belt
        # ends side-load the vertical spine, with no other cargo on the lane.
        n = len(rows)
        for spacing in (2, 1):
            for side in (-1, 1):
                ys = [y + side * (1 + spacing * i) for i in range(n)]
                top, bottom = sorted([y, ys[-1]])
                if not f.free(x - 2, top, 3, bottom - top + 1):
                    continue
                if any(top <= v <= bottom and v != y for u, v in f.outlets.values() if u == x):
                    continue
                f.group = key
                for j in range(y + side, ys[-1] + side, side):
                    belt(f, x - 1, j, 2 if side < 0 else 0, key)
                belt(f, x - 1, y, 1, key)
                belt(f, x, y, 1, key)
                for k, v in zip(
                    sorted(rows, key=lambda k: sites[k].center), sorted(ys), strict=True
                ):
                    pins[k] = (x - 2, v, 1)
                break
            else:
                continue
            break
        else:
            raise ValueError(f"No space to collect {n} output rows for {key}")
    return pins


def _directions(f, bs, mines, sites):
    """Prefer the legal end of each row nearest its trading partners."""
    ports = {}
    sides = {}
    source_x = {k: p[0][0] for k, p in mines.items()}
    for k, site in sites.items():
        b = bs[k]

        def cost(x, b=b):
            total = 0
            for d in b.consumers:
                if d in f.receivers:
                    total += abs(f.receivers[d]["x"] - x)
                    continue
                if d not in sites:
                    total += abs(f.outlets[b.key][0] - x)
                    continue
                left = sites[d].left
                right = left + bank_width(bs[d])
                delta = abs(x - right)
                if not f.fluid(bs[d].key):
                    delta = min(delta, abs(x - left + 1))
                total += delta
            return total

        left, right = site.left - 1, site.left + bank_width(b)
        sides[k] = 1 if f.fluid(b.key) or cost(right) <= cost(left) else -1
        source_x[k] = right if sides[k] == 1 else left
    for key, site in sites.items():
        b = bs[key]
        out = sides[key]
        inputs = {
            item: (
                1 if not f.fluid(b.key) and source_x[src] < site.left + bank_width(b) / 2 else -1
            )
            for item, src in b.sources.items()
        }
        if b.pair:
            s = (
                1
                if sum(source_x[b.sources[i]] for i in b.pair) < 2 * site.left + bank_width(b)
                else -1
            )
            for item in b.pair:
                inputs[item] = s
        ports[key] = out, inputs
    return ports


def pins(f, bs, mines, sites, west, inset=True, *, observer=None):
    outputs = dict(mines)
    sinks = {p: {r["item"]: (r["x"], r["y"], 1)} for p, r in f.receivers.items()}
    wet = []
    from .routability import legal_contacts

    ports = _directions(f, bs, mines, sites)
    if sites:
        moved = legal_contacts(f, bs, sites, ports, mines, west, inset)
        if moved and observer is not None:
            observer.legalize(sites)
    for key, site in sites.items():
        b = bs[key]
        out, inputs = ports[key]
        start = len(f.entities)
        sources, recv, centers = stage(f, b, site, out, inputs)
        if observer is not None:
            observer.block(b, f.entities[start:])
        outputs[key] = sources
        sinks[key] = recv
        if f.fluid(b.key):
            wet.append((b.key, b.center, centers))
    start = len(f.entities)
    outlets = _outlet_pins(f, bs, sites)
    if observer is not None and start < len(f.entities):
        observer.add("merge", f.entities[start:])
    start = len(f.entities)
    reserved = {p[:2] for group in outputs.values() for p in group}
    reserved.update(p[:2] for group in sinks.values() for p in group.values())
    reserved.update(f.outlets.values())
    reserved.update(p[:2] for p in outlets.values())
    reserved.difference_update(f.blocked)
    f.blocked.update(reserved)
    pads = {
        k: {(i, j) for i in range(x - 4, x + 2) for j in range(y - 1, y + 2)} - f.blocked
        for k, (x, y) in f.outlets.items()
        if k in f.fluid_outputs
    }
    for pad in pads.values():
        f.blocked.update(pad)
    has_refinery = "advanced-oil-processing" in f.cycles
    if has_refinery and f.external_refinery:
        plumb(f, wet, west=west, inset=True, refinery_y=f.origin[1] + 7, water_y=f.origin[1] + 31)
    elif wet and inset:
        top = min(
            s.center + (bounds(bs[k])[0] if s.flip == 1 else -bounds(bs[k])[1])
            for k, s in sites.items()
        )
        plumb(f, wet, west=west, inset=True, refinery_y=top + 6, water_y=f.origin[1] + 4)
    elif wet:
        plumb(f, wet, west=west)
    elif f.macros:
        from .fluids import connect_inputs

        connect_inputs(f)
    if f.fluid_outputs:
        from .outlets import fluid_outlets

        fluid_outlets(f, reserved, pads)
    f.blocked.difference_update(reserved)
    if observer is not None and start < len(f.entities):
        observer.add("fluids", f.entities[start:])
    for key, (x, y) in f.outlets.items():
        sink = dict(name=key, x=x, y=y)
        if key in f.fluid_outputs:
            sink.update(
                kind="fluid", rate=float(f.fluid_outputs[key]), byproduct=key not in f.targets
            )
        f.sinks.append(sink)
    nets = []
    f.branches = {}
    from scipy.optimize import linear_sum_assignment

    for k, starts in outputs.items():
        if not starts:
            continue
        b = bs[k]
        targets = [sinks[dst][b.key] if dst != "sink" else outlets[k] for dst in b.consumers]
        cost = [
            [abs(x - u) + abs(y - v) + 4 * (dx == ((dd + 2) % 4)) for u, v, dd in targets]
            for x, y, dx in starts
        ]
        if len(starts) != len(targets):
            raise ValueError(f"Unbalanced branch count in {k}")
        if f.links.get(k, {}).get("overflow"):
            # Only the first side tap is downstream of all internal demand.
            # Bind it to the public outlet regardless of routing distance.
            sink = list(b.consumers).index("sink")
            for row in cost[1:]:
                row[sink] = float("inf")
        # The first taps see only the machines upstream of them. Prefer the
        # last splitter or through lane for large draws, where the whole row
        # is available. Allow small side branches to seek the closest pin.
        if b.beacons and len(starts) > 2:
            for i, row in enumerate(cost):
                missing = max(0, 2 * (len(starts) - 2 - i))
                for j, q in enumerate(b.consumers.values()):
                    row[j] += 4 * missing * float(q / b.rate)
                    if i < len(starts) - 1 and 2 * q > b.rate:
                        row[j] += 2 * bank_width(b)
        r, c = linear_sum_assignment(cost)
        for i, j in zip(r, c, strict=True):
            nets.append(
                Net(
                    b.key,
                    starts[i],
                    targets[j],
                    b.key,
                    tunnel_start=True,
                    tunnel_end=list(b.consumers)[j] != "sink",
                    flexible_start=True,
                    allow_sideload=list(b.consumers)[j] == "sink"
                    and targets[j][:2] != f.outlets[b.key],
                )
            )
            f.branches[nets[-1]] = (k, list(b.consumers)[j], int(i))
    if nets:
        # Set-based reservations hide duplicate claims. Validate the materialized
        # map and every terminal before accepting the placement checkpoint.
        from .path import _Grid

        _Grid(f, nets, 1)
    return nets


def _commit_paths(f, nets, paths):
    inlets = set(getattr(f, "inlets", {}).values())
    for net, path in zip(nets, paths, strict=True):
        f.group = net.group or net.item
        for x, y, d, role in path:
            belt(f, x, y, d, net.item, role)
            if (x, y) in inlets:
                f.entities[-1]["inlet"] = True
    f.connections = list(zip(nets, paths, strict=True))


def route_stage(
    f,
    bs,
    sites,
    nets,
    seed,
    *,
    router=route,
    observer=None,
    resource=True,
    repair=True,
    retries=None,
):
    """Route and commit belts to a checkpoint that can be inspected or refined."""
    from .power import critical_sites
    from .routability import estimate

    f.banks = bs
    f.seed = seed
    f.repairs = list(getattr(f, "repairs", []))
    f.routing_stats = {}
    nets = list(nets)
    # Pinned terminals have priority over optional transmitter sockets.
    pins = {p[:2] for net in nets for p in (net.start, net.end)}
    sockets = f.sockets - f.blocked - pins
    if repair:
        forecast = getattr(f, "estimate", None) or estimate(f, nets)
        f.routing_stats.update(
            {k: forecast[k] for k in ("nets", "manhattan", "peak", "congested", "tight_power")}
        )
        if forecast["blocked_power"]:
            x, y = forecast["blocked_power"][0]
            raise ValueError(f"Placement blocks all medium pole sites near {(x, y)}")
        if forecast["blocked_pins"]:
            x, y = forecast["blocked_pins"][0]
            raise ValueError(f"Placement blocks or duplicates the routing terminal at {(x, y)}")
        pole_sites = set(map(tuple, forecast["power_sites"]))
    else:
        pole_sites = critical_sites(f, nets) if f.external_refinery else set()
    guards = pole_sites | sockets
    if retries is None:
        retries = max(25, len(nets) // 3) if f.external_refinery else 25
    f.blocked.update(guards)
    try:
        kwargs = {"observer": observer} if observer is not None else {}
        if router is route:
            kwargs["repair"] = repair
        paths = router(f, nets, margin=42, retries=retries, commit=False, **kwargs)
    finally:
        f.blocked.difference_update(guards)
    _commit_paths(f, nets, paths)
    f.nets = nets
    f.routing_stats["route_tiles"] = sum(map(len, paths))
    f.routing_stats["route_repairs"] = len(f.repairs)
    return f


def _strip_paths(f):
    """Check the routed checkpoint before lifting only its inter-bank belts."""
    from .routes import BELT, UG

    nets = [net for net, _ in f.connections]
    paths = [tuple(map(tuple, path)) for _, path in f.connections]
    start = len(f.entities) - sum(map(len, paths))
    if start < 0:
        raise ValueError("Routed checkpoint has incomplete connections")
    j = start
    for net, path in zip(nets, paths, strict=True):
        for x, y, d, role in path:
            e = f.entities[j]
            if (e["x"], e["y"], e["direction"], e["name"], e.get("underground"), e.get("item")) != (
                x + 0.5,
                y + 0.5,
                d * 4,
                UG if role else BELT,
                role,
                net.item,
            ):
                raise ValueError("Expected the original routed checkpoint before refinement")
            f.occupied.remove((x, y))
            j += 1
    del f.entities[start:]
    return nets, paths


def refine(f, bs, sites, **options):
    """Refine on a private copy. Any rejected edit leaves the checkpoint intact."""
    from copy import copy

    job = copy(f)
    job.entities = [dict(e) for e in f.entities]
    job.occupied = set(f.occupied)
    job.blocked = set(f.blocked)
    job.repairs = list(getattr(f, "repairs", []))
    job.routing_stats = dict(getattr(f, "routing_stats", {}))
    _refine(job, bs, sites, **options)
    f.__dict__.update(job.__dict__)
    return f


def _refine(
    f,
    bs,
    sites,
    *,
    observer=None,
    resource=True,
    repair=True,
    cleanup=None,
    aesthetic=False,
    downgrade=False,
    generation=False,
    progress=None,
):
    from .connections import align_pipes, prune_pipes, report
    from .economy import downgrade_rows, optimize
    from .power import critical_sites, power
    from .routability import repair_access
    from .trim import align_routes, clean_routes, trim, trim_cells, turns

    def substage(key, description=None):
        if progress:
            if not description:
                progress("refinement_stats", dict(f.refinement))
            progress("substage", dict(id=key, state="running" if description else "complete"))
            if description:
                progress("stage", description)

    f.refinement = report()
    if cleanup:
        substage("cleanup", "Tracing belt and pipe connections and removing unused branches")
        removed = trim_cells(f)
        dead_pipes = prune_pipes(f)
        f.refinement.update(
            removed=len(removed) + len(dead_pipes),
            beltsRemoved=len(removed),
            pipesRemoved=len(dead_pipes),
        )
        if observer is not None and dead_pipes:
            observer.pipes(f.entities)
        if observer is not None and removed:
            observer.emit(dict(kind="cleanup", remove=[(e["x"], e["y"]) for e in removed]))
    nets, paths = _strip_paths(f)
    routed_count = sum(map(len, paths))
    pole_sites = critical_sites(f, nets) if (repair or f.external_refinery) else set()
    pins = {p[:2] for n in nets for p in (n.start, n.end)}
    reserved = (f.sockets | pole_sites) - pins - f.blocked
    if resource or cleanup or aesthetic:
        f.blocked.update(reserved)
        try:
            # The stand-alone compiler leaves cleanup unspecified and
            # retains its resource pass. An explicit opt-out keeps the route.
            if resource and cleanup is not False:
                paths = trim(f, nets, paths)
            if cleanup:
                paths = clean_routes(f, nets, paths)
                saved = max(0, routed_count - sum(map(len, paths)))
                f.refinement["beltsRemoved"] += saved
                f.refinement["removed"] += saved
            if observer is not None:
                for i, path in enumerate(paths):
                    observer.path(i, path, None, "trim")
            # Each decision has a checkpoint even when the user skipped the edit.
            substage("cleanup")
            if aesthetic:
                substage("aesthetic", "Aligning belts and pipes without increasing length or turns")
                aligned = align_routes(f, nets, paths)
                for i, path in enumerate(aligned):
                    if paths[i] != path:
                        f.refinement["beltsAligned"] += 1
                        f.refinement["turnsSaved"] += turns(paths[i]) - turns(path)
                        if observer is not None:
                            observer.path(i, path, None, "align")
                paths = aligned
                moved, saved = align_pipes(f, paths)
                f.refinement["pipesAligned"] = moved
                f.refinement["aligned"] = f.refinement["beltsAligned"] + moved
                f.refinement["turnsSaved"] += saved
                if moved and observer is not None:
                    observer.pipes(f.entities)
            substage("aesthetic")
        finally:
            f.blocked.difference_update(reserved)
    if progress:
        progress("stage", "Checking pole access and fitting flow controls")
    if repair:
        pole_sites.update(repair_access(f, nets, paths, observer))
    _commit_paths(f, nets, paths)
    f.routing_stats.update(refined_tiles=sum(map(len, paths)), repairs=len(f.repairs))
    f.blocked.update(pole_sites)

    from .distribution import limit_branches

    f.banks = bs
    start = len(f.entities)
    limit_branches(f)
    if observer is not None:
        observer.add("controls", f.entities[start:])
    before_burial = len(f.entities)
    if cleanup is not False:
        bury_runs(f, 5)
    if cleanup:
        buried = before_burial - len(f.entities)
        f.refinement["pipesRemoved"] += buried
        f.refinement["removed"] += buried
    if observer is not None:
        observer.pipes(f.entities)
    start = len(f.entities)
    if resource:
        optimize(f)
        if observer is not None:
            observer.add("beacons", f.entities[start:])
    if downgrade:
        substage("downgrade", "Checking lower machine and speed module tiers against planned rates")
        changed, f.refinement["downgrades"] = downgrade_rows(f)
        f.refinement["downgraded"] = len(changed)
        if observer is not None and changed:
            observer.emit(
                dict(
                    kind="downgrade",
                    remove=[(e["x"], e["y"]) for e in changed],
                    add=observer.geometry(changed),
                )
            )
    substage("downgrade")
    substage(
        "power",
        "Sizing solar generation, placing accumulators and wiring poles"
        if generation
        else "Covering electric loads and wiring poles",
    )
    start = len(f.entities)
    f.blocked.difference_update(pole_sites)
    f.refinement["power"] = power(f, generation=generation, progress=progress)
    if observer is not None:
        observer.add("power", f.entities[start:])
    substage("power")
    f.count = Counter(e["recipe"] for e in f.entities if "recipe" in e)
    f.probes = []
    for b in bs.values():
        if not b.beacons:
            continue
        ids = [i for i, e in enumerate(f.entities, 1) if e.get("bank") == b.id]
        feed = next(iter(b.needs))
        y = b.center + sites[b.id].flip * b.rails[feed]
        pickup = [
            next(
                e["x"]
                for e in f.entities
                if e["name"] == "bulk-inserter"
                and abs(e["y"] - y - 0.5) == 1
                and abs(e["x"] - f.entities[i - 1]["x"]) < 2
                and e["group"] == b.key
            )
            for i in ids
        ]
        f.probes.append(dict(bank=b.id, ids=ids, material=feed, product=b.key, y=y, pickup=pickup))
    return f


def finish(
    f,
    bs,
    sites,
    nets,
    seed,
    *,
    router=route,
    resource=True,
    observer=None,
    repair=True,
    retries=None,
):
    """Preserve the one-shot compiler while sharing routing and DRC with the GUI."""
    route_stage(
        f,
        bs,
        sites,
        nets,
        seed,
        router=router,
        resource=resource,
        observer=observer,
        repair=repair,
        retries=retries,
    )
    return refine(f, bs, sites, observer=observer, resource=resource, repair=repair)
