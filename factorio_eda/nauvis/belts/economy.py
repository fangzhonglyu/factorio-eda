"""Price speed effects where they are used, including overlaps between banks."""

from collections import Counter, defaultdict
from functools import cache
from itertools import product
from math import floor

from ...optimization import footprint, module_bill
from ..plan import SCIENCES
from ..policy import ASSEMBLERS, SPEED, available, beacon_mode, speed_options
from .raw import raw_bill


def raw_cost(resources):
    """One unit per extracted solid or crude oil. Show water separately."""
    return sum(v for k, v in resources.items() if k != "water")


def coverage(tech, machine, beacon):
    if not _receives(tech, machine["name"]):
        return False
    w, h = footprint(tech, machine["name"], machine["direction"])
    radius = tech.entities["beacon"]["supply_area_distance"]
    return (
        abs(machine["x"] - beacon["x"]) <= radius + 1 + w // 2
        and abs(machine["y"] - beacon["y"]) <= radius + 1 + h // 2
    )


def _receives(tech, name):
    return tech.entities[name].get("effect_receiver", {}).get("uses_beacon_effects", True)


def speed_gain(tech, e):
    if "speeds" in e:
        return sum(tech.items[k]["effect"]["speed"] * n for k, n in e["speeds"].items())
    return e.get("modules", 0) * tech.items[e.get("module", SPEED[-1])]["effect"]["speed"]


def broadcast(tech, hits):
    if not hits:
        return 0
    p = tech.entities["beacon"]
    return (
        p["distribution_effectivity"]
        * p["profile"][len(hits) - 1]
        * sum(speed_gain(tech, b) for b in hits)
    )


def loadouts(tech, prices, slots, allowed=SPEED):
    options = []
    for counts in product(*(range(slots + 1) if k in allowed else (0,) for k in SPEED)):
        if sum(counts) > slots:
            continue
        gain = sum(tech.items[k]["effect"]["speed"] * n for k, n in zip(SPEED, counts, strict=True))
        cost = sum(prices[k] * n for k, n in zip(SPEED, counts, strict=True) if n)
        options.append((cost, gain, counts))
    return sorted(options)


def equip(e, counts):
    kinds = {k: c for k, c in zip(SPEED, counts, strict=True) if c}
    e.pop("module", None)
    e.pop("speeds", None)
    e["modules"] = sum(counts)
    if len(kinds) == 1:
        e["module"] = next(iter(kinds))
    elif kinds:
        e["speeds"] = kinds


def downgrade_rows(f):
    """Lower machine and speed tiers only when each machine covers its share.

    Hold productivity modules fixed so upstream material demand cannot rise.
    Direct pairs, distributed taps and measured smelting rows have additional
    constraints that cannot be inferred from average throughput.
    """
    from .plan import MARGIN, items

    tech = f.tech
    allowed = speed_options(f)
    beacons = [e for e in f.entities if e["name"] == "beacon"]
    prices = {k: raw_cost(raw_bill(tech, {k: 1})) for k in SPEED}

    @cache
    def machine_price(name):
        return raw_cost(raw_bill(tech, {name: 1}))

    @cache
    def choices(slots, tier):
        return loadouts(tech, prices, slots, allowed[:tier])

    def capacity(e, b, gain):
        effects = tech.items[e.get("productivity_module", "productivity-module-3")]["effect"]
        productivity = e.get("productivity", 0)
        speed = tech.entities[e["name"]]["crafting_speed"]
        hits = [a for a in beacons if coverage(tech, e, a)]
        speed *= 1 + gain + productivity * effects["speed"] + broadcast(tech, hits)
        out = items(f, b.key, "results").get(b.key, 1)
        rate = 60 * float(out) * (1 + productivity * effects["productivity"])
        return speed * rate / tech.recipes[b.key]["energy_required"]

    totals = Counter()
    eligible = []
    for e in f.entities:
        b = f.banks.get(e.get("bank"))
        if (
            not b
            or e.get("macro")
            or e.get("fixed_equipment")
            or b.coupled
            or b.beacons
            or len(b.consumers) != 1
            or e.get("recipe") != b.key
        ):
            continue
        current = capacity(e, b, speed_gain(tech, e))
        totals[b.id] += current
        eligible.append((e, b, current))

    changed = []
    replacements = Counter()
    for e, b, current in eligible:
        # Speed slots are distributed unevenly within a bank. Preserve the
        # aggregate margin as well as the share of every modified machine.
        target = float(MARGIN * b.rate)
        required = max(target / b.n, target - (totals[b.id] - current))
        if current + 1e-8 < required:
            continue
        old = e["name"]
        proto = tech.entities[old]
        installed = module_bill([e])
        tier = max((i for i, k in enumerate(allowed, 1) if installed[k]), default=0)
        fixed = e.get("productivity", 0)
        options = ASSEMBLERS[: ASSEMBLERS.index(old) + 1] if old in ASSEMBLERS else (old,)
        valid = tech.machines_for(b.key, "nauvis")
        best = machine_price(old) + sum(installed[k] * prices[k] for k in SPEED)
        replacement = None
        for name in options:
            machine = tech.entities[name]
            slots = machine.get("module_slots", 0) - fixed
            if (
                slots < 0
                or name not in valid
                or not available(f, name)
                or footprint(tech, name, e["direction"]) != footprint(tech, old, e["direction"])
                or (f.fluid(b.key) and machine.get("fluid_boxes") != proto.get("fluid_boxes"))
            ):
                continue
            for cost, gain, counts in choices(min(slots, e.get("modules", 0)), tier):
                total = machine_price(name) + cost
                if total >= best:
                    break
                rate = capacity(dict(e, name=name), b, gain)
                if required - 1e-8 <= rate <= current + 1e-8:
                    best = total
                    replacement = name, counts, rate
                    break
        if replacement:
            e["name"], counts, rate = replacement
            totals[b.id] += rate - current
            equip(e, counts)
            changed.append(e)
            before = old, tuple(sorted(installed.items()))
            after = e["name"], tuple(sorted(module_bill([e]).items()))
            replacements[b.key, before, after] += 1
    return changed, [
        dict(
            recipe=recipe,
            before=dict(machine=before[0], modules=dict(before[1])),
            after=dict(machine=after[0], modules=dict(after[1])),
            count=count,
        )
        for (recipe, before, after), count in sorted(replacements.items())
    ]


