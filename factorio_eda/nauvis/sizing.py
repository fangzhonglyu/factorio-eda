"""Equipment and packing decisions for the site-specific Nauvis backend."""

from dataclasses import dataclass
from fractions import Fraction
from math import ceil

from .plan import SCIENCES

WIDTH, HEIGHT, CAPACITY = 18, 14, 12
SPEED = (None, "speed-module", "speed-module-2", "speed-module-3")


@dataclass(frozen=True)
class Tuning:
    beacon: int = 1
    local: int = 1
    wet: int = 1
    drill: int = 2
    reserve: int = 160
    fast_limit: int = 115
    spacing: int = 24
    fleet: int = 5200
    origin: int = -56
    pipe_min: int = 0
    pack_bounds: bool = False
    compact: bool = False
    south_limit: int = 0
    cell_height: int = 14
    utility_height: int = 4
    buffer_seconds: int = 60
    route_weight: int = 0

    def __post_init__(self):
        if self.cell_height not in (10, 12, 14) or self.utility_height not in (2, 4):
            raise ValueError("Unsupported production or utility height")
        if self.buffer_seconds <= 0 or self.route_weight < 0:
            raise ValueError("Invalid stock or routing policy")

    @staticmethod
    def modules(tier, n=2):
        return {"modules": n, "module": SPEED[tier]} if tier else {"modules": 0}

    def robots_per_port(self, f):
        return ceil(self.fleet / sum(e["name"] == "roboport" for e in f.entities))

    def size(self, f):
        def boost(tier):
            return Fraction(str(f.tech.items[SPEED[tier]]["effect"]["speed"])) if tier else 0

        # Each slot is reached by at least one beacon in the shared aisle.
        shared = (
            2
            * boost(self.beacon)
            * Fraction(str(f.tech.entities["beacon"]["distribution_effectivity"]))
        )
        for name, load in f.cycles.items():
            if name in SCIENCES or f.fluid(name):
                continue
            r = f.tech.recipes[name]
            speed = Fraction(str(f.tech.entities[f.types[name]]["crafting_speed"]))
            capacity = (
                load
                * Fraction(str(r["energy_required"]))
                / (60 * speed * (1 + 2 * boost(self.local) + shared))
            )
            handling = max(
                sum(x["amount"] for x in r[side] if x["type"] == "item")
                for side in ("ingredients", "results")
            )
            f.count[name] = ceil(max(capacity * self.reserve / 100, load * handling / 200))

    @staticmethod
    def solid_recipes(f):
        return sorted(
            (k for k in f.count if k not in SCIENCES and not f.fluid(k)),
            key=lambda k: (-f.count[k], k),
        )

    def pack(self, f):
        # Two rows flank a four-tile utility aisle. Reflect arms outwards.
        candidates = []
        for x in range(-215, 29, WIDTH):
            for y in range(self.origin, 153, HEIGHT):
                if f.free(x, y, WIDTH, HEIGHT):
                    candidates.append((abs(x + 84) + abs(y + 4), x, y))
        recipes = self.solid_recipes(f)
        if self.pack_bounds:
            # Each disjoint cell holds twelve machines. The kth smallest
            # south edge gives the tightest height for this grid alignment.
            n = ceil(sum(f.count[k] for k in recipes) / CAPACITY)
            if len(candidates) < n:
                raise ValueError("No free production sites")
            fixed_bottom = max(y for _, y in f.occupied) + 1
            cutoff = max(fixed_bottom, sorted(y + HEIGHT for _, _, y in candidates)[n - 1])
            candidates = [p for p in candidates if p[2] + HEIGHT <= cutoff]
        candidates.sort(reverse=True)
        self.fill(f, ((x, y) for _, x, y in reversed(candidates)), recipes)

    def fill(self, f, sites, recipes):
        """Bind machine counts to sites in placement order."""
        sites = iter(sites)
        slots = []
        for key in recipes:
            f.group = key
            for _ in range(f.count[key]):
                if not slots:
                    x, y = next(sites, (None, None))
                    if x is None:
                        raise ValueError("No free production sites")
                    f.place("substation", x + 9, y + 7)
                    f.place("roboport", x + 6, y + 7)
                    if self.beacon:
                        for offset in (2, 13):
                            f.place("beacon", x + offset, y + 7, **self.modules(self.beacon))
                    slots = [
                        (x + 1 + i * 3, y + j, side)
                        for j, side in ((10, "south"), (3, "row"))
                        for i in range(6)
                    ]
                f.machine(key, *slots.pop())
