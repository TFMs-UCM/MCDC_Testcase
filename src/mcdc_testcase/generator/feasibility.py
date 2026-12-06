# -*- coding: utf-8 -*-
"""Which combinations of condition values can actually happen.

The BDD engine treats the conditions ``a0, a1, ...`` as independent
Boolean variables, but conditions that share program variables constrain
each other: no integer makes both ``x > 5`` and ``x < 3`` true. This
module asks the SMT solver which combinations are possible and returns
them as a BDD over the condition variables, the *feasibility
constraint* ``C``: a combination of condition values is possible iff
``C`` is true for it.

Conditions are split into groups that share variables (directly or
through other conditions); only conditions in the same group can
constrain each other, so ``C`` is the conjunction of one constraint per
group.
"""
import ast
import itertools
from dataclasses import dataclass, field
from typing import Optional

from pyeda.boolalg.bdd import BDDONE, BDDZERO, BinaryDecisionDiagram, bddvar
from pysmt.shortcuts import And, Not, Solver

from mcdc_testcase.parser.python_ast import Decision

# Groups up to this size are enumerated exactly (2**size SMT queries).
# Larger groups only get pairwise constraints; solve() learns anything
# missed from the combinations the solver later rejects.
MAX_EXACT_GROUP = 10

# Impossible combinations are explained (minimal ones listed) for groups
# up to this size; the search is 3**size cheap set lookups.
MAX_EXPLAINED_GROUP = 6


@dataclass
class Feasibility:
    constraint: BinaryDecisionDiagram  # over the condition variables
    groups: list                   # [[atom name, ...], ...] sharing variables
    exact: bool                    # False if some group only got pairwise constraints
    # Minimal impossible combinations, e.g. [{"a0": True, "a1": True}]
    impossible: list = field(default_factory=list)

    def group_of(self, name):
        # type: (str) -> list
        return next(g for g in self.groups if name in g)

    def allows(self, row):
        # type: (dict) -> bool
        return self.constraint.restrict(point(row)).is_one()

    def forbid(self, row):
        # type: (dict) -> None
        # Learn that this exact combination is impossible.
        self.constraint &= ~cube(row)


def point(row):
    # type: (dict) -> dict
    # {"a0": True} -> {bddvar(a0): 1}
    return {bddvar(name): int(value) for name, value in row.items()}


def cube(row):
    # type: (dict) -> BinaryDecisionDiagram
    # {"a0": True, "a1": False} -> BDD of a0 ∧ ¬a1
    result = BDDONE
    for name, value in row.items():
        result &= bddvar(name) if value else ~bddvar(name)
    return result


def compute_feasibility(decision, formulas, assumptions=None):
    # type: (Decision, dict, Optional[list]) -> Feasibility
    """``formulas`` maps atom names to their pysmt formulas (built in the
    current pysmt environment). ``assumptions`` are conditions every input
    must also satisfy, as ``(variable names, pysmt formula)`` pairs, e.g.
    what must hold to reach the decision; combinations they rule out
    count as impossible."""
    assumptions = list(assumptions or [])
    groups = _groups(decision, assumptions)
    constraint, exact, impossible = BDDONE, True, []
    with Solver(logic="QF_LIA") as solver:
        for group, assumption_indices in groups:
            extra = [assumptions[i][1] for i in assumption_indices]
            if len(group) <= MAX_EXACT_GROUP:
                rows = [dict(zip(group, values))
                        for values in itertools.product([False, True], repeat=len(group))]
                possible = [row for row in rows if _sat(solver, formulas, row, extra)]
                group_constraint = BDDZERO
                for row in possible:
                    group_constraint |= cube(row)
                constraint &= group_constraint
                if len(group) <= MAX_EXPLAINED_GROUP:
                    impossible += _minimal_impossible(group, possible)
            else:
                exact = False
                for size in (1, 2):
                    for names in itertools.combinations(group, size):
                        for values in itertools.product([False, True], repeat=size):
                            row = dict(zip(names, values))
                            if not _sat(solver, formulas, row, extra):
                                constraint &= ~cube(row)
                                impossible.append(row)
    return Feasibility(constraint=constraint, groups=[atoms for atoms, _ in groups],
                       exact=exact, impossible=impossible)


def describe(row, decision):
    # type: (dict, Decision) -> str
    # {"a0": True, "a1": True} -> "`x > 5` True and `x < 3` True"
    return " and ".join("`{0}` {1}".format(decision.atom(name).text, value)
                        for name, value in row.items())


def _groups(decision, assumptions=()):
    # type: (Decision, list) -> list
    # Connected components of "shares a variable" over the atoms and the
    # assumptions, in atom order: [(atom names, assumption indices)].
    # Components with no atom are left out (solve() checks them as a whole).
    items = [(("atom", atom.name), {n.id for n in ast.walk(atom.node) if isinstance(n, ast.Name)})
             for atom in decision.atoms]
    items += [(("assumption", i), set(names)) for i, (names, _) in enumerate(assumptions)]
    components = []  # [(keys, variables)]
    for key, names in items:
        keys, variables = [key], set(names)
        for component in [c for c in components if c[1] & names]:
            components.remove(component)
            keys, variables = component[0] + keys, component[1] | variables
        components.append((keys, variables))
    order = [atom.name for atom in decision.atoms]
    groups = []
    for keys, _ in components:
        atoms = sorted((k for kind, k in keys if kind == "atom"), key=order.index)
        if atoms:
            groups.append((atoms, sorted(k for kind, k in keys if kind == "assumption")))
    return sorted(groups, key=lambda g: order.index(g[0][0]))


def _sat(solver, formulas, row, extra=()):
    # type: (Solver, dict, dict, list) -> bool
    solver.push()
    solver.add_assertion(And([formulas[n] if v else Not(formulas[n]) for n, v in row.items()] + list(extra)))
    result = solver.solve()
    solver.pop()
    return result


def _minimal_impossible(group, possible):
    # type: (list, list) -> list
    # Smallest partial combinations that no possible row extends.
    found = []
    for size in range(1, len(group) + 1):
        for names in itertools.combinations(group, size):
            for values in itertools.product([False, True], repeat=size):
                partial = dict(zip(names, values))
                if any(f.items() <= partial.items() for f in found):
                    continue
                if not any(partial.items() <= row.items() for row in possible):
                    found.append(partial)
    return found
