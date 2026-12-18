"""Map continuous loads to instances and assign quality-typed transfers."""

from collections import defaultdict, deque
from dataclasses import replace
from math import ceil

import networkx as nx

from ..database import (
    Draw,
    Implementation,
    Machine,
    Mining,
    Production,
    Transfer,
    machine_ports,
    production_ports,
)
from ..database.flows import Ports
from .candidates import commodity, select_machine
from .solver import SynthesisError


def _unique(name, occupied):
    candidate = name
    i = 1
    while candidate in occupied:
        i += 1
        candidate = f"{name}~{i}"
    occupied.add(candidate)
    return candidate


def materialize(problem, columns, rates):
    """Keep the selected technology hints separate from aggregate production."""
    names = {t.id for t in (*problem.targets, *problem.supplies)}
    imports, processes, mining = [], [], []
    for j, cycles in rates.items():
        row = columns[j].row
        if isinstance(row, Draw):
            imports.append(replace(row, per_minute=cycles))
            continue
        if isinstance(row, Mining):
            label = f"mine-{row.patch}"
            table = mining
        else:
            label = row.recipe if row.quality == "normal" else f"{row.quality}-{row.recipe}"
            table = processes
        name = _unique(label, names)
        table.append(replace(row, id=name, cycles_per_minute=cycles))
    return Production(tuple(processes), tuple(mining), tuple(imports))


def connect(ports: Ports) -> tuple[Transfer, ...]:
    """Fill demand deterministically from gross supply. Preserve the delivered temperature."""
    available = defaultdict(deque)
    for (owner, side, m), rate in ports.items():
        if side == "out":
            available[commodity(m)].append((owner, m, rate))
    edges = []
    # Resolve constrained temperatures first so a generic sink cannot steal them.
    demands = [(owner, m, q) for (owner, side, m), q in ports.items() if side == "in"]
    for sink, material, remaining in sorted(demands, key=lambda row: row[1].temperature is None):
        pool = available[commodity(material)]
        while remaining:
            if not pool:
                raise SynthesisError(f"No remaining supply for {sink} ({material}).")
            if material.temperature is not None:
                offset = next((i for i, (_, m, _) in enumerate(pool) if m == material), None)
                if offset is None:
                    raise SynthesisError(f"No compatible temperature for {sink}.")
                pool.rotate(-offset)
            source, m, rate = pool.popleft()
            take = min(remaining, rate)
            edges.append(Transfer(f"net-{len(edges)}", source, sink, m, take))
            remaining -= take
            if take < rate:
                pool.appendleft((source, m, rate - take))
    return tuple(edges)


def map_machines(tech, problem, production, opts):
    """Split selected intermediate producers per consumer before pairing ports."""
    ops, _ = production_ports(tech, problem, production)
    rows = {r.id: r for r in (*production.mining, *production.processes)}
    occupied = {p.id for p in (*problem.targets, *problem.supplies)}

    def split(name, loads):
        capacity, prototype = select_machine(tech, ops[name], opts.machine_quality, opts.machines)
        instances = []
        for rate in loads:
            count = ceil(rate / capacity)
            load = rate / count
            for _ in range(count):
                mid = _unique(f"{name}/{len(instances) + 1}", occupied)
                instances.append(Machine(mid, name, prototype, load, opts.machine_quality))
        return instances

    banks = {name: split(name, [row.cycles_per_minute]) for name, row in rows.items()}

    def machines():
        return tuple(m for bank in banks.values() for m in bank)

    if opts.localize:
        sources = defaultdict(list)
        for name, op in ops.items():
            for m, _ in op.outputs:
                sources[m].append(name)
        selected = {}
        for item in opts.localize:
            matches = [m for m in sources if m.kind == "item" and m.name == item]
            if not matches:
                raise SynthesisError(f"No internal producer to localize for {item}.")
            for m in matches:
                name = sources[m][0]
                if (
                    len(sources[m]) != 1
                    or len(ops[name].outputs) != 1
                    or isinstance(rows[name], Mining)
                    or any(port.name == item for port in problem.supplies)
                ):
                    raise SynthesisError(
                        f"Localizing {item} requires a sole single-output crafting process per grade."
                    )
                selected[m] = name
        dependencies = nx.DiGraph()
        dependencies.add_nodes_from(selected)
        for output, name in selected.items():
            for ingredient, _ in ops[name].inputs:
                if ingredient in selected:
                    dependencies.add_edge(ingredient, output)
        if not nx.is_directed_acyclic_graph(dependencies):
            raise SynthesisError("Cannot localize a cycle of interdependent producers.")
        for m in reversed(list(nx.topological_sort(dependencies))):
            name = selected[m]
            yield_per_cycle = ops[name].outputs[0][1]
            ports = machine_ports(tech, problem, production, machines(), ops)
            loads = [
                q / yield_per_cycle
                for (_, side, material), q in ports.items()
                if side == "in" and material == m
            ]
            occupied.difference_update(machine.id for machine in banks[name])
            banks[name] = split(name, loads)

    population = machines()
    ports = machine_ports(tech, problem, production, population, ops)
    return Implementation(population, connect(ports))
