"""Synthesize local belt traffic control with placeable, blueprinted combinators."""

from math import ceil

from ..plan import RAW
from .plan import intervals
from .routes import BELT


def meter(f, bs):
    spans = intervals(bs)
    lookup = {(int(e["x"] - 0.5), int(e["y"] - 0.5)): e for e in f.entities if e["name"] == BELT}
    for b in bs.values():
        if len(b.consumers) <= 1 or b.key in RAW:
            continue
        for dst, q in b.consumers.items():
            y = bs[dst].y(b.key)
            if y == spans[b.id][0]:
                continue
            x = b.col + bs[dst].side
            e = lookup[x, y]
            assert e["item"] == b.key
            candidates = sorted(
                (abs(dx) + abs(dy), x + dx, y + dy)
                for dx in range(-5, 6)
                for dy in range(-5, 6)
                if abs(dx) + abs(dy) <= 6
            )
            f.group = "meter"
            for _, i, j in candidates:
                if f.free(i, j - 1, 3, 2) and abs(i + 2 - x) + abs(j - y) <= 7:
                    f.place("arithmetic-combinator", i, j, 0)
                    f.place("arithmetic-combinator", i + 1, j, 0)
                    f.place("decider-combinator", i + 2, j, 0)
                    e["quota"] = ceil(q * 1.155)
                    e["counter"] = [i, j]
                    break
            else:
                raise ValueError(f"No circuit site at {x},{y}")
