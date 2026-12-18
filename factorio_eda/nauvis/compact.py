"""Pack irregular fluid rows, mirrored production cells and ordered science belts."""

from copy import copy
from dataclasses import dataclass
from functools import cache
from itertools import combinations
from math import ceil

from .cell import fill_cells
from .pipes import manifold, oil_field, plumb
from .plan import OUTLET_X, OUTLET_Y, SCIENCES
from .sizing import CAPACITY, HEIGHT, WIDTH
from .utilities import utilities

# One parallel southbound turn per output. No belt crosses another.
RIGHT = OUTLET_X - len(SCIENCES)


@dataclass(frozen=True)
class Floorplan:
    left: int
    top: int
    right: int
    bottom: int
    reverse: bool
    wet_y: int
    sites: tuple
    sciences: tuple
    heights: dict

    @property
    def area(self):
        return (self.right - self.left) * (self.bottom - self.top)


def profile(f, reverse):
    """Measure the actual rows in local coordinates before binding to the map."""
    scratch = copy(f)
    scratch.coverage = None
    scratch.occupied, scratch.blocked, scratch.entities = set(), set(), []
    columns, _ = manifold(scratch, 0, 0, tight=True, reverse=reverse)
    outline = [max(columns.values()) + 1] * (1 + max(y for _, y in scratch.occupied))
    for x, y in scratch.occupied:
        outline[y] = max(outline[y], x + 1)
    return outline


def alignments(outline, pitch):
    """Slide the shorter bank past the taller one, keeping both ends enclosed."""
    # Put one charging repeat between two smaller repeats. Adjacent
    # charging bands are 32 tiles apart within the same logistics network.
    period = (10, 12, 10) if pitch == 10 else (pitch,)
    steps = []
    while sum(steps) < len(outline) or len(steps) < len(SCIENCES):
        steps.append(period[len(steps) % len(period)])
    for sizes in (steps[:-1], steps):
        if len(sizes) < len(SCIENCES):
            continue
        height = max(len(outline), sum(sizes))
        for offset in range(height - len(outline) + 1):
            wet = [0] * offset + outline + [0] * (height - len(outline) - offset)
            for dy in range(height - sum(sizes) + 1):
                bands = [dy + sum(sizes[:i]) for i in range(len(sizes))]
                cuts = [max(wet[i : i + h]) for i, h in zip(bands, sizes, strict=True)]
                yield offset, wet, bands, cuts, sizes


def search(f, blocks, *, south):
    """Fit the production rectangle between the well field and output pins."""
    pitch = f.tuning.cell_height
    wells = oil_field(f)
    if not wells:
        raise ValueError("No reachable oil well")
    # Keep the upper water feed within the latitude of the oil field.
    north = min(y - 2 for _, _, y in wells[:7])
    west = max(x + 3 for _, x, _ in wells)
    widths = [3 * f.count[k] for k in SCIENCES]
    best = score = None
    obstacles = [
        (x, y) for x, y in f.blocked | f.occupied if west <= x < RIGHT and north <= y < south
    ]
    profiles = {rev: profile(f, rev) for rev in (False, True)}

    @cache
    def wet_clear(left, top, reverse):
        outline = profiles[reverse]
        return not any(
            left <= x < left + outline[y - top]
            for x, y in obstacles
            if top <= y < top + len(outline)
        )

    @cache
    def open_band(x, y, w, h):
        return f.free(x, y, w, h)

    @cache
    def band(y, cut, row_width, h):
        edge = RIGHT - row_width
        if row_width and not open_band(edge, y, row_width, h):
            return None
        # Grow west from the outputs. A site's threshold is the minimum
        # district width needed to clear the fluid rows in this band.
        return [
            (RIGHT - x + cut, x, y)
            for x in range(edge - WIDTH, west + cut - 1, -WIDTH)
            if open_band(x, y, WIDTH, h)
        ]

    @cache
    def exit_clear(i, y):
        target, bend = OUTLET_Y[i], OUTLET_X - 1 - i
        return (
            y <= target
            and f.free(RIGHT, y, bend - RIGHT + 1, 1)
            and f.free(bend, y, 1, target - y + 1)
            and f.free(bend, target, OUTLET_X - bend + 1, 1)
        )

    for reverse, outline in profiles.items():
        for offset, wet, bands, cuts, sizes in alignments(outline, pitch):
            height = len(wet)
            for indices in combinations(range(len(bands)), len(widths)):
                sci = dict(zip(indices, widths, strict=True))
                required = max(max(outline), max(cuts[i] + w for i, w in sci.items()))
                for bottom in range(south, north + height + 3 - offset - 1, -1):
                    top = bottom - height
                    ys = tuple(top + bands[i] for i in indices)
                    if not all(exit_clear(i, y + 6) for i, y in enumerate(ys)):
                        continue
                    options = [
                        band(top + dy, cuts[i], sci.get(i, 0), sizes[i])
                        for i, dy in enumerate(bands)
                    ]
                    if None in options:
                        continue
                    slots = sorted(p for row in options for p in row)
                    if len(slots) < blocks:
                        continue
                    # The kth threshold is the narrowest placement with
                    # enough room for k disjoint cells. If terrain obstructs
                    # the wet bank, move it west without moving those cells.
                    minimum = max(required, slots[blocks - 1][0])
                    run = sum(v - y - 6 for v, y in zip(OUTLET_Y, ys, strict=True))
                    for width in range(minimum, RIGHT - west + 1):
                        rank = (
                            width * height + f.tuning.route_weight * run,
                            run,
                            -bottom,
                            width,
                        )
                        if score and rank >= score:
                            break
                        left = RIGHT - width
                        if not wet_clear(left, top + offset, reverse):
                            continue
                        sites = tuple((x, y) for needed, x, y in slots if needed <= width)
                        best = Floorplan(
                            left,
                            top,
                            RIGHT,
                            bottom,
                            reverse,
                            top + offset,
                            sites,
                            ys,
                            {top + dy: h for dy, h in zip(bands, sizes, strict=True)},
                        )
                        score = rank
                        break
    if best is None:
        raise ValueError("No compact production rectangle fits the loaded area")
    return best


