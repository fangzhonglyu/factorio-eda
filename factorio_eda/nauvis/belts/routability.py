"""Cheap pin, channel and electric-site checks before detailed routing."""

from collections import Counter
from functools import cache
from math import floor

from ...coverage import unavailable
from ...optimization import footprint
from .path import STEPS, _existing, _Grid
from .power import POLE, critical_sites
from .routes import UG


def power_windows(f):
    """Tile ranges from which one medium pole can supply each electric footprint."""
    radius = floor(f.tech.entities[POLE]["supply_area_distance"])
    fixed = {(floor(e["x"]), floor(e["y"])) for e in f.entities if e["name"] == POLE}
    for e in f.entities:
        if f.tech.entities[e["name"]].get("energy_source", {}).get("type") != "electric":
            continue
        w, h = footprint(f.tech, e["name"], e["direction"])
        x, y = int(e["x"] - w / 2), int(e["y"] - h / 2)
        if not any(
            x - radius <= a < x + w + radius and y - radius <= b < y + h + radius for a, b in fixed
        ):
            yield e, range(x - radius, x + w + radius), range(y - radius, y + h + radius)


def estimate(f, nets, *, pitch=8):
    """Estimate surface and tunnel pressure, pole scarcity and terminal legality."""
    if not 2 <= pitch <= 32:
        raise ValueError("Congestion bin pitch must be 2–32 tiles")
    nets = tuple(nets)
    reach = f.tech.entities[UG]["max_distance"]
    endpoints = Counter(p for n in nets for p in {n.start[:2], n.end[:2]})
    obstacles = f.occupied | f.blocked
    blocked_pins = {
        p for p, count in endpoints.items() if p in obstacles or unavailable(f, *p) or count > 1
    }
    blocked = obstacles | endpoints.keys()
    protected = critical_sites(f, nets)
    tight, missing = 0, []
    for e, xs, ys in power_windows(f):
        free = sum((i, j) not in blocked and not unavailable(f, i, j) for i in xs for j in ys)
        if not free:
            missing.append([floor(e["x"]), floor(e["y"])])
        if free <= min(len(xs), len(ys)):
            tight += 1
    issues = []
    if missing:
        issues.append(f"{len(missing)} electric consumers have no open pole site")
    if nets:
        # Use exactly the router's checks for cross-item feeds and directed
        # pin conflicts, including side-loaded parallel output collectors.
        try:
            _Grid(f, nets, 1)
        except ValueError as err:
            issues.append(str(err))
    _, incoming, buried = _existing(f, reach)
    blocked.update(incoming)
    for n in nets:
        # Flag enclosed pins that have no legal first surface step or
        # straight underground landing, before invoking the A* search.
        for pin, direction, tunnel, turn in (
            (n.start, 1, n.tunnel_start, n.flexible_start),
            (n.end, -1, n.tunnel_end, not n.straight_end),
        ):
            x, y, d = pin
            other = n.end if direction == 1 else n.start
            if (x, y) == other[:2] or d not in range(4):
                continue
            for heading in (d, (d + 1) % 4, (d - 1) % 4) if turn else (d,):
                dx, dy = STEPS[heading]
                p = x + direction * dx, y + direction * dy
                if p == other[:2] or (p not in blocked and not unavailable(f, *p)):
                    break
            else:
                dx, dy = STEPS[d]
                landing = False
                for step in range(0, reach + 1 if tunnel else 0):
                    p = x + direction * dx * step, y + direction * dy * step
                    if (*p, d % 2) in buried or unavailable(f, *p):
                        break
                    if step >= 2 and (p == other[:2] or p not in blocked):
                        landing = True
                        break
                if not landing:
                    blocked_pins.add((x, y))
    if blocked_pins:
        issues.append(f"{len(blocked_pins)} pins are blocked, duplicated or enclosed")
    # Project each terminal's own route through its reserved endpoint.
    from .congestion import forecast

    guard = (protected | f.sockets) - endpoints.keys()
    metrics = forecast(f, nets, pitch, (blocked | guard) - endpoints.keys(), buried, reach, guard)
    return dict(
        nets=len(nets),
        **metrics,
        power_sites=[list(p) for p in sorted(protected)],
        blocked_power=missing,
        tight_power=tight,
        blocked_pins=[list(p) for p in sorted(blocked_pins)],
        issues=issues,
    )


