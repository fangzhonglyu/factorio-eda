"""Resolve public contacts against the packed production rows."""

from .fluids import header_clearance
from .mosaic import bank_width, bounds, refinery_width
from .sites import fit_column, inlet_spacing, outlet_spacing


def _rows(f):
    for key, site in f.sites.items():
        bank = f.banks[key]
        lo, hi = bounds(bank)
        y = site.center + (lo if site.flip == 1 else -hi)
        # A paired feed can be staged from either side. Its mixer projects
        # three tiles beyond the row, with the receiving pin one tile farther.
        margin = 3 if bank.pair else 0
        yield key, (site.left - margin, y, site.left + bank_width(bank) + margin, y + hi - lo + 1)


def _box(f, rows):
    # Always start with the actual rows, including on a frozen placement.
    # A prior displayed core may already include the service columns.
    rects = list(rows.values())
    if "advanced-oil-processing" in f.cycles:
        x, bottom = getattr(f, "row_lock", {}).get("origin", f.origin)
        y = bottom + 1 if f.external_refinery else min(t for _, t, _, _ in rects)
        rects.append((x, y, x + refinery_width(f), y + 27))
    if not rects:
        return f.extraction["bounds"]
    left, top, right, bottom = zip(*rects, strict=True)
    return dict(
        x=min(left), y=min(top), width=max(right) - min(left), height=max(bottom) - min(top)
    )


def _direct(f, key):
    """A single dry import can share the pickup contact as a one-tile path."""
    link = f.links.get("input/" + key)
    if link and len(link["consumers"]) == 1:
        dst = next(iter(link["consumers"]))
        if dst in f.sites:
            s, bank = f.sites[dst], f.banks[dst]
            if not bank.pair and not f.fluid(bank.key):
                return s.left - 1, s.center + s.flip * bank.rails[link["item"]]


def fit_edges(f):
    """Fit snapped pins against actual rows and honor every explicit override."""
    report = f.extraction
    rows = dict(_rows(f))
    box = _box(f, rows)
    left, top = box["x"], box["y"]
    right, bottom = left + box["width"], top + box["height"]
    # Older checkpoints marked imported-fluid rows as dry. Recompute the
    # service edge from their recipes before assigning any automatic inputs.
    clearance = header_clearance(f)
    report["wet"] = bool(clearance)
    origin = getattr(f, "row_lock", {}).get("origin", f.origin)
    west = min(left, origin[0] - clearance) if clearance else left
    r = f.terrain["radius"]
    fixed_inputs, fixed_outputs = report.get("fixedInputs", []), report.get("fixedOutputs", [])
    claimed = set()
    for key in fixed_outputs:
        x, y = f.outlets[key]
        claimed.update((i, y) for i in range(x - (4 if key in f.tech.fluids else 2), x + 2))
    for key in fixed_inputs:
        x, y = f.inlets[key]
        claimed.update((i, j) for i in range(x - 1, x + 4) for j in range(y - 1, y + 2))

    def clear(x, y, w=1, h=1):
        if min(x, y) < -r or max(x + w, y + h) > r or not f.free(x, y, w, h):
            return False
        return all((i, j) not in claimed for i in range(x, x + w) for j in range(y, y + h))

    if report.get("snap"):
        inputs = [k for k in f.inlets if k not in fixed_inputs]
        pitch = inlet_spacing(inputs, f.links)
        row_pins = set()
        for key, (x, _, u, _) in rows.items():
            s, bank = f.sites[key], f.banks[key]
            for item, rail in bank.rails.items():
                y = s.center + s.flip * rail
                a, b = (x, u) if item in bank.pair else (s.left, s.left + bank_width(bank))
                row_pins.update(((a - 1, y), (b, y)))
        # Pumps and merge splitters are inside the core, with every public
        # tile immediately outside it, regardless of the hardware behind it.
        exits = [key for key in f.outlets if key not in fixed_outputs]
        widths = {}
        for key in exits:
            multi = sum(b.key == key and "sink" in b.consumers for b in f.banks.values()) > 1
            widths[key] = 4 if key in f.tech.fluids else 2 if multi else 0

        def output(key, x, y):
            width = widths[key]
            return (x, y) not in row_pins and clear(x - width, y, width + 2)

        east = right + max(widths.values(), default=0)
        spacing = outlet_spacing(exits, {key for key in exits if widths[key]})
        # A small row can serve many ports, e.g. a fixed remote macro.
        # Extend its interface vertically, keeping the row centered.
        extra = max(0, max(sum(pitch.values()), sum(spacing.values())) - box["height"])
        top -= extra // 2
        bottom += extra - extra // 2
        east, pins = fit_column(range(east, east + 5), top, bottom, exits, output, spacing)
        # A pin between two immediate neighbors can only be fed from
        # the west. Keep that tile outside any production row.
        ys = {y for _, y in pins.values()}
        if east == right and any(y - 1 in ys and y + 1 in ys for y in ys):
            east, pins = fit_column(range(east + 1, east + 6), top, bottom, exits, output, spacing)
        f.outlets.update(pins)
        for key, (x, y) in pins.items():
            claimed.update((i, y) for i in range(x - widths[key], x + 2))

        direct = {key: _direct(f, key) for key in inputs}
        if all(p and p[0] == west - 1 and clear(p[0] - 1, p[1], 2) for p in direct.values()):
            f.inlets.update(direct)
        else:
            # Reserve one approach column for an ordinary belt, two for a
            # splitter. The same edge also serves any fluid inputs.
            approaches = {
                key: min(2, len(f.links.get("input/" + key, {}).get("consumers", {})))
                for key in inputs
            }

            def inlet(key, x, y):
                width = approaches[key]
                pad = int(width == 2)
                return clear(x - 1, y - pad, width + 2, 2 * pad + 1) and all(
                    (x + width, j) not in row_pins for j in range(y - pad, y + pad + 1)
                )

            start = west - 1 - max(approaches.values())
            x, pins = fit_column(range(start, start - 5, -1), top, bottom, inputs, inlet, pitch)
            west = x + 1
            f.inlets.update(pins)
        report["interfaceBounds"] = dict(x=west, y=top, width=east - west, height=bottom - top)
    else:
        report.pop("interfaceBounds", None)
    report.update(
        directInputs=["input/" + key for key, p in f.inlets.items() if _direct(f, key) == tuple(p)],
        pins={k: list(p) for k, p in f.outlets.items()},
        inputPins={k: list(p) for k, p in f.inlets.items()},
    )
