"""Discover clean, two-lane drill rows on a finite Nauvis survey."""

from dataclasses import dataclass
from math import ceil, floor

import numpy as np

from ...coverage import Coverage, existing_claims
from ..plan import RAW
from .routes import SPLIT, belt

STEPS = ((0, -1), (1, 0), (0, 1), (-1, 0))


def edge_offsets(keys, height):
    """Space eastbound terminals down the edge, measured from the bottom tile."""
    return {key: 1 - height + height * (i + 1) // (len(keys) + 1) for i, key in enumerate(keys)}


def inlet_spacing(keys, links):
    """The first pin needs one row. Leave extra room beside splitters."""
    spacing = dict.fromkeys(keys, 1)
    for a, b in zip(keys, keys[1:], strict=False):
        splitter = any(len(links.get("input/" + k, {}).get("consumers", {})) > 1 for k in (a, b))
        spacing[b] = 3 if splitter else 2
    return spacing


def outlet_spacing(keys, wide):
    """Leave side clearance around outlet pumps and merges."""
    spacing = dict.fromkeys(keys, 1)
    for a, b in zip(keys, keys[1:], strict=False):
        if a in wide or b in wide:
            spacing[b] = 3
    return spacing


def fit_column(columns, top, bottom, keys, legal, spacing):
    """Place a whole side at once. Move past a blockage without staggering pins."""
    offsets = edge_offsets(keys, bottom - top)
    for x in columns:
        # Find the last feasible row for each terminal, leaving room for all
        # later terminals. Then choose the closest feasible row to each target.
        last = {}
        y = bottom - 1
        for key in reversed(keys):
            while y >= top and not legal(key, x, y):
                y -= 1
            if y < top:
                break
            last[key] = y
            y -= spacing[key]
        else:
            y = top - 1
            result = {}
            for key in keys:
                first = top if not result else y + spacing[key]
                target = bottom - 1 + offsets[key]
                choices = sorted(range(first, last[key] + 1), key=lambda v: abs(v - target))
                y = next(v for v in choices if legal(key, x, v))
                result[key] = x, y
            return x, result
    raise ValueError("No clear edge fits the interface pins. Increase the floorplan height.")


def integral(mask):
    return np.pad(mask.cumsum(0).cumsum(1), ((1, 0), (1, 0)))


def area(prefix, x, y, w, h):
    """Sum half-open rectangles. Coordinates may be arrays of candidate origins."""
    return prefix[y + h, x + w] - prefix[y, x + w] - prefix[y + h, x] + prefix[y, x]


def drill_rate(tech, key):
    drill = tech.entities["big-mining-drill"]
    speed = 1 + tech.items["speed-module-3"]["effect"]["speed"] * drill["module_slots"]
    return 60 * drill["mining_speed"] * speed / tech.resources[key]["minable"]["mining_time"]


@dataclass(frozen=True)
class Row:
    x: int
    y: int
    direction: int
    pairs: int
    weakest: int
    rect: tuple
    drill: str = "big-mining-drill"

    def emit(self, f, bank, *, loads=None):
        """Both sides drop inward onto a single belt. Keep branch pins outside the drills."""
        x, y, d = self.x, self.y, self.direction
        dx, dy = STEPS[d]
        ax, ay = abs(dy), abs(dx)
        f.group = bank.key
        drill = self.drill
        box = f.tech.entities[drill]["collision_box"]
        step = ceil(box[1][0] - box[0][0])
        reach = step // 2 + 1
        # The full patch design has two drill slots at each drop. A light
        # request can omit the final slot and use cheaper speed modules.
        if loads is not None:
            from .economy import equip

            if len(loads) not in (2 * self.pairs, 2 * self.pairs - 1):
                raise ValueError("Drill loads do not match the selected collector")
        for i in range(self.pairs):
            for sign in (-1, 1):
                j = 2 * i + int(sign > 0)
                if loads is not None and j >= len(loads):
                    continue
                f.place(
                    drill,
                    x - i * step * dx + reach * sign * ax,
                    y - i * step * dy + reach * sign * ay,
                    STEPS.index((-sign * ax, -sign * ay)),
                    modules=f.tech.entities[drill]["module_slots"],
                )
                if loads is not None:
                    equip(f.entities[-1], loads[j])
        # A row against a cliff can otherwise enclose the entire power
        # footprint. Tunnel between two drops, leaving both drops intact.
        tunnels = {}
        for i in range(self.pairs):
            behind = -5 * i
            if (
                step == 5
                and self.pairs > 1
                and any(
                    not any(
                        f.free(
                            x + (behind + j) * dx + side * a * ax,
                            y + (behind + j) * dy + side * a * ay,
                        )
                        for j in range(-5, 6)
                        for a in range(6, 9)
                    )
                    for side in (-1, 1)
                )
            ):
                start = -5 * min(i, self.pairs - 2)
                tunnels.update({start - 4: "input", start - 3: None, start - 2: "output"})
        for i in range(-step * (self.pairs - 1), reach):
            if i not in tunnels or tunnels[i]:
                belt(f, x + i * dx, y + i * dy, d, bank.key, tunnels.get(i))
        u, v = x + reach * dx, y + reach * dy
        if len(bank.consumers) == 1:
            return [(u, v, d)]
        f.place(SPLIT, u + ax, v + ay, d, item=bank.key)
        return [(u + dx, v + dy, d), (u + dx + ax, v + dy + ay, d)]


class Survey:
    """Precompute land and drill-reach masks once for all candidates in a search."""

    def __init__(self, tech, terrain, blocked):
        self.radius = r = terrain["radius"]
        self.tech = tech
        self.solid = {}
        self.coverage = Coverage(terrain)
        occupied = self.coverage.mask()
        for x, y in blocked:
            if -r <= x < r and -r <= y < r:
                occupied[y + r, x + r] = 1
        self.land = integral(occupied)
        self.ore = np.zeros(occupied.shape, dtype=np.int64)
        claims = existing_claims(tech, terrain)
        for i, (key, points) in enumerate(terrain["resources"].items(), 1):
            if tech.resources.get(key, {}).get("category") == "basic-fluid":
                continue
            if not points:
                continue
            x, y, q = np.asarray(points, dtype=np.int64).T
            # The survey can return resources that only touch the boundary.
            inside = (x >= -r) & (x < r) & (y >= -r) & (y < r)
            x, y, q = x[inside], y[inside], q[inside]
            if self.coverage.partial:
                known = (self.coverage.tiles[y + r, x + r] & Coverage.UNKNOWN) == 0
                x, y, q = x[known], y[known], q[known]
                if not len(x):
                    continue
            if key in claims:
                # Leave claimed ore visible as foreign material to every drill,
                # including a new drill searching for the same mineral. Removing
                # it altogether would let nearby drills harvest it anyway.
                available = np.fromiter(
                    (p not in claims[key] for p in zip(x, y, strict=True)), bool, len(x)
                )
                self.ore[y[~available] + r, x[~available] + r] = -1
                x, y, q = x[available], y[available], q[available]
                if not len(x):
                    continue
            self.ore[y + r, x + r] = i
            if key in RAW:
                self.solid[key] = (i, x + r, y + r, q)
        self.centers = {}
        self.runs = {}

    def richness(self, key):
        if key in self.centers:
            return self.centers[key]
        if key not in self.solid:
            raise ValueError(f"No {key} in the loaded area")
        tag, x, y, q = self.solid[key]
        h = floor(self.tech.entities["big-mining-drill"]["resource_searching_radius"])
        n = 2 * h + 1
        # Every candidate covers some of the deposit under its 5x5 footprint.
        # A foreign solid anywhere in the full mining reach disqualifies it.
        amounts = np.zeros_like(self.ore)
        amounts[y, x] = q
        deposits = integral(amounts)
        foreign = (self.ore != 0) & (self.ore != tag)
        if self.coverage.partial:
            foreign |= (self.coverage.tiles & Coverage.UNKNOWN) != 0
        other = integral(foreign)
        center = np.zeros_like(self.ore)
        y, x = np.nonzero(
            deposits[5:, 5:] - deposits[:-5, 5:] - deposits[5:, :-5] + deposits[:-5, :-5]
        )
        x, y = x + 2, y + 2
        valid = (x >= h) & (y >= h) & (x < 2 * self.radius - h) & (y < 2 * self.radius - h)
        x, y = x[valid], y[valid]
        clean = area(other, x - h, y - h, n, n) == 0
        x, y = x[clean], y[clean]
        center[y, x] = area(deposits, x - h, y - h, n, n)
        self.centers[key] = center
        return center

    def candidates(self, key, pairs):
        """Enumerate both orientations and both output ends of every aligned drill row."""
        if (key, pairs) in self.runs:
            return self.runs[key, pairs]
        r = self.radius
        ore = self.richness(key)
        choices = []
        for d, (dx, dy) in enumerate(STEPS):
            ax, ay = abs(dy), abs(dx)
            # Start with all pairs on opposite sides of a straight belt.
            y, x = np.nonzero(ore)
            x, y = x + 3 * ax, y + 3 * ay
            span = 5 * (pairs - 1)
            left = np.minimum(x, x - span * dx) - 5 * ax - 2 * ay + min(0, 3 * dx)
            top = np.minimum(y, y - span * dy) - 5 * ay - 2 * ax + min(0, 3 * dy)
            w, h = (span + 8, 11) if dx else (11, span + 8)
            ok = (left >= 0) & (top >= 0) & (left + w <= 2 * r) & (top + h <= 2 * r)
            x, y, left, top = (a[ok] for a in (x, y, left, top))
            if not len(x):
                continue
            weakest = np.minimum.reduce(
                [
                    ore[y - 5 * i * dy + 3 * s * ay, x - 5 * i * dx + 3 * s * ax]
                    for i in range(pairs)
                    for s in (-1, 1)
                ]
            )
            good = (weakest > 0) & (area(self.land, left, top, w, h) == 0)
            choices.extend(
                zip(
                    (x[good] - r).tolist(),
                    (y[good] - r).tolist(),
                    [d] * int(good.sum()),
                    weakest[good].tolist(),
                    (left[good] - r).tolist(),
                    (top[good] - r).tolist(),
                    [w] * int(good.sum()),
                    [h] * int(good.sum()),
                    strict=True,
                )
            )
        if not choices:
            raise ValueError(f"No clean {pairs}×2 drill row for {key} within {r} tiles of spawn")
        self.runs[key, pairs] = np.asarray(choices, dtype=np.int64).T
        return self.runs[key, pairs]

    def rank(self, key, pairs, box, outlets):
        x, y, d, q, left, top, w, h = self.candidates(key, pairs)
        west, north, east, south = box
        valid = (left + w <= west) | (left >= east) | (top + h <= north) | (top >= south)
        for u, v in outlets:
            valid &= (left + w <= u) | (left > u + 1) | (top + h <= v) | (top > v)
        dx, dy = np.asarray(STEPS)[d].T
        u, v = x + 4 * dx, y + 4 * dy
        # Price distance to the core, wrong-way departures, and resource available
        # to the weakest drill. Remote giant deposits shouldn't dominate by volume.
        distance = np.maximum(0, np.maximum(west - u, u - east)) + np.maximum(
            0, np.maximum(north - v, v - south)
        )
        back = ((west + east - 2 * u) * dx + (north + south - 2 * v) * dy) < 0
        cost = (
            distance
            + 12 * back
            + 0.14 * (abs(u - (west + east) / 2) + abs(v - south))
            - 4 * np.log(q)
        )
        ids = np.flatnonzero(valid)
        ids = ids[np.argsort(cost[ids], kind="stable")]
        # Keep spatially distinct alternatives before capping the search. Otherwise
        # hundreds of one-tile shifts can crowd out the next usable deposit.
        bins = (
            (x[ids] + self.radius) // 4 * (self.radius * 2) + (y[ids] + self.radius) // 4
        ) * 4 + d[ids]
        _, first = np.unique(bins, return_index=True)
        ids = ids[np.sort(first)]
        return [
            Row(
                int(x[j]),
                int(y[j]),
                int(d[j]),
                pairs,
                int(q[j]),
                (int(left[j]), int(top[j]), int(left[j] + w[j]), int(top[j] + h[j])),
            )
            for j in ids[:512]
        ]

    def inlet_sites(
        self, inputs, fixed, box, outlets, *, tight=False, offsets=None, snap=False, links=None
    ):
        """Assign eastbound input terminals near the west edge, with a clear approach."""
        if not inputs:
            return {}
        r = self.radius
        west, top, east, bottom = box
        if tight:
            west += 3
        mask = np.diff(np.diff(self.land, axis=0), axis=1)
        # Before placement, the input tile can sit directly alongside
        # the production window. Final contacts follow the packed rows.
        reserve = west + (3 if snap else 0)
        mask[top + r : bottom + r, reserve + r : east + r] = 1
        for key, (x, y) in outlets.items():
            approach = 4 if key in self.tech.fluids else 2
            mask[y + r, max(0, x + r - approach) : x + r + 2] = 1
        inlets = dict(fixed)
        for x, y in fixed.values():
            mask[y + r - 1 : y + r + 2, x + r - 1 : x + r + 4] = 1
        # Compute legal locations for all 5x3 approaches in one pass. After
        # each choice only a small rectangle of other candidates conflicts.
        land = integral(mask)
        clear = land[3:, 5:] - land[:-3, 5:] - land[3:, :-5] + land[:-3, :-5] == 0
        auto = [k for k in inputs if k not in fixed]
        if snap:
            # The pin lies one tile in from its 5x3 approach rectangle.
            def legal(key, x, y):
                i, j = x + r - 1, y + r - 1
                return 0 <= i < clear.shape[1] and 0 <= j < clear.shape[0] and clear[j, i]

            try:
                _, pins = fit_column(
                    range(west - 1, west - 6, -1),
                    top + 1,
                    bottom - 4,
                    auto,
                    legal,
                    inlet_spacing(auto, links or {}),
                )
            except ValueError:
                return None
            return {**inlets, **pins}
        for i, key in enumerate(auto, 1):
            y, x = np.nonzero(clear)
            if not len(x):
                return None
            tx = west - (4 if tight else 6) + r - 1
            ty = top + (bottom - top) * i // (len(auto) + 1) + r - 1
            if offsets and key in offsets:
                ty = bottom - 5 + offsets[key] + r - 1
            j = np.argmin((x - tx) ** 2 + (y - ty) ** 2)
            a, b = int(x[j]), int(y[j])
            inlets[key] = (a - r + 1, b - r + 1)
            clear[max(0, b - 2) : b + 3, max(0, a - 4) : a + 5] = False
        return inlets

    def _edge_outlets(self, x, bottom, height, sinks, fixed, land):
        """Slide an obstructed port along the edge without moving the factory."""
        r = self.radius
        result = dict(fixed or {})
        auto = [key for key in sinks if key not in result]
        fluids = self.tech.fluids

        def legal(key, x, y):
            approach = 4 if key in fluids else 2
            if not -r + approach <= x < r - 2:
                return False
            if area(land, x + r - approach, y + r, approach + 2, 1):
                return False
            return not any(
                x - approach < u + 2
                and u - (4 if item in fluids else 2) < x + 2
                and abs(v - y) < (3 if key in fluids or item in fluids else 1)
                for item, (u, v) in result.items()
            )

        try:
            _, pins = fit_column(
                [x], bottom - height + 1, bottom + 1, auto, legal, outlet_spacing(auto, fluids)
            )
        except ValueError:
            return None
        result.update(pins)
        return {key: result[key] for key in sinks}

    def floors(
        self,
        west,
        bottom,
        width,
        height,
        clearance,
        sinks,
        *,
        fixed=None,
        center=None,
        nearest=False,
        input_pins=None,
        outlet_offsets=None,
        snap=False,
    ):
        """Try clean production windows near the requested origin, then expand outward."""
        r = self.radius
        pad = max(3, clearance)
        w, h = width + pad + 4, height + 5
        if max(w, h) > 2 * r:
            raise ValueError("Production window exceeds the map")
        if center is not None and not self.coverage.known(*center):
            self.coverage.require("Factory center", *center)
        if center is not None and not nearest and self.coverage.tiles is not None:
            self.coverage.require(
                f"Factory at center {tuple(center)}",
                center[0] - width // 2 - pad,
                center[1] - height // 2 - 1,
                w - (4 if snap and not clearance else 0),
                h,
            )
        land = self.land
        if input_pins:
            mask = np.diff(np.diff(land, axis=0), axis=1)
            for x, y in input_pins.values():
                mask[y + r - 1 : y + r + 2, x + r - 1 : x + r + 4] = 1
            land = integral(mask)
        outlet_land = land
        if fixed:
            mask = np.diff(np.diff(land, axis=0), axis=1)
            for key, (px, py) in fixed.items():
                approach = 4 if key in self.tech.fluids else 2
                mask[py + r, max(0, px + r - approach) : px + r + 2] = 1
            land = integral(mask)
        # Dedicated pins on a dry module may occupy the service margin.
        # Keep the terrain clearance, but test their approach rectangles
        # against the production body only, just as automatic pins do.
        terrain = self.land if not clearance else land
        # A snapped outlet only needs clearance along its individual row.
        # Keep the east-side search margin inside the survey, but allow a
        # neighboring obstruction there to slide the pin instead of the core.
        if snap and not clearance:
            terrain = terrain[:, :-4]
            w -= 4
        # The integer center is the central tile (east/south for even sizes).
        origin = (
            (west, bottom)
            if center is None
            else (center[0] - width // 2, center[1] + (height - 1) // 2)
        )

        def origins():
            # Check the requested tile first without sorting the whole map.
            # An otherwise clear body can still have an obstructed port.
            a, b = origin[0] + r - pad, origin[1] + r - height
            if (
                center is not None
                and 0 <= a < terrain.shape[1] - w
                and 0 <= b < terrain.shape[0] - h
                and not area(terrain, a, b, w, h)
                and not area(land, a + pad, b + 1, width, height)
            ):
                yield origin
            empty = terrain[h:, w:] - terrain[:-h, w:] - terrain[h:, :-w] + terrain[:-h, :-w]
            y, x = np.nonzero(empty == 0)
            if not clearance and (fixed or input_pins):
                clear = area(land, x + pad, y + 1, width, height) == 0
                y, x = y[clear], x[clear]
            x, y = x - r + pad, y - r + height
            priority = (x - origin[0]) ** 2 + (y - origin[1]) ** 2
            for i in np.argsort(priority, kind="stable"):
                if center is None or priority[i]:
                    yield int(x[i]), int(y[i])

        tried = []
        for u, v in origins():
            if center is not None and nearest and self.coverage.partial:
                target = (u + width // 2, v - (height - 1) // 2)
                if not self.coverage.blocked(*center) and not self.coverage.connected(
                    center, target
                ):
                    continue
            if any(abs(u - a) + abs(v - b) < 16 for a, b in tried):
                continue
            out = {k: (u + width + 14, oy + v - bottom) for k, (_, oy) in sinks.items()}
            if snap:
                out = self._edge_outlets(u + width, v, height, sinks, fixed, outlet_land)
                if out is None:
                    continue
            elif outlet_offsets:
                out = {key: (u + width + 2, v + offset) for key, offset in outlet_offsets.items()}
            if fixed:
                out.update(fixed)
                ports = [
                    (x - (4 if key in self.tech.fluids else 2), x + 2, y)
                    for key, (x, y) in out.items()
                ]
                if any(
                    y == v and left < right2 and left2 < right
                    for i, (left, right, y) in enumerate(ports)
                    for left2, right2, v in ports[i + 1 :]
                ):
                    continue
            if any(
                not (-r + approach <= a < r - 2 and -r <= b < r)
                or area(outlet_land, a + r - approach, b + r, approach + 2, 1)
                for key, (a, b) in out.items()
                for approach in [4 if key in self.tech.fluids else 2]
            ):
                continue
            if center is not None and not nearest and (u, v) != origin:
                nearby = u + width // 2, v - (height - 1) // 2
                raise ValueError(
                    f"The production window and pin approaches cannot fit at center {tuple(center)}. Nearest clear center is {nearby}."
                )
            yield u, v, (u - pad, v - height, u + width + 4, v + 5), out
            if center is not None:
                return
            tried.append((u, v))
            if len(tried) >= 20:
                return
        if center is not None:
            raise ValueError("No clear production window fits this size and the requested pins")

    @staticmethod
    def assign_rows(needs, menu):
        """Bounded backtracking, leaving one tile for power between adjacent rows."""
        order = sorted(needs, key=lambda k: (len(menu[needs[k]]), -needs[k][1], k))
        selected = {}
        budget = 3000

        def assign(index):
            nonlocal budget
            if index == len(order):
                return True
            key = order[index]
            for row in menu[needs[key]]:
                left, top, right, bottom = row.rect
                if any(
                    left <= x2 and right >= x1 and top <= y2 and bottom >= y1
                    for x1, y1, x2, y2 in (other.rect for other in selected.values())
                ):
                    continue
                budget -= 1
                if budget < 0:
                    break
                selected[key] = row
                if assign(index + 1):
                    return True
                del selected[key]
            return False

        return selected if assign(0) else None

    def bind(self, f, banks, west, bottom, width, height, clearance):
        sources = [b for b in banks.values() if b.key in RAW]
        needs = {
            b.id: (b.key, ceil(float(b.rate) * 1.18 / (2 * drill_rate(self.tech, b.key))))
            for b in sources
        }
        # Resolve scarce and high-rate rows first, with bounded backtracking when a
        # locally attractive site would strand another collector.
        for u, v, box, out in self.floors(west, bottom, width, height, clearance, f.outlets):
            menu = {k: self.rank(*k, box, out.values()) for k in dict.fromkeys(needs.values())}
            selected = self.assign_rows(needs, menu)
            if selected is not None:
                f.outlets = out
                f.origin = u, v
                f.discovery = []
                pins = {}
                for source in sources:
                    row = selected[source.id]
                    pins[source.id] = row.emit(f, source)
                    f.discovery.append(
                        dict(
                            key=source.key,
                            bank=source.id,
                            x=row.x,
                            y=row.y,
                            direction=row.direction,
                            drills=2 * row.pairs,
                            demand=float(source.rate),
                            weakest=row.weakest,
                            capacity=2 * row.pairs * drill_rate(self.tech, source.key),
                        )
                    )
                return pins
        raise ValueError(
            "Could not fit disjoint mining rows and a clear production area on the map"
        )
