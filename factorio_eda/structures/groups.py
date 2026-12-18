"""Bounded motif mining on the actual, rate-labelled implementation graph."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from fractions import Fraction
from itertools import chain

import networkx as nx

from ..database import Analysis, Machine, Material
from ..technology.library import Technology


@dataclass(frozen=True)
class Interface:
    owner: str
    side: str  # in or out
    material: Material
    rate: Fraction
    transfers: tuple[str, ...]


@dataclass
class Motif:
    """Each occurrence lists the actual IDs in the same order as the first one."""

    occurrences: list[tuple[str, ...]]
    graph: nx.DiGraph
    internal_rate: Fraction

    @property
    def members(self):
        return self.occurrences[0]


@dataclass
class Network:
    analysis: Analysis
    tech: Technology
    machines: dict[str, Machine] = field(init=False)
    unsupported: dict[str, str] = field(init=False)
    graph: nx.DiGraph = field(init=False)
    truncated: bool = False

    def __post_init__(self):
        impl = self.analysis.design.implementation
        if impl is None:
            raise ValueError("Structure discovery requires a mapped design. Run synthesize first.")
        self.machines = {m.id: m for m in impl.machines}
        self.unsupported = {}
        self.graph = nx.DiGraph()
        con = self.analysis.connectivity
        for mid, m in sorted(self.machines.items()):
            proto = self.tech.entities[m.prototype]
            incoming = con.incoming.get(mid, ())
            outgoing = con.outgoing.get(mid, ())
            if proto["type"] == "mining-drill":
                reason = "resource constrained"
            elif "vector_to_place_result" in proto:
                reason = "fixed drop output"
            elif any(e.material.kind != "item" for e in chain(incoming, outgoing)):
                reason = "fluid port"
            elif len({e.material for e in outgoing}) > 1 and not self.tech.entities[
                "fast-inserter"
            ].get("filter_count"):
                reason = "mixed output requires filter slots"
            elif any(e.destination == mid for e in outgoing):
                reason = "feedback loop"
            else:
                # Operation identity includes recipe grade and module settings. Equal
                # total demand at a port may be split over different external nets.
                self.graph.add_node(
                    mid, label=(m.operation, m.prototype, m.quality, m.cycles_per_minute)
                )
                continue
            self.unsupported[mid] = reason
        for e in impl.transfers:
            if e.source in self.graph and e.destination in self.graph:
                previous = self.graph.get_edge_data(e.source, e.destination, {})
                parts = Counter(dict(previous.get("parts", ())))
                parts[e.material, e.per_minute] += 1
                self.graph.add_edge(
                    e.source,
                    e.destination,
                    rate=previous.get("rate", 0) + e.per_minute,
                    parts=frozenset(parts.items()),
                )

    def partition(self, members):
        """Separate internal transfers and aggregate only the cut at each machine port."""
        ids = set(members)
        con = self.analysis.connectivity
        inner = []
        ports = defaultdict(list)
        for mid in sorted(ids):
            for edge in con.outgoing.get(mid, ()):
                if edge.destination in ids:
                    inner.append(edge)
                else:
                    ports[mid, "out", edge.material].append(edge)
            for edge in con.incoming.get(mid, ()):
                if edge.source not in ids:
                    ports[mid, "in", edge.material].append(edge)
        boundary = tuple(
            Interface(*key, sum(e.per_minute for e in edges), tuple(e.id for e in edges))
            for key, edges in ports.items()
        )
        return tuple(inner), boundary

    def _closed(self, members):
        # Never split an output stream across direct insertion and an unregulated
        # export belt. A producer with several consumers brings all of them along.
        outgoing = self.analysis.connectivity.outgoing
        for mid in members:
            outside = {e.destination in members for e in outgoing.get(mid, ())}
            if len(outside) > 1:
                return False
        return True

    def motifs(self, max_machines: int, budget: int):
        """Grow connected cuts, prioritizing high flow, then match isomorphic occurrences."""
        graph = self.graph
        front = {frozenset([v]) for v in graph}
        buckets = defaultdict(list)

        def add(ids):
            # Explicit insertion order also fixes the choice among symmetric matches.
            sub = nx.DiGraph()
            for node in sorted(ids):
                sub.add_node(node, **graph.nodes[node])
            for start in sorted(ids):
                for end in sorted(ids.intersection(graph[start])):
                    sub.add_edge(start, end, **graph[start][end])
            if not self._closed(ids):
                return
            inner, cut = self.partition(ids)
            if not any(p.side == "out" for p in cut):
                return
            for v in sub:
                sub.nodes[v]["ports"] = frozenset(
                    (p.side, p.material, p.rate) for p in cut if p.owner == v
                )
            key = frozenset(Counter(sub.nodes[v]["label"] for v in ids).items())
            # VF2 iterates a set of interchangeable nodes. Use stable integer
            # ranks so Python's randomized string hashes cannot swap copies.
            ordered = tuple(sorted(ids))
            numbered = nx.convert_node_labels_to_integers(sub, ordering="sorted")
            for group in buckets[key]:
                match = nx.algorithms.isomorphism.DiGraphMatcher(
                    nx.convert_node_labels_to_integers(group.graph, ordering="sorted"),
                    numbered,
                    node_match=lambda a, b: a == b,
                    edge_match=lambda a, b: a == b,
                )
                if match.is_isomorphic():
                    group.occurrences.append(
                        tuple(ordered[match.mapping[i]] for i in range(len(ordered)))
                    )
                    return
            buckets[key].append(Motif([ordered], sub, sum(e.per_minute for e in inner)))

        for v in sorted(graph):
            add({v})
        # Singletons always survive, even when the connected-subgraph budget runs out.
        for _ in range(2, max_machines + 1):
            next_sets = {}
            for ids in sorted(front, key=lambda s: tuple(sorted(s))):
                for v in sorted(ids):
                    for a, b in chain(graph.in_edges(v), graph.out_edges(v)):
                        other = b if a == v else a
                        if other in ids:
                            continue
                        extended = ids | {other}
                        rate = graph[a][b]["rate"]
                        next_sets[extended] = max(next_sets.get(extended, 0), rate)
            ordered = sorted(next_sets, key=lambda s: (-next_sets[s], tuple(sorted(s))))
            if len(ordered) > budget:
                self.truncated = True
            front = ordered[:budget]
            for ids in front:
                add(ids)
            budget -= len(front)
            if not front or budget == 0:
                if budget == 0:
                    self.truncated = True
                break
        return sorted(
            chain.from_iterable(buckets.values()),
            key=lambda m: (-m.internal_rate, -len(m.occurrences), m.members),
        )
