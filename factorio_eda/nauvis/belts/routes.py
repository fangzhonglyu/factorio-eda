"""Real belt trunks, orthogonal crossings, splitters and ordered terminal escapes."""

from math import ceil

from ..plan import OUTLET_X, OUTLET_Y, RAW
from . import channels
from .plan import EAST, SCIENCES, intervals, place_rows

BELT = "turbo-transport-belt"
UG = "turbo-underground-belt"
SPLIT = "turbo-splitter"
COLS = tuple(range(-110, -39, 5))
SEEDS = range(160)


def collector(f, key, anchor, load, others):
    """Find two facing banks of drills whose entire reach is free from mixed ore."""

    def choices(x):
        miners = []
        for side in (-1, 1):
            u = x + 3 * side
            candidates = []
            for y in range(3, 78):
                if (u, y) not in f.resources[key] or not f.free(u - 2, y - 2, 5, 5):
                    continue
                square = {(i, j) for i in range(u - 6, u + 7) for j in range(y - 6, y + 7)}
                if not square.isdisjoint(others):
                    continue
                candidates.append((y, sum(f.resources[key].get(p, 0) for p in square)))
            # Maximize the weakest drill's available resource over legal runs.
            runs = []
            for y, _ in candidates:
                bank = [(v, value) for v, value in candidates if v >= y and (v - y) % 5 == 0][
                    :count
                ]
                if len(bank) == count:
                    runs.append((min(value for _, value in bank), -y, bank))
            if not runs:
                return []
            for y, _ in max(runs)[2]:
                miners.append((u, y, 1 if side < 0 else 3))
        if not f.free(x, -5, 1, max(p[1] for p in miners) + 6):
            return []
        return miners

    proto = f.tech.entities["big-mining-drill"]
    speed = proto["mining_speed"] * (1 + 0.5 * proto["module_slots"])
    per = 60 * speed / f.tech.resources[key]["minable"]["mining_time"]
    count = ceil(load * 1.18 / (2 * per))
    for x in sorted(range(anchor - 4, anchor + 5), key=lambda x: abs(x - anchor)):
        mines = choices(x)
        if mines:
            for u, v, d in mines:
                f.place("big-mining-drill", u, v, d, modules=proto["module_slots"])
            return x, max(y for _, y, _ in mines)
    raise ValueError(f"No clean drill bank for {key} near {anchor}")


def belt(f, x, y, d, material, role=None):
    if role:
        f.place(UG, x, y, d, item=material, underground=role)
    else:
        f.place(BELT, x, y, d, item=material)


def mines(f, bs):
    # Survey windows on seed 77. The actual drill footprints and lengths
    # depend on the grade of the deposit and the branch loads.
    regions = {
        "iron-ore": [-70, -58, -46],
        "copper-ore": [-122, -110],
        "coal": [-85],
        "stone": [-30],
    }
    collectors = []
    for key, hints in regions.items():
        f.group = key
        others = set().union(
            f.claimed_ore,
            *(set(f.resources[k]) for k in (*RAW, "uranium-ore") if k != key and k in f.resources)
        )
        for b, anchor in zip(
            sorted([b for b in bs.values() if b.key == key], key=lambda x: x.id), hints, strict=True
        ):
            x, y = collector(f, key, anchor, b.rate, others)
            collectors.append((x, y, b))
    # Monotone assignment and staggered bends keep all mine outputs disjoint.
    used = set()
    for x, _y, b in sorted(collectors):
        b.col = min(
            (c for c in COLS if c not in used and c > max(used, default=-999)),
            key=lambda v: abs(x - v),
        )
        used.add(b.col)
    for i, (x, y, b) in enumerate(
        sorted(collectors, key=lambda row: -row[0] if row[0] < row[2].col else row[0])
    ):
        f.group = b.key
        turn = -9 - i
        for v in range(y, turn, -1):
            if v == -6:
                continue
            belt(f, x, v, 0, b.key, {-5: "input", -7: "output"}.get(v))
        step = 1 if x < b.col else -1
        for u in range(x, b.col, step):
            belt(f, u, turn, 1 if step > 0 else 3, b.key)
        for v in range(turn, b.out, -1):
            belt(f, b.col, v, 0, b.key)


def placement_score(f, bs, seed):
    """Return track demand and the historical placement objective."""
    bottom = place_rows(f, bs, seed)
    spans = intervals(bs).values()
    return channels.peak(spans), sum(hi - lo for lo, hi in spans) - 5 * min(bottom.values())


def allocate(f, bs, *, router=channels.greedy, seeds=SEEDS):
    scores = []
    for seed in seeds:
        demand, cost = placement_score(f, bs, seed)
        if demand <= len(COLS):
            scores.append((cost, seed))
    for _, seed in sorted(scores):
        place_rows(f, bs, seed)
        nets = channels.netlist(f, bs)
        assignment = router(nets, COLS)
        if assignment is None:
            continue
        channels.validate(nets, COLS, assignment)
        for k, x in assignment.items():
            bs[k].col = x
        return seed
    raise ValueError("Belt tracks exhausted")


def trunks(f, bs):
    for k, (lo, hi) in intervals(bs).items():
        b = bs[k]
        f.group = b.key
        branches = {bs[v].y(b.key): bs[v].side for v in b.consumers}
        for y in range(lo + 1, hi + 1):
            if y - 1 in branches and y - 1 != lo:
                side = branches[y - 1]
                f.place(SPLIT, b.col + (side == EAST), y, 0, item=b.key)
            else:
                belt(f, b.col, y, 0, b.key)


def lateral(f, a, z, y, item):
    """Shortest excavation across live tracks. Both end turns stay on the surface."""
    step = 1 if z > a else -1
    d = 1 if step == 1 else 3
    xs = list(range(a, z + step, step))
    reach = f.tech.entities[UG]["max_distance"]
    # surface, or a tunnel followed by the first tile after its exit
    paths = {len(xs): (0, [])}
    for i in reversed(range(len(xs))):
        if not f.free(xs[i], y):
            continue
        opts = []
        if i + 1 in paths:
            cost, tail = paths[i + 1]
            opts.append((cost, [(i, None), *tail]))
        if i > 0:
            for j in range(i + 2, min(i + reach + 1, len(xs) - 1)):
                if j + 1 in paths and f.free(xs[j], y):
                    cost, tail = paths[j + 1]
                    opts.append((cost + 50 + j - i, [(i, "input"), (j, "output"), *tail]))
        if opts:
            paths[i] = min(opts, key=lambda p: p[0])
    if 0 not in paths:
        raise ValueError(f"No lateral route for {item} at {a}..{z}, {y}")
    for i, role in paths[0][1]:
        belt(f, xs[i], y, d, item, role)


def terminal(f, b, first):
    i = SCIENCES.index(b.key)
    y = b.out
    x = OUTLET_X - 2 - 2 * i
    for u in range(first, 34):
        belt(f, u, y, 1, b.key)
    belt(f, 34, y, 1, b.key, "input")
    belt(f, x - 1, y, 1, b.key, "output")
    for v in range(y, OUTLET_Y[i]):
        belt(f, x, v, 2, b.key)
    for u in range(x, OUTLET_X + 1):
        belt(f, u, OUTLET_Y[i], 1, b.key)
    f.sinks.append(dict(name=b.key, x=OUTLET_X, y=OUTLET_Y[i]))
