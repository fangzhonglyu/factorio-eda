"""Realize rows with per-face belt contacts and an optional direct predecessor."""

from .plan import RAW, SCIENCES
from .routes import belt, lateral, terminal


def row(f, b, bs, spans):
    side = b.side
    k = b.key
    f.group = k
    front = b.front(f)
    start = front + side * (3 if b.pair else 0)
    centers = [start + side * (3 * i + 1) for i in range(b.n)]
    end = centers[-1] + side
    for index, (x, modules) in enumerate(zip(centers, b.mods, strict=True)):
        f.place(f.types[k], x, b.center, recipe=k, modules=modules, bank=b.id)
        if b.coupled:
            p = f.types[b.coupled]
            f.place(
                p, x, b.center + 4, recipe=b.coupled, modules=f.tech.entities[p]["module_slots"]
            )
            f.place("bulk-inserter", x, b.center + 2, 2)
        elif index in b.beacons:
            f.place("beacon", x, b.center - 3, modules=2)
    for item, off in b.rails.items():
        y = b.center + off
        if item == k:
            if k in SCIENCES:
                terminal(f, b, start)
            else:
                lateral(f, end, b.col + side, y, k)
        else:
            src = bs[b.sources[item]]
            origin = src.col if y == spans[src.id][0] else src.col + side
            if item in b.pair:
                lateral(f, origin, front - side, y, item)
                belt(f, front, y, 2 if off == -7 else 0, item)
            else:
                lateral(f, origin, end, y, item)
    if b.pair:
        # Side loading from opposite faces preserves one lane per ingredient.
        tag = list(b.pair)
        for i in range(2):
            belt(f, front + i * side, b.center - 6, side % 4, tag)
        for off in (-6, -5):
            belt(f, front + 2 * side, b.center + off, 2, tag)
        for x in range(front + 2 * side, end + side, side):
            belt(f, x, b.center - 4, side % 4, tag)

    for x in centers:
        used = set()
        if f.fluid(k):
            for port in f.tech.entities[f.types[k]]["fluid_boxes"]:
                if port["production_type"] == "input":
                    ox = port["pipe_connections"][0]["position"][0]
                    used.add((ox, -2))
                    break
        for item, off in b.rails.items():
            if b.pair and item == b.pair[-1]:
                continue
            if item in b.pair:
                off = -4
            dy = 1 if off > 0 else -1
            relative = 2 * dy + (4 if off == 7 else 0)
            dx = next(i for i in (0, -1, 1) if (i, relative) not in used)
            used.add((dx, relative))
            arm = "long-handed-inserter" if abs(off) == 4 else "bulk-inserter"
            facing = 2 if (dy == 1) != (item == k) else 0
            f.place(arm, x + dx, b.center + relative, facing)
    return centers


def rows(f, bs):
    from .plan import intervals

    liquid = []
    spans = intervals(bs)
    for b in bs.values():
        if b.key in RAW:
            continue
        centers = row(f, b, bs, spans)
        if f.fluid(b.key):
            liquid.append((b.key, b.center, centers))
    f.sinks.sort(key=lambda p: SCIENCES.index(p["name"]))
    return liquid
