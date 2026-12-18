"""Budget short local branches of a distributed network."""

from math import ceil

from .plan import RAW
from .routes import BELT


def limit_branches(f):
    """Meter branches starting with the smallest fraction of the remaining flow."""
    lookup = {(int(e["x"] - 0.5), int(e["y"] - 0.5)): e for e in f.entities if e["name"] == BELT}
    requests = []
    for net, path in f.connections:
        src, dst, pos = f.branches[net]
        b = f.banks[src]
        if b.key in RAW or len(b.consumers) < 2:
            continue
        q = b.consumers[dst]
        overflow = f.links.get(src, {}).get("overflow")
        if overflow and dst == "sink":
            continue
        # The largest withdrawal takes the remaining supply. In particular
        # a small branch at the end of a row must not fill at half line rate.
        if not overflow and len(b.consumers) == 2 and q * 2 >= b.rate:
            continue
        x, y, d = net.start
        start = (x, y + (1 if d == 0 else -1))
        # An eastbound fixed splitter has its own branch on each lane. The
        # neighboring belt may carry the sum of several downstream requests.
        locations = ([start] if src not in f.links and pos < len(b.consumers) - 1 else []) + [
            (x, y) for x, y, _, role in path if not role
        ]
        requests.append((q / b.rate, q, locations, net))
    f.group = "meter"
    for _, q, locations, net in sorted(requests, key=lambda entry: entry[:2]):
        best = None
        for j, (x, y) in enumerate(locations):
            if best and j > best[0]:
                break
            if (x, y) not in lookup or lookup[x, y]["item"] != net.item:
                continue
            for u in range(x - 6, x + 5):
                for v in range(y - 5, y + 6):
                    dist = max(abs(u - x), abs(u + 2 - x)) + abs(v - y)
                    if dist > 6 or (best and j + dist >= best[0]):
                        continue
                    if f.free(u, v - 1, 3, 2):
                        best = (j + dist, u, v, lookup[x, y])
        if best is None:
            continue
        _, x, y, e = best
        for dx in range(3):
            f.place("arithmetic-combinator" if dx < 2 else "decider-combinator", x + dx, y)
        # Prevent an oversized internal assembler from consuming the surplus
        # budget on a priority split.
        if f.links.get(f.branches[net][0], {}).get("overflow"):
            # A fractional draw, such as one gear every two minutes, must
            # leave the rest available for export. Bound circuit constants.
            rate = q.limit_denominator(1000)
            e["quota"] = max(1, rate.numerator)
            if rate.denominator > 1:
                e["quota_scale"] = rate.denominator
        else:
            e["quota"] = ceil(q * 1.10)
        e["counter"] = [x, y]
