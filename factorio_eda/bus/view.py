"""An offline canvas inspector with one geometric record per placed entity."""

import json
from dataclasses import asdict
from pathlib import Path


def render(a, tech, report, blueprint):
    d = a.design
    owner = {mid: g for g, members in a.space.members.items() for mid in members}
    edges = {e.id: e for e in d.implementation.transfers}
    channels = {c.id: c for c in d.routing.channels}
    uses = {}
    for path in d.routing.paths:
        e = edges[path.transfer]
        for cid in path.channels:
            c = channels[cid]
            row = uses.setdefault(
                c.entity, {"material": e.material.name, "branches": set(), "load": {}}
            )
            row["branches"].add((owner[e.source], owner.get(e.destination, e.destination)))
            row["load"][c.kind] = float(a.channel_loads[cid])
    objects = []
    for label, proto in a.space.prototypes.items():
        box = a.space.boxes[label]
        use = uses.get(label, {})
        objects.append(
            [
                label,
                proto,
                tech.entities[proto]["type"],
                box.x,
                box.y,
                box.width,
                box.height,
                a.space.world[label].turns,
                a.space.placements[label].underground,
                owner.get(label),
                use.get("material"),
                sorted(use.get("branches", ())),
                use.get("load", {}),
            ]
        )
    measure = report.get("measurement")
    data = {
        "width": d.problem.width,
        "height": d.problem.height,
        "entities": objects,
        "patches": [
            [p.resource, asdict(p.area), float(m.cycles_per_minute)]
            for p in d.problem.patches
            for m in d.production.mining
            if p.id == m.patch
        ],
        "wires": [[w.a, w.b] for w in d.routing.wires],
        "banks": report["banks"],
        "bp": blueprint,
        "machines": report["machines"],
        "bill": report["bill"],
        "recipes": report["recipes"],
        "targets": [
            dict(id=t.id, name=t.name, x=t.tile[0], y=t.tile[1], rate=float(t.per_minute))
            for t in d.problem.targets
        ],
        "version": tech.version,
        "measurement": {k: v for k, v in measure.items() if k != "history"} if measure else None,
    }
    template = Path(__file__).with_name("viewer.html").read_text()
    return template.replace(
        "/*DATA*/", json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    )
