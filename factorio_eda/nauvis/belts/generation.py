"""Record decisions while compiling one candidate. No browser or engine dependencies."""

from ...optimization import footprint


def geometry(tech, entities):
    """Freeze oriented footprints for the shared Studio preview and replay."""
    return [
        (
            e["name"],
            e["x"],
            e["y"],
            *footprint(tech, e["name"], e["direction"]),
            e["direction"] // 4,
            e.get("recipe") or e.get("item") or e.get("fluid"),
            e.get("underground"),
        )
        for e in entities
    ]


class Generation:
    """An ordered, reversible log. Net indices refer to the connections in flows.json."""

    def __init__(self, factory, progress=None):
        self.progress = progress
        self.tech = factory.tech
        self.events = []
        self.data = {
            "events": self.events,
            "collectors": self.geometry(factory.entities),
            "resources": list(factory.discovery),
            "annealing": [],
        }
        self.paths = {}
        self.sinks = [dict(name=k, x=x, y=y) for k, (x, y) in factory.outlets.items()]
        self.demand = {k: float(v) for k, v in factory.raw.items()}

    def emit(self, event):
        self.events.append(event)
        if self.progress:
            self.progress("event", event)

    def connections(self, f, banks, nets):
        if self.progress:
            entries = []
            for net in nets:
                src, dst, branch = f.branches[net]
                entries.append(
                    dict(
                        item=net.item,
                        source=src,
                        consumer=dst,
                        branch=branch,
                        rate=float(banks[src].consumers[dst]),
                    )
                )
            self.progress("nets", entries)

    def geometry(self, entities):
        # Freeze the geometry here. Pipe burial edits and deletes earlier entities.
        return geometry(self.tech, entities)

    def floorplan(self, keys, rows, anchors, edges, iterations):
        self.data.update(keys=keys, rows=rows, anchors=anchors, edges=edges, iterations=iterations)

        if self.progress:
            self.progress(
                "floorplan",
                dict(self.data, events=[], sinks=self.sinks, demand=self.demand, nets=[], wires=[]),
            )

    def incumbent(self, step, score, coords):
        self.emit(dict(kind="place", step=step, score=score, coords=coords))

    def sample(self, step, best, current, temperature, accepted, proposed, reason):
        record = dict(
            step=step,
            best=best,
            current=current,
            temperature=temperature,
            accepted=accepted,
            proposed=proposed,
            reason=reason,
        )
        self.data["annealing"].append(record)
        if self.progress:
            self.progress("sample", record)
        if reason != "search":
            self.emit(
                dict(
                    kind="settled",
                    step=step,
                    score=best,
                    reason=reason,
                    coords=self.events[-1]["coords"],
                    lastImprovement=self.events[-1]["step"],
                )
            )

    def legalize(self, sites):
        coords = [v for s in sites.values() for v in (s.left, s.center, s.flip)]
        if coords != self.events[-1]["coords"]:
            self.emit(dict(kind="legalize", coords=coords))

    def block(self, bank, entities):
        self.emit(
            dict(
                kind="block",
                key=bank.id,
                machines=bank.n,
                coupled=bank.coupled,
                demand=float(bank.rate),
                pair=bank.pair,
                add=self.geometry(entities),
            )
        )

    def add(self, kind, entities):
        self.emit(dict(kind=kind, add=self.geometry(entities)))

    def pipes(self, entities):
        # Replace the entire pipe layer, keeping the old layer for backward seeks.
        self.add("pipes", [e for e in entities if e["name"] in ("pipe", "pipe-to-ground")])

    def path(self, index, path, iteration, kind=None):
        if path == self.paths.get(index):
            return
        self.paths[index] = path
        self.emit(
            dict(
                kind=kind or ("reroute" if iteration else "route"),
                net=index,
                path=path,
                round=None if iteration is None else iteration + 1,
            )
        )

    def conflicts(self, iteration, tiles):
        self.emit(dict(kind="conflicts", round=iteration + 1, conflicts=tiles))