def optimize(f):
    """Substitute cheaper local modules and shared beacons on a routed plan.

    Reprice every affected receiver after each change. Preserve the capacity
    assumed in mapping; incidental neighbor bonuses need not be preserved.
    """
    tech = f.tech
    allowed = speed_options(f)
    if not allowed:
        return
    prices = {k: raw_cost(raw_bill(tech, {k: 1})) for k in (*SPEED, "beacon")}
    proto = tech.entities["beacon"]
    profile = proto["profile"]
    power = proto["distribution_effectivity"]
    receivers = [
        e
        for e in f.entities
        if e.get("recipe") or e["name"] in {"big-mining-drill", "electric-mining-drill"}
    ]
    machines = [e for e in receivers if not e.get("macro") and not e.get("fixed_equipment")]
    current = [e for e in f.entities if e["name"] == "beacon"]
    incoming = {}
    targets = {}
    slots = {}
    locked = set()
    for i, e in enumerate(machines):
        slots[i] = tech.entities[e["name"]].get("module_slots", 0) - e.get("productivity", 0)
        incoming[i] = [b for b in current if coverage(tech, e, b)]
        targets[i] = speed_gain(tech, e)
        if e.get("shared_stage"):
            targets[i] += broadcast(tech, incoming[i])
        if f.banks.get(e.get("bank")) and f.banks[e["bank"]].beacons:
            # Keep the measured one-lane smelter capacities unchanged.
            targets[i] += broadcast(tech, incoming[i])
            locked.add(i)

    @cache
    def menu(n):
        return loadouts(tech, prices, n, allowed)

    @cache
    def cheapest(i, count, total):
        extra = power * profile[count - 1] * total if count else 0
        for cost, gain, modules in menu(slots[i]):
            if gain + extra + 1e-7 >= targets[i]:
                if (
                    i in locked or machines[i].get("recipe") in SCIENCES
                ) and gain + extra > targets[i] + 0.001:
                    continue
                return cost, modules
        return None

    loads = {i: (len(hits), sum(speed_gain(tech, b) for b in hits)) for i, hits in incoming.items()}
    choices = {i: cheapest(i, *state) for i, state in loads.items()}
    if any(option is None for option in choices.values()):
        raise ValueError("An incidental beacon exceeds the allowed process speed")
    if beacon_mode(f) != "shared":
        for i, e in enumerate(machines):
            equip(e, choices[i][1])
        return
    potential = defaultdict(list)
    for i, e in enumerate(machines):
        if not _receives(tech, e["name"]):
            continue
        w, h = footprint(tech, e["name"], e["direction"])
        dx = int(proto["supply_area_distance"]) + 1 + w // 2
        dy = int(proto["supply_area_distance"]) + 1 + h // 2
        x, y = floor(e["x"]), floor(e["y"])
        for u in range(x - dx, x + dx + 1):
            for v in range(y - dy, y + dy + 1):
                potential[u, v].append(i)
    # Preserve the installed modules and received bonuses of fixed macros.
    protected = [e for e in receivers if e.get("macro") or e.get("fixed_equipment")]
    # Consider only empty pockets. Nothing moves to make space for a beacon.
    sites = {
        p: ids
        for p, ids in potential.items()
        if sum(choices[i][0] > 0 for i in ids) >= 2
        and f.free(p[0] - 1, p[1] - 1, 3, 3)
        and not any(coverage(tech, e, {"x": p[0] + 0.5, "y": p[1] + 0.5}) for e in protected)
    }
    offers = menu(proto["module_slots"])
    while sites:
        best = None
        for (x, y), ids in sites.items():
            initial = sum(choices[i][0] for i in ids)
            if initial < prices["beacon"]:
                continue
            for price, gain, load in offers[1:]:
                benefit = initial - price - prices["beacon"]
                if benefit <= 0:
                    break
                useful = 0
                for i in ids:
                    n, s = loads[i]
                    option = cheapest(i, n + 1, round(s + gain, 6))
                    if option is None:
                        break
                    benefit -= option[0]
                    if benefit <= 0:
                        break
                    useful += option[0] < choices[i][0]
                else:
                    if useful >= 2:
                        rank = (round(benefit, 5), useful, -price, -x, -y)
                        if best is None or rank > best[0]:
                            best = rank, x, y, gain, load
        if best is None:
            break
        _, x, y, gain, load = best
        ids = sites[x, y]
        f.group = "power"
        f.place("beacon", x, y)
        equip(f.entities[-1], load)
        for i in ids:
            n, s = loads[i]
            loads[i] = (n + 1, round(s + gain, 6))
            choices[i] = cheapest(i, *loads[i])
        for a in range(x - 2, x + 3):
            for b in range(y - 2, y + 3):
                sites.pop((a, b), None)
    for i, e in enumerate(machines):
        equip(e, choices[i][1])


