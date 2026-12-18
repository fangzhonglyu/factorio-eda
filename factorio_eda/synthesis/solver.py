"""Sparse material balance with exact reconstruction of the selected HiGHS vertex."""

from collections import Counter
from dataclasses import dataclass
from fractions import Fraction

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, linprog, milp
from scipy.sparse import bmat, coo_matrix, diags, eye, hstack

from ..database import Material
from ..problem import Problem
from .candidates import Activity, commodity


class SynthesisError(ValueError):
    """A model failure, distinguished from a resource shortage."""


class Infeasible(SynthesisError):
    """Infeasible under the selected steady-state technology and supply constraints."""


@dataclass
class Constraints:
    rows: dict

    def matrix(self, n):
        triples = [
            (i, j, float(v))
            for i, (_, coeff) in enumerate(self.rows.values())
            for j, v in coeff.items()
            if v
        ]
        a, b, c = zip(*triples, strict=True) if triples else ([], [], [])
        return (
            coo_matrix((c, (a, b)), shape=(len(self.rows), n)).tocsc(),
            np.array([float(rhs) for rhs, _ in self.rows.values()]),
        )


def _constraints(problem, columns):
    demand = Counter()
    for t in problem.targets:
        demand[Material(t.name, t.kind, t.quality)] += t.per_minute
    balance = {m: (q, Counter()) for m, q in demand.items()}
    limits = {("patch", p.id): (p.max_per_minute, Counter()) for p in problem.patches}
    limits.update({("port", s.id): (s.per_minute, Counter()) for s in problem.supplies})
    for j, a in enumerate(columns):
        for sign, terms in ((-1, a.operation.inputs), (1, a.operation.outputs)):
            for m, q in terms:
                balance.setdefault(commodity(m), (Fraction(), Counter()))[1][j] += sign * q
        if a.source:
            limits[a.source][1][j] = a.draw
    for m, (q, row) in balance.items():
        if q and not any(v > 0 for v in row.values()):
            raise Infeasible(
                f"No reachable source for {m.quality} {m.name}. Check supplies, recipes, surface and quality modules."
            )
    return Constraints(balance), Constraints(limits)


def _recover(solution, balance, limits):
    """Solve sparse active constraints with Fraction arithmetic, never round individual edges."""
    live = {i for i, val in enumerate(solution) if val > 0}
    pivots = {}

    def insert(row):
        rhs, coeff = row
        v = {i: Fraction(q) for i, q in coeff.items() if i in live and q}
        rhs = Fraction(rhs)
        while v:
            j = min(v)
            factor = v.pop(j)
            if j not in pivots:
                pivots[j] = (rhs / factor, {i: q / factor for i, q in v.items()})
                return
            target, terms = pivots[j]
            rhs -= target * factor
            for i, q in terms.items():
                v[i] = v.get(i, 0) - q * factor
                if not v[i]:
                    del v[i]
        if rhs:
            raise SynthesisError(
                "HiGHS support does not give an exact balance. Check numerical scaling."
            )

    for row in balance.rows.values():
        insert(row)

    def slack(row):
        rhs, coeff = row
        return abs(float(rhs) - sum(float(q) * solution[j] for j, q in coeff.items()))

    for row in sorted(limits.rows.values(), key=slack):
        if len(pivots) == len(live):
            break
        if slack(row) <= 1e-7 * max(1, float(row[0])):
            insert(row)
    if len(pivots) != len(live):
        raise SynthesisError("Could not recover a unique exact vertex from solver output.")
    exact = {}
    for j in sorted(pivots, reverse=True):
        rhs, terms = pivots[j]
        amount = rhs - sum(q * exact[i] for i, q in terms.items())
        if amount < 0 or not np.isclose(float(amount), solution[j], rtol=1e-6, atol=1e-8):
            raise SynthesisError("Exact rates disagree with the numerical solution.")
        exact[j] = amount
    for key, (rhs, coeff) in limits.rows.items():
        if sum(q * exact.get(i, 0) for i, q in coeff.items()) > rhs:
            raise SynthesisError(f"Exact solution would exceed {key}.")
    return {j: x for j, x in sorted(exact.items()) if x}


def _shortage(a, b, g, h, limits):
    # Maximize a common fraction of the requested product mix. Never substitute
    # this partial plan for the requested design.
    scaled = linprog(
        [0] * a.shape[1] + [-1],
        A_eq=hstack([a, -b[:, None]]),
        b_eq=np.zeros_like(b),
        A_ub=hstack([g, np.zeros((len(h), 1))]),
        b_ub=h,
        bounds=[(0, None)] * a.shape[1] + [(0, 1)],
        method="highs-ds",
    )
    if not scaled.success:
        raise SynthesisError(f"Could not diagnose infeasibility: {scaled.message}")
    binding = [
        name
        for (_, name), slack in zip(limits.rows, scaled.ineqlin.residual, strict=True)
        if slack < 1e-8
    ]
    detail = ", ".join(binding) or "none (check coproduct outlets and enabled recipes)"
    return Infeasible(
        f"Material balance infeasible. At most {scaled.x[-1]:.2%} of the requested mix. Saturated supplies: {detail}."
    )


def solve(problem: Problem, columns: list[Activity], objective: str) -> dict[int, Fraction]:
    balance, limits = _constraints(problem, columns)
    n = len(columns)
    a, b = balance.matrix(n)
    g, h = limits.matrix(n)
    work = np.array([float(1 / c.capacity) if c.capacity else 0.0 for c in columns])
    draw = np.array([float(c.draw) for c in columns])
    if objective not in {"work", "resources", "machines"}:
        raise ValueError(f"Unknown objective {objective!r}.")
    costs = draw + 1e-6 * work if objective == "resources" else work + 1e-6 * draw

    def continuous(*, fixed_counts=False):
        result = linprog(
            costs,
            A_eq=a,
            b_eq=b,
            A_ub=g,
            b_ub=h,
            method="highs-ds",
            options={"primal_feasibility_tolerance": 1e-9, "dual_feasibility_tolerance": 1e-9},
        )
        if result.status == 2:
            if fixed_counts:
                raise SynthesisError(
                    "Integer count solution failed the tighter continuous rate check."
                )
            raise _shortage(a, b, g, h, limits)
        if not result.success:
            raise SynthesisError(result.message)
        return result.x

    solution = continuous()
    if objective == "machines":
        # One integer count for each activity. Imported material consumes no machines.
        matrix = bmat([[a, None], [g, None], [diags(work), -eye(n)]], format="csc")
        constraints = LinearConstraint(
            matrix, np.r_[b, np.full(len(h) + n, -np.inf)], np.r_[b, h, np.zeros(n)]
        )
        mip = milp(
            np.r_[np.zeros(n), np.ones(n)],
            integrality=np.r_[np.zeros(n), np.ones(n)],
            bounds=Bounds(0, np.inf),
            constraints=constraints,
            options={"mip_rel_gap": 0, "time_limit": 30},
        )
        if not mip.success:
            raise SynthesisError(f"Integer sizing did not prove optimality: {mip.message}")
        for j, count in enumerate(mip.x[n:]):
            if columns[j].capacity:
                limits.rows["machine", str(j)] = (round(count) * columns[j].capacity, {j: 1})
        g, h = limits.matrix(n)
        solution = continuous(fixed_counts=True)
    return _recover(solution, balance, limits)
