"""Transport budgets for beaconed banks. Units are unstacked items per minute."""

from fractions import Fraction
from itertools import combinations
from math import ceil

from ...equipment import effect
from ..policy import beacon_mode, speed_bonus


def lane_rate(tech):
    # speed in tiles/tick, four unstacked items per lane per tile
    return Fraction(str(tech.entities["turbo-transport-belt"]["speed"])) * 3600 * 4


def multipliers(tech, n, effect=None):
    beacon = tech.entities["beacon"]
    base = tech.entities["electric-furnace"]["module_slots"]
    if effect is None:
        effect = Fraction(str(tech.items["speed-module-3"]["effect"]["speed"]))
    broadcast = effect * beacon["module_slots"] * Fraction(str(beacon["distribution_effectivity"]))
    return [1 + effect * base] + [
        1 + effect * base + broadcast * i * Fraction(str(beacon["profile"][i - 1]))
        for i in range(1, n + 1)
    ]


def smelting(f, b, margin):
    """Compare placements using actual coverage, belt lanes and inserter loads."""
    recipe = f.tech.recipes[b.key]
    furnace = f.tech.entities[f.types[b.key]]
    base = Fraction(str(furnace["crafting_speed"])) * 60 / Fraction(str(recipe["energy_required"]))
    feed = recipe["ingredients"][0]["amount"]
    out = recipe["results"][0]["amount"]
    lane = lane_rate(f.tech)
    # Drills can load both sides. All product arms face one side of the belt.
    target = margin * b.rate
    cap = min(lane, 2 * lane * out / feed)
    if target > cap:
        raise ValueError(f"Unsatisfied transport cut {b.id}")
    coverage = int((f.tech.entities["beacon"]["supply_area_distance"] + 2) // 3)
    boosts = (
        [1 + effect(f.tech, f.loadouts[b.key], "speed")]
        if b.key in f.loadouts
        else multipliers(f.tech, 2 * coverage + 1, speed_bonus(f))
    )
    # Conservative budgets for researched bulk pickups and long-arm drops.
    potential = [min(base * m * out, Fraction(350 * out, feed), Fraction(160)) for m in boosts]
    # Use the fewest beacons for the first feasible width. Prefer uniform
    # coverage so that no single arm becomes the critical path.
    fanout = ceil(2 * (len(b.consumers) - 1) / 3)
    minimum = max(ceil(target / max(potential)), fanout)
    plain = max(ceil(target / potential[0]), fanout)
    limit = min(15, plain) if b.key not in f.loadouts and beacon_mode(f) != "off" else 0
    for n in range(minimum, limit + 1):
        candidates = []
        for k in range(1, n + 1):
            for placements in combinations(range(n), k):
                mask = sum(1 << j for j in placements)
                hit = [
                    ((mask << coverage >> j) & ((1 << (coverage * 2 + 1)) - 1)).bit_count()
                    for j in range(n)
                ]
                if not min(hit):
                    continue
                rates = [potential[i] for i in hit]
                actual = sum(rates)
                if actual < target or sum(base * boosts[h] * out for h in hit) > cap:
                    continue
                candidates.append(((max(hit), sum(h * h for h in hit), -actual), placements, hit))
            if candidates:
                _, b.beacons, b.hits = min(candidates)
                b.n = n
                return
    # No transmitter is needed for an ordinary row. Leave just one tile
    # behind its machines for power and reprice the speed slots in provision().
    b.n = plain
    b.low = -2