@cache
def _patterns(n, reach):
    # Machines with the same beacon incidence can use a common loadout.
    # Deduplicate coverage histograms before pricing all the local options.
    groups = {}
    for mask in range(1, 1 << n):
        hits = tuple(
            ((mask << reach >> i) & ((1 << (2 * reach + 1)) - 1)).bit_count() for i in range(n)
        )
        if not min(hits):
            continue
        signature = tuple(sorted(Counter(hits).items()))
        places = tuple(i for i in range(n) if mask >> i & 1)
        rank = (len(places), sum(a != b for a, b in zip(hits, reversed(hits), strict=True)), places)
        if signature not in groups or rank < groups[signature][0]:
            groups[signature] = rank, hits
    return groups


@cache
def _best_row(
    n, reach, base, feed, target, cap, profile, effect, local, transmit, beacon_cost, positions=None
):
    best = None
    for signature, ((amount, asym, places), hits) in _patterns(n, reach).items():
        if positions is not None and places != positions:
            continue
        for cost, gain, bload in transmit:
            if not gain:
                continue
            fixed = (beacon_cost + cost) * amount
            if best and fixed > best[0][0]:
                continue
            groups = []
            for k, count in signature:
                boost = k * profile[k - 1] * effect * gain
                opts = []
                for price, speed, load in local:
                    nominal = base * (1 + boost + speed)
                    available = min(160, 350 / feed, nominal)
                    if available >= 0.75 * target / n:
                        opts.append((count * price, count * nominal, count * available, load))
                groups.append(opts)
            for options in product(*groups):
                nominal = sum(entry[1] for entry in options)
                handled = sum(entry[2] for entry in options)
                if handled < target or nominal > cap:
                    continue
                raw = fixed + sum(entry[0] for entry in options)
                rank = (round(raw, 5), amount, asym, -handled)
                if best is None or rank < best[0]:
                    by_hit = {
                        key: entry[3] for (key, _), entry in zip(signature, options, strict=True)
                    }
                    best = rank, places, hits, bload, tuple(by_hit[h] for h in hits)
    if best is None:
        raise ValueError("No legal costed smelting row")
    return best[1:]


