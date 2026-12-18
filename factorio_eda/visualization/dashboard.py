"""Build an offline workspace for the Nauvis compiler and local design studies."""

import argparse
import json
from base64 import b64encode
from pathlib import Path

from ..nauvis.belts.compact import Search, layout
from ..nauvis.belts.economy import raw_cost, utilization
from ..nauvis.belts.raw import raw_bill
from ..technology.library import Technology

HERE = Path(__file__).parent
ART = Path(".tools/demo-art/factorio/data/base/graphics/icons")

# Stable entry points only. Intermediate trials often have partial/stale results.
RUNS = {
    "nauvis-resource": "Balanced",
    "nauvis-materials": "Materials",
    "nauvis-area": "Area",
    "nauvis-dense": "Earlier compact layout",
    "nauvis-belts": "Fixed bus",
    "nauvis-startup": "Startup",
}
STUDIES = {
    "Factory design": {
        "factory": "End-to-end benchmarks",
        "multi-science": "Three-science factory",
        "sequential-audit/rerender.html": "Sequential placement audit",
        "sequential-audit/fixed-rows": "Fixed rows",
        "sequential-audit/shorten-126": "Shortened routes",
        "nauvis-resource/steel.html": "Steel beacon sharing",
    },
    "Production blocks": {
        "composition": "Circuit composition",
        "inserter-blocks": "Inserter composition",
        "periodic": "Periodic layouts",
        "tracks": "Production tracks",
        "transport": "Transport strategies",
        "cell-study": "Cell search",
    },
    "Synthesis and cells": {
        "viewer.html": "Design checkpoints",
        "quality.html": "Space Age quality",
        "structures/shared": "Shared production",
        "structures/dedicated": "Dedicated production",
        "structures/automatic": "Automatic mapping",
        "structures/balanced": "Balanced mapping",
        "structures/inserter": "Inserter cells",
        "structures/quality": "Quality-aware cells",
    },
}


def read(path):
    return json.loads(path.read_text())


def studies(root):
    for group, pages in STUDIES.items():
        for name, title in pages.items():
            path = root / name
            if path.is_dir():
                path /= "index.html"
            if path.is_file():
                yield [group, title, path.relative_to(root).as_posix()]


def recover(folder, plan, flows, library):
    """Replay only the archived winner. Never present a different design as its trace."""
    placement = flows["placement"]
    cfg = next(
        c["settings"]
        for c in placement["candidates"]
        if c["settings"]["seed"] == placement["seed"] and "rejected" not in c
    )
    f = layout(
        Technology.load(library),
        read(folder / "terrain.json"),
        plan["rate"],
        searches=[Search(**cfg)],
        record_generation=True,
    )
    if (
        f.entities != plan["entities"]
        or f.sinks != plan["sinks"]
        or [list(pair) for pair in f.wires] != plan["wires"]
        or len(f.connections) != len(flows["connections"])
        or any(
            [list(tile) for tile in path] != net["tiles"]
            or net["item"] != n.item
            or f.branches[n][:2] != (net["source"], net["consumer"])
            for (n, path), net in zip(f.connections, flows["connections"], strict=True)
        )
    ):
        raise ValueError("Current compiler does not reproduce this archived factory")
    return f.generation


def replay(folder, flows, plan, library, site):
    saved = folder / "generation.json"
    if saved.exists() and saved.stat().st_mtime_ns >= (folder / "plan.json").stat().st_mtime_ns:
        data = read(saved)
    else:
        data = recover(folder, plan, flows, library)
    paths = {e["net"]: e["path"] for e in data["events"] if "net" in e}
    nets = flows["connections"]
    if len(paths) != len(nets) or any(
        [list(t) for t in paths[i]] != n["tiles"] for i, n in enumerate(nets)
    ):
        raise ValueError("Recorded routing differs from the published connections")
    points = [(e["x"], e["y"]) for e in plan["entities"]]
    data["wires"] = [[*points[a - 1], *points[b - 1]] for a, b in plan["wires"]]
    data["nets"] = [{k: v for k, v in n.items() if k != "tiles"} for n in nets]
    data["sinks"] = plan["sinks"]
    terrain = read(folder / "terrain.json")
    data["terrain"] = {
        name: [
            [x, y]
            for x, y, *_ in points
            if site["x"] - 8 <= x <= site["x"] + site["width"] + 8
            and site["y"] - 8 <= y <= site["y"] + site["height"] + 8
        ]
        for name, points in {**terrain["resources"], "water": terrain["water"]}.items()
    }
    return data


