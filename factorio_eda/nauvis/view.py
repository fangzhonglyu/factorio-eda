"""Summarize non-overlapping belt samples and publish an offline terrain inspector."""

import json
from collections import Counter
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from ..optimization import module_bill
from ..technology.library import Technology
from .area import regions
from .render import belt_manifest


def summary(plan, records, *, warmup=8, minutes=4):
    full = [r for r in records if r["second"] % 60 == 0]
    # The game records rolling 60-second counts every 30 seconds. Only whole
    # minutes enter the throughput calculation, so nothing is counted twice.
    seconds = [60 * m for m in range(warmup + 1, warmup + minutes + 1)]
    final = [r for r in full if r["second"] in seconds]
    modules = module_bill(plan["entities"])
    counts = Counter(e["name"] for e in plan["entities"])
    complete = [r["second"] for r in final] == seconds and all(
        len(r["totals"]) == len(plan["sinks"]) for r in final
    )
    outputs = []
    for i, sink in enumerate(plan["sinks"]):
        name = sink["name"]
        target = plan.get("targets", {}).get(name, sink.get("rate", plan["rate"]))
        samples = [r["totals"][i] for r in final if i < len(r["totals"])]
        tolerance = 0.01 if sink.get("kind") == "fluid" else 0
        outputs.append(
            dict(
                name=name,
                counts=samples,
                average=sum(samples) / len(samples) if samples else None,
                target=target,
                passed=complete and all(q + tolerance >= target for q in samples),
            )
        )
    # Co-products have a drain rate to avoid backpressure, not a delivery target.
    passed = (
        complete
        and all(
            o["passed"]
            for o, s in zip(outputs, plan["sinks"], strict=True)
            if not s.get("byproduct")
        )
        and all(not r["uncovered"] and r["cells"] == counts["roboport"] for r in final)
    )
    return {
        "seed": plan["seed"],
        "peaceful": True,
        "entities": len(plan["entities"]),
        "robots": records[-1]["robots"],
        "bill": dict(counts),
        "modules": sum(modules.values()),
        "modules_by_tier": dict(sorted(modules.items())),
        "recipes": len(plan["cycles"]),
        "target": plan["rate"],
        "passed": passed,
        "outputs": outputs,
        "minutes": [r["totals"] for r in full],
    }


def publish(folder, records, *, geometry=None):
    def read(name):
        return json.loads((folder / name).read_text())

    plan = read("plan.json")
    report = summary(plan, records)
    if geometry is None:
        tech = Technology.load(Path("build/technology/space-age/library.json"))
        geometry = regions(tech, plan["entities"])
    report["regions"] = geometry
    terrain = read("terrain.json")
    ground = read("ground.json")
    if terrain["seed"] != plan["seed"] or not terrain["peaceful"] or read("missing.json"):
        raise ValueError("Mismatched terrain or disconnected electrical network")
    ids = list(dict.fromkeys(tile for row in ground for tile in row))
    art = folder / "site.png"
    rendered = art.is_file() and art.stat().st_mtime >= (folder / "plan.json").stat().st_mtime
    north = 174 - 2 * len(ground)
    construction = read("construction.json") if (folder / "construction.json").is_file() else None
    if construction and dict(module_bill(plan["entities"])) != construction["modules"]:
        construction = None
    data = {
        "construction": construction,
        "modules": {
            f"{e['x']:g},{e['y']:g}": dict(module_bill([e]))
            for e in plan["entities"]
            if e.get("modules") or e.get("productivity")
        },
        "belts": belt_manifest(plan["entities"]),
        "north": north,
        "beltOnly": plan.get("belt_only", False),
        "flows": read("flows.json")
        if plan.get("belt_only") and (folder / "flows.json").is_file()
        else None,
        "rendered": rendered,
        "report": report,
        "sinks": plan["sinks"],
        "tiles": ids,
        "ground": [[ids.index(t) for t in row] for row in ground],
        "objects": [
            [
                p["name"],
                p["x"],
                p["y"],
                p["group"],
                p.get("recipe"),
                p.get("fluid") or p.get("item"),
                p["direction"],
            ]
            for p in plan["entities"]
        ],
        "ore": {
            k: [[x, y] for x, y, _ in coords if -260 <= x <= 112 and north <= y <= 172]
            for k, coords in terrain["resources"].items()
        },
        "wires": plan["wires"],
        "blueprint": (folder / "blueprint.txt").read_text(),
    }
    html = (
        Path(__file__)
        .with_name("viewer.html")
        .read_text()
        .replace("/*DATA*/", json.dumps(data, separators=(",", ":")).replace("<", "\\u003c"))
    )
    (folder / "index.html").write_text(html, encoding="utf-8")
    (folder / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    with ZipFile(folder / "Nauvis-kit.zip", "w", ZIP_DEFLATED) as bundle:
        for name in (
            "Nauvis-Science.zip",
            "Nauvis-77-unbuilt.zip",
            "blueprint.txt",
            "map-exchange.txt",
            "index.html",
            "report.json",
            "terrain.json",
            "plan.json",
            "audit.jsonl",
        ):
            bundle.write(folder / name, name)
        bundle.write(Path(__file__).with_name("README.md"), "README.md")
        if plan.get("belt_only") and (folder / "flows.json").is_file():
            bundle.write(folder / "flows.json", "flows.json")
        if rendered:
            bundle.write(art, "site.png")
        if (folder / "construction.json").is_file():
            bundle.write(folder / "construction.json", "construction.json")
    return report
