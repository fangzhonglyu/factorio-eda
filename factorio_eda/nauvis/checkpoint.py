"""Portable data for resuming a physical design. Rebuild indices, never run imported code."""

from dataclasses import asdict
from fractions import Fraction

from ..optimization import footprint
from .belts.mosaic import Site
from .belts.path import Net
from .belts.plan import Bank
from .plan import Factory

# Mutable pass outputs only. Terrain and technology are shared, and spatial
# indices and the observer are reconstructed when a candidate becomes active.
_FIELDS = (
    "policy",
    "loadouts",
    "inputs",
    "external",
    "inlets",
    "links",
    "macros",
    "macro_outputs",
    "macro_shortfalls",
    "receivers",
    "cleanup",
    "refinement",
    "group",
    "sinks",
    "outlets",
    "entities",
    "wires",
    "power",
    "test_pole",
    "probes",
    "external_refinery",
    "origin",
    "window_width",
    "window_vertical",
    "window_gap",
    "share",
    "discovery",
    "extraction",
    "passages",
    "seed",
    "repairs",
    "routing_stats",
    "mine_pins",
    "generation",
    "estimate",
    "metrics",
    "settings",
    "placement",
    "row_lock",
)


def _fractions(table):
    return {key: str(value) for key, value in table.items()}


def _rates(table):
    return {key: Fraction(value) for key, value in table.items()}


def dump(f):
    """Keep exact matrix and branch rates and the entity order used by wire IDs."""
    record = {key: getattr(f, key) for key in _FIELDS if key in vars(f)}
    record.update(
        targets=f.targets,
        cycles=_fractions(f.cycles),
        raw=_fractions(f.raw),
        fluid_outputs=_fractions(f.fluid_outputs),
        count=dict(f.count),
        types=f.types,
        banks=[
            dict(
                asdict(b),
                rate=str(b.rate),
                needs=_fractions(b.needs),
                consumers=_fractions(b.consumers),
            )
            for b in f.banks.values()
        ],
        sockets=sorted(getattr(f, "sockets", ())),
        sites={k: asdict(v) for k, v in getattr(f, "sites", {}).items()},
    )
    if hasattr(f, "branches"):
        nets = [n for n, _ in f.connections] if hasattr(f, "connections") else f.nets
        record["nets"] = [dict(net=asdict(n), branch=f.branches[n]) for n in nets]
    if hasattr(f, "connections"):
        record["paths"] = [p for _, p in f.connections]
    return record


def restore(record, tech, terrain):
    """Decode only the known schema, with no class names or module paths in the input."""
    solution = (_rates(record["cycles"]), _rates(record["raw"]), record["count"], record["types"])
    f = Factory(tech, terrain, 60, targets=record["targets"], solution=solution)
    if "fluid_outputs" in record:
        f.fluid_outputs = _rates(record["fluid_outputs"])
    for key in _FIELDS:
        if key in record:
            setattr(f, key, record[key])
    f.banks = {}
    for row in record["banks"]:
        b = Bank(
            **dict(
                row,
                rate=Fraction(row["rate"]),
                needs=_rates(row["needs"]),
                consumers=_rates(row["consumers"]),
            )
        )
        for k in ("mods", "hits", "beacons", "pair", "pair_broadcast", "broadcast_load"):
            setattr(b, k, tuple(getattr(b, k)))
        b.pair_load = tuple(map(tuple, b.pair_load))
        b.local_load = tuple(map(tuple, b.local_load))
        if b.id in f.banks:
            raise ValueError(f"Duplicate production row {b.id}")
        f.banks[b.id] = b
    f.sockets = set(map(tuple, record["sockets"]))
    f.sites = {k: Site(**v) for k, v in record["sites"].items()}
    f.outlets = {k: tuple(p) for k, p in f.outlets.items()}
    f.inlets = {k: tuple(p) for k, p in f.inlets.items()}
    if f.macros and not any(e.get("macro") for e in f.entities):
        from .interfaces import reserve_macros

        reserve_macros(f)
    extraction = getattr(f, "extraction", {})
    if any(e.get("inlet") for e in f.entities) or (
        extraction.get("directInputs") and not extraction.get("provisional")
    ):
        f.blocked.update((x - 1, y) for x, y in f.inlets.values())
    if hasattr(f, "mine_pins"):
        f.mine_pins = {k: [tuple(p) for p in pins] for k, pins in f.mine_pins.items()}
    for e in f.entities:
        w, h = footprint(tech, e["name"], e["direction"])
        x, y = int(e["x"] - w / 2), int(e["y"] - h / 2)
        if not f.free(x, y, w, h):
            raise ValueError(f"Overlapping checkpoint entity at {(x, y)}")
        f.check_extraction(e["name"], e["x"], e["y"])
        f.occupied.update((x + i, y + j) for i in range(w) for j in range(h))
    if "nets" in record:
        f.nets = []
        f.branches = {}
        for rec in record["nets"]:
            fields = rec["net"]
            net = Net(**dict(fields, start=tuple(fields["start"]), end=tuple(fields["end"])))
            f.nets.append(net)
            f.branches[net] = tuple(rec["branch"])
    if "paths" in record:
        f.connections = [
            (net, tuple(map(tuple, path)))
            for net, path in zip(f.nets, record["paths"], strict=True)
        ]
    return f