def price_smelters(f, bs, credits):
    """At each feasible width, compare complete beacon and furnace module bills."""
    from .plan import MARGIN
    from .rates import lane_rate

    tech = f.tech
    beacon = tech.entities["beacon"]
    furnace = tech.entities["electric-furnace"]
    prices = {k: raw_cost(raw_bill(tech, {k: 1})) for k in (*SPEED, "beacon")}
    allowed = speed_options(f)
    local = tuple(loadouts(tech, prices, furnace["module_slots"], allowed))
    tx = tuple(loadouts(tech, prices, beacon["module_slots"], allowed))
    reach = (int(beacon["supply_area_distance"]) + 2) // 3
    lane = lane_rate(tech)
    for b in bs.values():
        if not b.beacons:
            continue
        r = tech.recipes[b.key]
        feed = r["ingredients"][0]["amount"] / r["results"][0]["amount"]
        base = furnace["crafting_speed"] * 60 * r["results"][0]["amount"] / r["energy_required"]
        needed = sum(float(q) / credits.get(dst, 1) for dst, q in b.consumers.items())
        # Reserve the sites for a full-rate row first. Re-price each
        # machine and emitter at the adjusted demand without changing
        # the row's routing keepouts or beacon incidence.
        args = (
            float(min(lane, 2 * lane / feed)),
            tuple(beacon["profile"]),
            beacon["distribution_effectivity"],
            local,
            tx,
            prices["beacon"],
        )
        positions = _best_row(b.n, reach, base, feed, float(MARGIN * b.rate), *args)[0]
        b.beacons, b.hits, b.broadcast_load, b.local_load = _best_row(
            b.n, reach, base, feed, max(float(b.rate), float(MARGIN) * needed), *args, positions
        )


def share_pairs(f, banks):
    """Compare a shared transmitter between two directly inserting pairs.

    The 3x3 opening spans the two stages, so a single beacon can cover all
    four machines. Explore even counts and module mixes inside the previous
    width. Both sides of the handoff must sustain their share independently.
    """
    from .plan import MARGIN, items, speed

    tech = f.tech
    proto = tech.entities["beacon"]
    prices = {k: raw_cost(raw_bill(tech, {k: 1})) for k in (*SPEED, "beacon")}
    allowed = speed_options(f)
    transmit = loadouts(tech, prices, proto["module_slots"], allowed)

    @cache
    def local(k):
        return loadouts(tech, prices, tech.entities[f.types[k]].get("module_slots", 0), allowed)

    for b in banks.values():
        if not b.coupled or f.types[b.coupled] != "electric-furnace":
            continue
        stages = (b.key, b.coupled)
        if any(k in f.loadouts for k in stages):
            continue
        if not all(_receives(tech, f.types[k]) for k in stages):
            continue
        final = b.rate / items(f, b.key, "results")[b.key]
        transfer = final * items(f, b.key)[b.coupled]
        rates = (final, transfer / items(f, b.coupled, "results")[b.coupled])
        machine_cost = sum(raw_cost(raw_bill(tech, {f.types[k]: 1})) for k in stages)
        width = b.n * 3 + 2 * ((b.n - 1) // 5)
        best = None
        for n in range(2, b.n + 1, 2):
            if n // 2 * 9 > width or MARGIN * transfer / n > 480 or MARGIN * b.rate / n > 390:
                continue
            for price, gain, load in transmit[1:]:
                cost = machine_cost * n + n // 2 * (prices["beacon"] + price)
                packs = []
                for k, cycles in zip(stages, rates, strict=True):
                    target = float(MARGIN * cycles / n / speed(f, k, 0))
                    extra = gain * proto["distribution_effectivity"]
                    option = next((p for p in local(k) if p[1] + extra + 1 >= target - 1e-8), None)
                    if option is None:
                        break
                    cost += n * option[0]
                    packs.append(option[2])
                else:
                    choice = (cost, n, load, tuple(packs))
                    if best is None or choice < best:
                        best = choice
        if best:
            _, b.n, b.pair_broadcast, b.pair_load = best


def utilization(tech, entities):
    """Report receiver incidence separately from benefit after diminishing returns."""
    machines = [
        e
        for e in entities
        if e.get("recipe") or e["name"] in {"big-mining-drill", "electric-mining-drill"}
    ]
    beacons = [e for e in entities if e["name"] == "beacon"]
    hits = {id(e): [b for b in beacons if coverage(tech, e, b)] for e in machines}
    rows = []
    for b in beacons:
        targets = [e for e in machines if b in hits[id(e)]]
        marginal = sum(
            broadcast(tech, hits[id(e)]) - broadcast(tech, [a for a in hits[id(e)] if a is not b])
            for e in targets
        )
        rows.append(
            dict(
                x=b["x"],
                y=b["y"],
                receivers=len(targets),
                marginal_speed=round(marginal, 4),
                targets=[[e["x"], e["y"]] for e in targets],
            )
        )
    return dict(
        placements=rows,
        receivers=sum(bool(row) for row in hits.values()),
        average=sum(r["receivers"] for r in rows) / len(rows) if rows else 0,
        distribution=dict(Counter(e["receivers"] for e in rows)),
    )