def legalize(f, bs, sites, west, width, bottom, *, mines=None, radius=3):
    """Nudge a dry row away from a blocked footprint, terminal or tight seam.

    Keep each row intact. The two outer columns allow one free routing terminal
    on each side. Wet blocks stay aligned to their fluid headers. The search
    never moves a user pin, crosses a shelf or expands the requested width.
    """
    from dataclasses import replace

    from .mosaic import bank_width, bounds

    if not hasattr(f, "repairs"):
        f.repairs = []
    sites = dict(sites)
    plan = getattr(f, "extraction", {})
    fixed = plan.get("fixedOutputs", []) if plan.get("snap") else f.outlets
    blocked = f.blocked | {f.outlets[key] for key in fixed}
    # The floorplan can propose mobile extraction. The provisional drill
    # positions inform wirelength, but must not compete with final equipment.
    if not getattr(f, "extraction", {}).get("provisional"):
        blocked.update(f.occupied)
        blocked.update(p[:2] for entries in (mines or {}).values() for p in entries)

    def box(key, site):
        bank = bs[key]
        lo, hi = bounds(bank)
        extra = 3 if bank.pair else 0
        left = site.left - extra
        top = site.center + (lo if site.flip == 1 else -hi)
        return left, top, site.left + bank_width(bank) + extra, top + hi - lo + 1

    rectangles = {k: box(k, site) for k, site in sites.items()}
    north = min((rect[1] for rect in rectangles.values()), default=bottom)

    def bad(key, rect):
        x, y, u, v = rect
        if x < west or u > west + width or y < north or v - 1 > bottom:
            return True
        if any(
            k != key and x < c + 2 and u + 2 > a and y < d and v > b
            for k, (a, b, c, d) in rectangles.items()
        ):
            return True
        if getattr(f, "coverage", None) and not f.coverage.contains(x - 1, y, u - x + 2, v - y):
            return True
        return any((i, j) in blocked for i in range(x - 1, u + 1) for j in range(y, v))

    offsets = sorted(
        (abs(i) + abs(j), abs(j), i, j)
        for i in range(-radius, radius + 1)
        for j in range(-radius, radius + 1)
        if 0 < abs(i) + abs(j) <= radius
    )
    for key, site in sites.items():
        if f.fluid(bs[key].key) or not bad(key, rectangles[key]):
            continue
        for _, _, dx, dy in offsets:
            candidate = replace(site, left=site.left + dx, center=site.center + dy)
            rect = box(key, candidate)
            if not bad(key, rect):
                sites[key] = candidate
                rectangles[key] = rect
                f.repairs.append(
                    dict(
                        kind="row",
                        x=site.left,
                        y=site.center,
                        dx=dx,
                        dy=dy,
                        detail=f"Shifted {key} to clear equipment and terminal access",
                    )
                )
                break
    return sites


