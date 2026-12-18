"""Route dedicated fluid outlets from production headers to east-facing pumps."""

from heapq import heappop, heappush
from math import floor

from .fluids import _oil, _pipe, _water
from .sites import STEPS


def _taps(f, fluid):
    """Occupied source tiles, exposed foreign connections and buried intervals."""
    sources, forbidden, underground = set(), set(), set()
    ends = {}
    for e in f.entities:
        x, y = floor(e["x"]), floor(e["y"])
        name = e["name"]
        if name not in ("pipe", "pipe-to-ground"):
            continue
        d = e["direction"] // 4
        if name == "pipe-to-ground":
            ends[x, y] = d
        if e["fluid"] == fluid and name == "pipe" and not e.get("terminal"):
            sources.add((x, y))
        if e["fluid"] != fluid or e.get("terminal"):
            for dx, dy in STEPS if name == "pipe" else [STEPS[d]]:
                forbidden.add((x + dx, y + dy))
    reach = f.tech.entities["pipe-to-ground"]["fluid_box"]["pipe_connections"][1][
        "max_underground_distance"
    ]
    for (x, y), d in ends.items():
        dx, dy = STEPS[d]
        for j in range(reach + 1):
            p = x - j * dx, y - j * dy
            underground.add((*p, d % 2))
            if ends.get(p) == (d + 2) % 4:
                break
    return sources, forbidden, underground, reach


def _join(f, key, goal, sources, forbidden, underground, reach):
    """Grow from any source port. A jump reserves both mouths and its full axis."""
    tx, ty = goal
    if goal in sources:
        return
    radius = f.terrain["radius"]

    def free(x, y):
        return -radius <= x < radius and -radius <= y < radius and f.free(x, y)

    if not free(*goal) or goal in forbidden:
        raise ValueError(f"Blocked {key} pump inlet at {goal}")
    queue = []
    best = {}
    previous = {}

    def offer(q, price, edge):
        if price >= best.get(q, 10**12):
            return
        x, y = q
        best[q] = price
        previous[q] = edge
        heappush(queue, (price + 10 * (abs(x - tx) + abs(y - ty)), price, q))

    for source in sorted(sources):
        offer(source, 0, None)
    while queue:
        _, cost, p = heappop(queue)
        if best[p] != cost:
            continue
        if p == goal:
            while previous[p]:
                start, d, length = previous[p]
                _pipe(f, *p, key)
                if length > 1:
                    dx, dy = STEPS[d]
                    _pipe(f, p[0] - dx, p[1] - dy, key, d)
                    _pipe(f, start[0] + dx, start[1] + dy, key, (d + 2) % 4)
                p = start
            return
        x, y = p
        for d, (dx, dy) in enumerate(STEPS):
            # Never step back onto the mouth we just crossed.
            if previous[p] and previous[p][1] == (d + 2) % 4:
                continue
            a, b = x + dx, y + dy
            if not free(a, b):
                continue
            if (a, b) not in forbidden:
                offer((a, b), cost + 10, (p, d, 1))
            # Both underground mouths face away from their buried interval.
            if (a, b) == goal or (a, b, d % 2) in underground:
                continue
            for span in range(1, reach + 1):
                u, v = a + dx * span, b + dy * span
                if (u, v, d % 2) in underground:
                    break
                q = u + dx, v + dy
                if (u, v) != goal and free(u, v) and free(*q) and q not in forbidden:
                    offer(q, cost + 10 * (span + 2) + 16, (p, d, span + 2))
    raise ValueError(f"No directed pipe connection to the {key} outlet at {(tx + 3, ty)}")


def fluid_outlets(f, reserved, pads):
    """Each outlet is a pump and an isolated output pipe. Only the latter is drained."""
    for key in f.fluid_outputs:
        x, y = f.outlets[key]
        f.group = "fluid-output"
        # Only release this outlet. Other nets and pins remain hard obstacles.
        if (x, y) not in reserved:
            raise ValueError(f"Blocked {key} output at {(x, y)}")
        f.blocked.remove((x, y))
        f.blocked.difference_update(pads[key])
        if not f.free(x - 2, y, 3, 1):
            raise ValueError(f"The {key} output needs two clear tiles west of {(x, y)}")
        sources, forbidden, underground, reach = _taps(f, key)
        if (x, y) in forbidden or any((x + dx, y + dy) in sources for dx, dy in STEPS):
            raise ValueError(f"The {key} outlet would connect to an adjacent pipe at {(x, y)}")
        f.place("pipe", x, y, fluid=key, terminal=True)
        f.place("pump", x - 1, y, 1, fluid=key, terminal=True)
        inlet = x - 3, y
        if sources:
            _join(f, key, inlet, sources, forbidden, underground, reach)
        elif key == "water":
            _water(f, inlet)
        elif key == "crude-oil":
            _pipe(f, *inlet, key)
            _oil(f, inlet)
        else:
            raise ValueError(f"No production header for {key}")
