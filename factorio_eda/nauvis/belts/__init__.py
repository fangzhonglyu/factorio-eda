"""Compile the seed-77 production graph into a belt-only material network."""

from collections import Counter
from math import ceil

from ..pipes import bury_runs, plumb
from ..plan import Factory
from ..utilities import utilities
from .channels import greedy
from .meter import meter
from .plan import MARGIN, mapping, speed
from .routes import SEEDS, allocate, mines, trunks
from .rows import rows


def layout(tech, data, rate=60, *, router=greedy, seeds=SEEDS):
    if data.get("seed") != 77 or not data.get("peaceful"):
        raise ValueError("The belt benchmark uses the peaceful seed-77 survey")
    f = Factory(tech, data, rate)
    bs = mapping(f)
    mines(f, bs)
    f.seed = allocate(f, bs, router=router, seeds=seeds)
    trunks(f, bs)
    liquid = rows(f, bs)
    for k in f.count:
        if f.fluid(k):
            f.count[k] = ceil(MARGIN * f.cycles[k] / speed(f, k, 2))
    plumb(f, -183, -72, tight=True, solid_rows=liquid)
    meter(f, bs)
    utilities(f, infill=(), freight=False)
    bury_runs(f, 5)
    f.count = Counter(e["recipe"] for e in f.entities if e.get("recipe"))
    f.banks = bs
    f.probes = []
    for b in bs.values():
        if f.types.get(b.key) != "electric-furnace" or b.coupled:
            continue
        ids = [i for i, e in enumerate(f.entities, 1) if e.get("bank") == b.id]
        feed = next(iter(b.needs))
        f.probes.append(
            dict(
                bank=b.id,
                ids=ids,
                material=feed,
                product=b.key,
                y=b.y(feed),
                out=b.out,
                side=b.side,
            )
        )
    return f