def science_rows(f, plan):
    for i, (key, y) in enumerate(zip(SCIENCES, plan.sciences, strict=True)):
        f.group = key
        start = plan.right - 3 * f.count[key]
        for x in range(start, plan.right, 3):
            f.machine(key, x + 1, y + 3, "belt")
        for x in range(start, plan.right, 14):
            f.place("substation", min(x + 6, plan.right - 1), y + 9)
            if plan.heights[y] >= 11 and x + 13 <= plan.right:
                f.place("roboport", x + 11, y + 9)
        target = OUTLET_Y[i]
        bend = OUTLET_X - 1 - i
        for x in range(start, bend):
            f.place("transport-belt", x, y + 6, 1)
        for v in range(y + 6, target):
            f.place("transport-belt", bend, v, 2)
        for x in range(bend, OUTLET_X + 1):
            f.place("transport-belt", x, target, 1)
        f.sinks.append(dict(name=key, x=OUTLET_X, y=target))


def charging(f, plan):
    # Add capacity along the smelter edge and around active extraction sites.
    for x in range(plan.left + 2, plan.right - 1, 5):
        yield x, plan.bottom + 2
    drills = [(e["x"], e["y"]) for e in f.entities if e["name"] == "big-mining-drill"]
    for y in range(int(min(v for _, v in drills)) - 16, int(max(v for _, v in drills)) + 1, 12):
        for x in range(
            int(min(u for u, _ in drills)) - 16, int(max(u for u, _ in drills)) + 17, 12
        ):
            if any(max(abs(x - u), abs(y - v)) < 18 for u, v in drills):
                yield x, y

    if f.tuning.cell_height < HEIGHT:
        # Fill spare corners inside the production rectangle, starting at
        # islands furthest from an existing charger. Never open a new aisle.
        ports = [(e["x"], e["y"]) for e in f.entities if e["name"] == "roboport"]
        holes = [
            (x, y)
            for y in range(plan.top + 2, plan.bottom - 1)
            for x in range(plan.left + 2, plan.right - 1)
            if f.free(x - 2, y - 2, 4, 4)
        ]

        def nearest(x, y):
            return min((x - u) ** 2 + (y - v) ** 2 for u, v in ports)

        holes.sort(key=lambda p: nearest(*p), reverse=True)
        for x, y in holes:
            if len(ports) >= ceil(f.tuning.fleet / 29):
                break
            if nearest(x, y) >= 36 and f.free(x - 2, y - 2, 4, 4):
                yield x, y
                ports.append((x, y))


def pack(f):
    recipes = f.tuning.solid_recipes(f)
    blocks = ceil(sum(f.count[k] for k in recipes) / CAPACITY)
    plan = search(f, blocks, south=f.tuning.south_limit)
    plumb(f, plan.left, plan.wet_y, tight=True, reverse=plan.reverse)
    science_rows(f, plan)
    drills = [e for e in f.entities if e["name"] == "big-mining-drill"]
    cx = sum(e["x"] for e in drills) / len(drills)
    cy = sum(e["y"] for e in drills) / len(drills)
    sites = sorted(
        plan.sites,
        key=lambda p: abs(p[0] + WIDTH / 2 - cx) + abs(p[1] + f.tuning.cell_height / 2 - cy),
    )
    if f.tuning.cell_height == HEIGHT:
        f.tuning.fill(f, sites, recipes)
    else:
        fill_cells(f, sites, recipes, plan.heights)
    utilities(f, infill=charging(f, plan))
    return plan
