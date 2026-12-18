"""Place the mapped production graph, retaining external source and sink coordinates."""

import os
import subprocess
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory

from ..plan import RAW
from .mosaic import Site, bank_width, bounds


@cache
def executable():
    src = Path(__file__).with_name("place.cpp")
    dest = Path("build/tools/nauvis-place")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.is_file() or src.stat().st_mtime > dest.stat().st_mtime:
        with TemporaryDirectory(dir=dest.parent) as tmp:
            out = Path(tmp) / dest.name
            subprocess.run(
                [os.environ.get("CXX", "g++"), "-O3", "-std=c++17", str(src), "-o", str(out)],
                check=True,
            )
            out.replace(dest)
    return dest


def anneal(
    f,
    bs,
    mines,
    *,
    west=-98,
    width=132,
    bottom=-15,
    gap=6,
    vertical=1,
    seed=7,
    iterations=80000,
    inset=True,
    balance=0,
    observer=None,
    legalize=True,
):
    inset = inset and "advanced-oil-processing" in f.cycles
    blocks = [b for b in bs.values() if b.key not in RAW and b.id not in mines]
    if not blocks:
        return {}
    rows = [(bank_width(b), *bounds(b), int(f.fluid(b.key)), 6 if b.pair else 0) for b in blocks]
    anchors = {key: pins[0][:2] for key, pins in mines.items()}
    anchors.update({p: (r["x"], r["y"]) for p, r in f.receivers.items()})
    anchors.update(f.outlets)
    ids = {k: i for i, k in enumerate([b.id for b in blocks] + list(anchors))}
    edges = []
    for b in bs.values():
        if b.key not in b.rails:
            continue
        for dst, q in b.consumers.items():
            if dst in f.receivers:
                edges.append((ids[b.id], ids[dst], b.rails[b.key], 0, int(q)))
            elif dst == "sink":
                edges.append((ids[b.id], ids[b.key], b.rails[b.key], 0, int(q)))
            else:
                edges.append((ids[b.id], ids[dst], b.rails[b.key], bs[dst].rails[b.key], int(q)))
    spec = [
        (
            len(blocks),
            len(anchors),
            len(edges),
            west,
            width,
            bottom,
            gap,
            vertical,
            3 if inset and not f.external_refinery and any(f.fluid(b.key) for b in blocks) else 0,
            balance,
            seed,
            iterations,
        ),
        *rows,
        *anchors.values(),
        *edges,
    ]
    text = "\n".join(" ".join(map(str, row)) for row in spec)
    cmd = [str(executable())]
    if observer is None:
        output = subprocess.run(
            cmd, input=text, text=True, check=True, capture_output=True
        ).stdout.splitlines()
    else:
        cmd.append("--trace")
        observer.floorplan([b.id for b in blocks], rows, anchors, edges, iterations)
        output = []
        with subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        ) as proc:
            proc.stdin.write(text)
            proc.stdin.close()
            for line in proc.stdout:
                if line.startswith("# "):
                    _, step, score, *coords = line.split()
                    observer.incumbent(int(step), float(score), list(map(int, coords)))
                elif line.startswith("@ "):
                    _, step, best, current, temperature, accepted, proposed, reason = line.split()
                    observer.sample(
                        int(step),
                        float(best),
                        float(current),
                        float(temperature),
                        int(accepted),
                        int(proposed),
                        reason,
                    )
                else:
                    output.append(line)
            if proc.wait():
                raise subprocess.CalledProcessError(proc.returncode, cmd)
    sites = {b.id: Site(*map(int, line.split())) for b, line in zip(blocks, output, strict=True)}
    if any(s.left + bank_width(bs[key]) > west + width for key, s in sites.items()):
        raise ValueError("packing overflow")
    # Separate unlike fluids on neighboring external headers. Reserve the
    # extra tile at this seam only, without growing any other shelf.
    wet = sorted([b for b in blocks if f.fluid(b.key)], key=lambda b: sites[b.id].center)
    for first, second in zip(wet, wet[1:], strict=False):
        above = sites[first.id].center + first.high
        below = sites[second.id].center + second.low
        if first.key not in first.rails and below == above + 1:
            sites = {
                k: Site(p.left, p.center - (p.center <= above), p.flip) for k, p in sites.items()
            }
    if legalize:
        from .routability import legalize as adjust

        sites = adjust(f, bs, sites, west, width, bottom, mines=mines)
    return sites