def legal_contacts(f, bs, sites, ports, mines, west, inset):
    """Use the real emitter to legalize row bodies and their individual pins.

    Stage candidates on an empty board. Only accepted coordinates and contact
    choices are published, so rejected trials never change the observer log.
    """
    from copy import copy
    from dataclasses import replace

    from .mosaic import bank_width, bounds, stage
    from .path import Net

    if not hasattr(f, "repairs"):
        f.repairs = []
    width = f.window_width
    reach = f.tech.entities[UG]["max_distance"]
    occupied = f.occupied | f.blocked | set(f.outlets.values())
    direct = getattr(f, "extraction", {}).get("directInputs", [])
    fixed_pins = {p[:2] for key, group in mines.items() if key not in direct for p in group}
    occupied.update(fixed_pins)
    _, incoming, buried = _existing(f, reach)
    occupied.update(incoming)
    wet = {k for k in sites if f.fluid(bs[k].key)}
    north = min(
        site.center + (bounds(bs[k])[0] if site.flip == 1 else -bounds(bs[k])[1])
        for k, site in sites.items()
    )
    if wet and inset and not f.external_refinery and "advanced-oil-processing" in f.cycles:
        occupied.update((i, j) for i in range(west, west + 35) for j in range(north, north + 27))

    @cache
    def stamp(key, flip, out, inputs):
        # Include splitters, paired input elbows, future beacon sockets and
        # dead belt exits. Compute each orientation once and translate it.
        job = copy(f)
        job.entities = []
        job.occupied = set()
        job.blocked = set()
        job.coverage = None
        job.sockets = set()
        origin = replace(sites[key], left=0, center=0, flip=flip)
        emitted, received, _ = stage(job, replace(bs[key]), origin, out, dict(inputs))
        _, feeds, _ = _existing(job, reach)
        contact = [(*p, 1) for p in emitted] + [(*p, -1) for p in received.values()]
        body = job.occupied | job.sockets
        claims = body | {(x, y) for x, y, _, _ in contact}
        if len(claims) != len(body) + len(contact):
            raise ValueError(f"Internal terminal collision in {key}")
        return claims, set(feeds) - claims, contact, received

    def geometry(key, site, orientation):
        out, inputs = orientation
        body, exits, pins, received = stamp(key, site.flip, out, tuple(inputs.items()))
        x, y = site.left, site.center
        return (
            {(x + i, y + j) for i, j in body},
            {(x + i, y + j) for i, j in exits},
            [(x + i, y + j, d, s) for i, j, d, s in pins],
            {item: (x + i, y + j, d) for item, (i, j, d) in received.items()},
        )

    used = Counter()
    exits = Counter()
    layouts = {}

    def update(key, layout):
        layouts[key] = layout
        used.update(layout[0])
        exits.update(layout[1])

    for k, site in sites.items():
        update(k, geometry(k, site, ports[k]))

    def blocked_pin(pin, body, ends):
        x, y, d, sign = pin

        def free(a, b):
            p = a, b
            return (
                p not in occupied
                and not unavailable(f, a, b)
                and not used[p]
                and not exits[p]
                and p not in body
                and p not in ends
            )

        for heading in (d, (d - 1) % 4, (d + 1) % 4):
            dx, dy = STEPS[heading]
            if free(x + sign * dx, y + sign * dy):
                return False
        dx, dy = STEPS[d]
        for distance in range(reach + 1):
            u, v = x + sign * dx * distance, y + sign * dy * distance
            if (u, v, d % 2) in buried or unavailable(f, u, v):
                break
            if distance >= 2 and free(u, v):
                return False
        return True

    def valid(layout):
        body, ends, pins, _ = layout
        if not body.isdisjoint(occupied) or any(used[p] or unavailable(f, *p) for p in body):
            return False
        if any(exits[x, y] or blocked_pin((x, y, d, s), body, ends) for x, y, d, s in pins):
            return False
        return True

    def alternatives(k, site, orientation):
        # Try alternative contacts and reflection first. If a mine or a cliff
        # obstructs a whole row, slide within the shelf instead of repacking.
        out, inputs = orientation
        yield site, (-out, inputs)
        for item in inputs:
            reverse = {
                name: (-d if name == item or item in bs[k].pair and name in bs[k].pair else d)
                for name, d in inputs.items()
            }
            yield site, (out, reverse)
        if getattr(f, "row_lock", None):
            return
        lo, hi = bounds(bs[k])
        mirrored = replace(site, flip=-site.flip, center=site.center + site.flip * (lo + hi))
        yield mirrored, orientation
        for distance in range(1, width):
            for shift in (distance, -distance):
                x = site.left + shift
                extra = 3 if bs[k].pair else 0
                if x - extra < west or x + bank_width(bs[k]) + extra > west + width:
                    continue
                yield replace(site, left=x), orientation

    moved = False
    for _ in range(3):
        changed = False
        for k in sites:
            if k in wet:
                continue
            old = layouts[k]
            used.subtract(old[0])
            exits.subtract(old[1])
            if not valid(old):
                site = sites[k]
                for candidate, orientation in alternatives(k, site, ports[k]):
                    proposed = geometry(k, candidate, orientation)
                    if valid(proposed):
                        dx, dy = candidate.left - site.left, candidate.center - site.center
                        sites[k] = candidate
                        ports[k] = orientation
                        old = proposed
                        changed = True
                        moved |= site != candidate
                        detail = (
                            "Moved row"
                            if dx
                            else "Reflected row"
                            if site != candidate
                            else "Reversed terminal side"
                        )
                        f.repairs.append(
                            dict(
                                kind="row" if site != candidate else "pin",
                                x=site.left,
                                y=site.center,
                                dx=dx,
                                dy=dy,
                                detail=f"{detail} on {k} for physical clearance",
                            )
                        )
                        break
            update(k, old)
        if not changed:
            break

    # Adjacent, parallel contacts can each have a free step yet point
    # into a closed channel. Probe short single-output connections in a
    # bounded window before committing the orientation of their belts.
    def reachable(layout, target):
        pin = layout[2][0][:3]
        leg = Net("probe", pin, target, tunnel_start=True, tunnel_end=True, flexible_start=True)
        probe = copy(f)
        probe.entities = []
        probe.blocked = occupied
        probe.occupied = (
            {p for p, n in used.items() if n > 0}
            | {p for p, n in exits.items() if n > 0}
            | layout[0]
            | layout[1]
        ) - {pin[:2], target[:2]}
        budget = [3072]
        grid = _Grid(probe, [leg], margin=12)
        result = grid.find(leg, 0, 12, budget=budget)
        return True if result else (None if not budget[0] else False)

    for k, site in sites.items():
        bank = bs[k]
        if k in wet or len(bank.consumers) != 1:
            continue
        dst = next(iter(bank.consumers))
        if dst not in sites:
            continue
        target = layouts[dst][3][bank.key]
        old = layouts[k]
        x, y, d, _ = old[2][0]
        if abs(x - target[0]) + abs(y - target[1]) > reach + 1 or d != target[2]:
            continue
        if target[:2] in occupied or (x, y) in occupied:
            continue
        used.subtract(old[0])
        exits.subtract(old[1])
        if reachable(old, target) is False:
            out, inputs = ports[k]
            proposed = geometry(k, site, (-out, inputs))
            if valid(proposed) and reachable(proposed, target):
                ports[k] = (-out, inputs)
                old = proposed
                f.repairs.append(
                    dict(kind="pin", x=x, y=y, detail=f"Reversed {k} to escape a closed channel")
                )
        update(k, old)
    duplicates = sorted(p for p, n in used.items() if n > 1)
    if duplicates:
        raise ValueError(f"Two rows still claim tile {duplicates[0]} after local legalization")
    return moved