def dashboard(root, preferred=None, icons=ART):
    pages = list(studies(root))
    runs, names = [], set()
    plans = {}
    library = root / "technology/space-age/library.json"
    tech = None
    generation = None
    choices = dict(RUNS)
    if preferred:
        if Path(preferred).name != preferred:
            raise ValueError("Supply the name of a run directory under the dashboard root")
        choices = {preferred: choices.get(preferred, preferred), **choices}
    for name, label in choices.items():
        folder = root / name
        required = ("report.json", "flows.json", "index.html", "plan.json")
        if not all((folder / p).is_file() for p in required):
            continue
        plan = read(folder / "plan.json")
        same = next((k for k, v in plans.items() if v == plan), None)
        plans[label] = plan
        report = read(folder / "report.json")
        flows = read(folder / "flows.json")
        placement = flows.get("placement", {})
        bill = folder / "construction.json"
        construction = read(bill) if bill.exists() else {}
        # Earlier snapshots predate raw material accounting. Price their saved bills
        # with the current cost model so that the columns have the same units.
        if "raw_cost" not in construction and "bill" in construction and library.is_file():
            tech = tech or Technology.load(library)
            construction["raw_cost"] = raw_cost(raw_bill(tech, construction["bill"]))
            construction["beacon_coverage"] = utilization(tech, plan["entities"])
        files = {
            p: f"{name}/{p}"
            for p in (
                "index.html",
                "site.png",
                "core.png",
                "blueprint.txt",
                "Nauvis-kit.zip",
                "flows.json",
                "construction.json",
            )
            if (folder / p).is_file()
            and (
                not p.endswith(".png")
                or (folder / p).stat().st_mtime_ns >= (folder / "plan.json").stat().st_mtime_ns
            )
        }
        run = dict(
            name=label,
            files=files,
            report=report,
            seed=flows.get("placement_seed"),
            same=same,
            travel=flows.get("length"),
            belts=flows["belt_entities"],
            pairs=flows["underground_pairs"],
            cost=construction.get("raw_cost"),
            coverage=construction.get("beacon_coverage", {}).get("average"),
            trials=placement.get("candidates", []),
            measurements=placement.get("replays", []),
        )
        runs.append(run)
        if generation is None and placement.get("algorithm") == "annealed-rows":
            try:
                generation = replay(folder, flows, plan, library, report["regions"]["site"])
            except (FileNotFoundError, ValueError, StopIteration, KeyError) as exc:
                print(f"Showing {name} as a snapshot only. {exc}")
            else:
                runs.insert(0, runs.pop())
                names.update(key.split("/")[0] for key in generation["keys"])
                names.update(n["item"] for n in generation["nets"])
                names.update(plan["cycles"])
        for output in report["outputs"]:
            names.add(output["name"])
    # Icons are optional. The schematic also works without the local art installation.
    if library.is_file() and icons.is_dir():
        from .design import catalog

        names.update(catalog(tech or Technology.load(library)))
    images = {}
    for key in sorted(names):
        filename = ("wall" if key == "stone-wall" else key) + ".png"
        if Path(filename).name != filename:
            continue
        path = icons / filename
        if not path.is_file():
            path = icons / "fluid" / filename
        if path.is_file():
            images[key] = "data:image/png;base64," + b64encode(path.read_bytes()).decode()
    payload = dict(runs=runs, studies=pages, trace=generation, icons=images)
    html = page(payload)
    root.mkdir(parents=True, exist_ok=True)
    out = root / "index.html"
    out.write_text(html, encoding="utf-8")
    return out


def page(payload):
    html = (HERE / "dashboard.html").read_text()
    for asset in ("dashboard.css", "dashboard.js", "design.css", "design.js", "gestures.js"):
        html = html.replace(f"/*{asset}*/", (HERE / asset).read_text())
    html = html.replace(
        "/*DATA*/", json.dumps(payload, separators=(",", ":")).replace("<", "\\u003c")
    )
    return html


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("build"))
    parser.add_argument("--run", help="Prefer this run directory under the dashboard root")
    parser.add_argument("--icons", type=Path, default=ART)
    args = parser.parse_args()
    print(dashboard(args.root, args.run, args.icons))


if __name__ == "__main__":
    main()
