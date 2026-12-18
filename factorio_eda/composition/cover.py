"""Choose distinct partitions, leaving the physical variants open for stitching."""

from collections import defaultdict, deque
from dataclasses import dataclass, replace

from ortools.sat.python import cp_model

from ..structures.search import Sketch
from .interface import Part, interface


@dataclass(frozen=True)
class Cover:
    groups: tuple[tuple[str, ...], ...]
    cost: int


def _rebind(net, part, old, new):
    """Specialize an isomorphic singleton unit to a different parent occurrence."""
    names = dict(zip(old, new, strict=True))
    if (
        set(old) != set(part.boxes)
        or len(set(new)) != len(new)
        or any(
            k not in net.graph or net.graph.nodes[k] != net.graph.nodes[m] for m, k in names.items()
        )
    ):
        raise ValueError("Incompatible machine occurrence")
    inner, cut = net.partition(old)
    actual, exposed = net.partition(new)
    if {(names[p.owner], p.side, p.material, p.rate) for p in cut} != {
        (p.owner, p.side, p.material, p.rate) for p in exposed
    }:
        raise ValueError("Occurrence has different boundary flow")
    lookup = defaultdict(deque)
    for e in actual:
        lookup[e.source, e.destination, e.material, e.per_minute].append(e.id)
    ids = {}
    for e in inner:
        matches = lookup[names[e.source], names[e.destination], e.material, e.per_minute]
        if not matches:
            raise ValueError("Occurrence has different internal flow")
        ids[e.id] = matches.popleft()
    if len(ids) != len(actual):
        raise ValueError("Occurrence has extra transfers")
    sk = part.sketch
    mapped = Sketch(
        {names[k]: b for k, b in sk.boxes.items()},
        {ids[k]: v for k, v in sk.direct.items()},
        tuple(replace(t, owner=names[t.owner]) for t in sk.taps),
    )
    return Part(mapped, (), ((part.members[0][0], tuple(new)),))


def index_cells(net, cells, scope):
    """One column per membership set. Keep geometry and port variants together."""
    library = defaultdict(list)
    for i, cell in enumerate(cells, 1):
        label = cell.info.get("origin", f"cell-{i:03d}")
        part, ports = interface(net, cell, label)
        d = cell.design
        area = d.problem.width * d.problem.height
        terminals = len({tuple(p["tile"]) for p in ports})
        # Proxy cost only. Re-rank routed blocks on their measured geometry.
        cost = area + 2 * terminals

        def add(p, cost=cost):
            members = tuple(sorted(p.boxes))
            if set(members) <= scope:
                library[members].append((cost, p))

        add(part)
        units = cell.info["units"]
        if len(units) == 1 and not part.links and not cell.info.get("block"):
            for occurrence in cell.info.get("occurrences", ()):
                if set(occurrence) != set(part.boxes) and set(occurrence) <= scope:
                    add(_rebind(net, part, units[0], occurrence))
    for variants in library.values():
        variants.sort(key=lambda x: x[0])
    return dict(library)


def exact_covers(library, scope, options, *, minimum=2):
    uncovered = scope - set().union(*library)
    if uncovered:
        raise ValueError("No cell covers " + ", ".join(sorted(uncovered)))
    model = cp_model.CpModel()
    pick = {key: model.new_bool_var(str(i)) for i, key in enumerate(sorted(library))}
    for mid in sorted(scope):
        model.add_exactly_one(v for key, v in pick.items() if mid in key)
    model.add(sum(pick.values()) >= minimum)
    model.add(sum(pick.values()) <= options.max_cells)
    model.minimize(sum(library[k][0][0] * v for k, v in pick.items()))
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_deterministic_time = 2
    result = []
    for _ in range(options.covers):
        status = solver.solve(model)
        if status == cp_model.INFEASIBLE:
            break
        if status not in (cp_model.FEASIBLE, cp_model.OPTIMAL):
            raise RuntimeError("Exact-cover search budget exhausted")
        keys = tuple(k for k, v in pick.items() if solver.value(v))
        result.append(Cover(keys, sum(library[k][0][0] for k in keys)))
        model.add(sum(pick[k] for k in keys) < len(keys))
    return result