def _underpass(path, j, buried):
    """Open one pole tile in a straight run without moving either belt contact."""
    if not 2 <= j < len(path) - 2:
        return
    x, y, d, _ = path[j]
    if path[j - 2][2] != d:
        return
    for u, v, heading, role in path[j - 1 : j + 2]:
        if role is not None or heading != d or (u, v, d % 2) in buried:
            return
    left = (*path[j - 1][:3], "input")
    right = (*path[j + 1][:3], "output")
    return path[: j - 1] + (left, right) + path[j + 2 :]


def _detour(f, nets, paths, protected, site, index):
    """Hold the other routes fixed, then route around a single power keepout."""
    from .path import _splice

    grid = _Grid(f, nets, margin=42)
    for pos in protected | {site}:
        if (
            grid.left <= pos[0] < grid.left + grid.width
            and grid.top <= pos[1] < grid.top + grid.height
        ):
            grid.hard[grid.index(*pos)] = 1
    pieces = []
    for i, path in enumerate(paths):
        run = []
        for j, (x, y, d, role) in enumerate(path):
            if role == "output":
                continue
            span = 0
            if role == "input":
                u, v = path[j + 1][:2]
                span = abs(x - u) + abs(y - v)
            run.append((grid.index(x, y), d, span))
        for k in grid.resources(run):
            grid.usage[k] += 1
        if i == index:
            pieces = run
    result = _splice(grid, nets[index], pieces, {grid.index(*site)}, margin=8)
    if result:
        return tuple(grid.tiles(result))


def repair_access(f, nets, paths, observer=None, limit=32):
    """Reclaim sites before committing the final paths, controls and beacons.

    Exact tile occupancy determines whether a consumer is stranded. Protect
    narrow escape windows as controls are installed, favouring shared sites.
    """
    from .trim import _buried

    _, _, fixed = _existing(f, f.tech.entities[UG]["max_distance"])
    hard = f.occupied | f.blocked
    windows = []
    for e, xs, ys in power_windows(f):
        free = {(i, j) for i in xs for j in ys if (i, j) not in hard and not unavailable(f, i, j)}
        if free:
            windows.append((e, free))
        else:
            raise ValueError(f"No pole site for {e['name']} at {(e['x'], e['y'])} before routing")
    protected = set()
    detours = 6
    for iteration in range(limit + 1):
        surface = {p[:2]: (i, j) for i, path in enumerate(paths) for j, p in enumerate(path)}
        missing = []
        tight = []
        for e, options in windows:
            if not protected.isdisjoint(options):
                continue
            free = options - surface.keys()
            if not free:
                missing.append((e, options))
            elif len(free) <= 6:
                tight.append(free)
        while tight:
            hits = Counter(p for group in tight for p in group)
            picked = min(hits, key=lambda p: (-hits[p], p))
            protected.add(picked)
            tight = [group for group in tight if picked not in group]
        if not missing:
            return protected
        conflicts = Counter(p for _, options in missing for p in options)
        buried = fixed.union(*(set(_buried(path)) for path in paths))
        candidates = sorted(conflicts, key=lambda p: (-conflicts[p], p))
        changed = None
        if iteration < limit:
            for p in candidates:
                i, j = surface[p]
                new = _underpass(paths[i], j, buried)
                if new:
                    changed = p, i, new, "Buried a short belt span"
                    break
            if not changed:
                for p in candidates:
                    i, j = surface[p]
                    if 0 < j < len(paths[i]) - 1 and detours:
                        detours -= 1
                        new = _detour(f, nets, paths, protected, p, i)
                        if new:
                            changed = p, i, new, "Shifted a local belt segment"
                            break
        if not changed:
            e, _ = missing[0]
            raise ValueError(f"Could not free a pole site for {e['name']} at {(e['x'], e['y'])}")
        p, i, paths[i], description = changed
        protected.add(p)
        f.repairs.append(
            dict(
                kind="power", x=p[0], y=p[1], net=i, detail=description + " for medium pole access"
            )
        )
        if observer is not None:
            observer.path(i, paths[i], None, "trim")
    return protected
