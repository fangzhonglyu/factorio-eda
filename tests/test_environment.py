"""Exercise the native runtimes together, including solver initialization."""

import highspy
import networkx as nx
import numpy as np
import yaml
from ortools.sat.python import cp_model
from scipy.optimize import linprog


def test_native_solvers_and_dependencies():
    assert highspy.Highs().version()
    assert nx.is_directed_acyclic_graph(nx.DiGraph(yaml.safe_load("ore: [plate]")))
    solution = linprog(np.array([1.0]), bounds=(2, 3), method="highs")
    assert solution.success and solution.fun == 2
    model = cp_model.CpModel()
    machines = model.new_int_var(0, 10, "machine_count")
    model.add(2 * machines >= 5)
    model.minimize(machines)
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    assert solver.solve(model) == cp_model.OPTIMAL
    assert solver.value(machines) == 3
