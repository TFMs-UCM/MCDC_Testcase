# -*- coding: utf-8 -*-
"""Generate MC/DC test cases for a decision written in Python.

Pipeline:
1. ``parser.python_ast`` turns the expression into a decision tree over
   atoms ``a0, a1, ...`` plus the type of every variable.
2. The tree is built directly as a pyeda BDD (no string round-trip).
3. The BDD engine (``bdd_engine.path_search``) picks, for each atom, a
   pair of boolean assignments that shows its independent effect.
4. Each boolean assignment is solved with an SMT solver (z3 via pysmt)
   to get concrete values for the program variables.
"""
from dataclasses import dataclass, field
from random import Random
from typing import Optional

from pyeda.boolalg import expr as pyeda_expr
from pyeda.boolalg.bdd import expr2bdd
from pysmt.environment import push_env, pop_env
from pysmt.shortcuts import Not, Solver

from mcdc_testcase.bdd_engine.path_search import run_one_pathsearch, LongestMayMerge
from mcdc_testcase.generator import logger
from mcdc_testcase.generator import smt
from mcdc_testcase.parser import python_ast
from mcdc_testcase.parser.python_ast import Decision, parse_decision


@dataclass
class McdcResult:
    decision: Decision
    # Concrete inputs, e.g. [{"n": 10, "flag": True}, ...]
    tests: list = field(default_factory=list)
    # Condition values the engine asked for, e.g. [{"a0": False, "a1": True}, ...]
    condition_values: list = field(default_factory=list)
    # Expected decision outcome for each test.
    expected: list = field(default_factory=list)
    # Independence pair per atom: {"a0": (i, j)} where tests[i] makes the
    # decision False and tests[j] makes it True.
    pairs: dict = field(default_factory=dict)


def solve(expression, reuse_h=LongestMayMerge, rng=None):
    # type: (str | Decision, type, Optional[Random]) -> McdcResult
    """Generate an MC/DC test suite for ``expression``.

    ``reuse_h`` is one of the pair-selection heuristic classes in
    ``bdd_engine.path_search``. Raises ``SyntaxError`` /
    ``UnsupportedExpression`` for input the parser rejects and
    ``ValueError`` for a decision that is always True or always False.
    """
    decision = expression if isinstance(expression, Decision) else parse_decision(expression)
    rng = rng if rng is not None else Random(0)

    bdd = expr2bdd(_to_pyeda(decision.tree))
    if bdd.is_zero() or bdd.is_one():
        raise ValueError("decision `{0}` is always {1}, MC/DC is undefined".format(
            decision.source, bdd.is_one()))

    test_case_pairs, _, uniq_test = run_one_pathsearch(bdd, reuse_h, rng)

    # [{a0 (BDDVariable): 0, ...}] -> [{"a0": False, ...}], in a stable order
    order = [atom.name for atom in decision.atoms]
    uniq_test = sorted(({str(k): bool(v) for k, v in test.items()} for test in uniq_test),
                       key=lambda t: [t.get(name) for name in order])
    index = {_key(test): i for i, test in enumerate(uniq_test)}

    pairs = {}
    expected = [None] * len(uniq_test)  # type: list[Optional[bool]]
    for condition, (path_false, path_true) in test_case_pairs.items():
        i = index[_key({str(k): bool(v) for k, v in path_false.items()})]
        j = index[_key({str(k): bool(v) for k, v in path_true.items()})]
        pairs[str(condition)] = (i, j)
        expected[i], expected[j] = False, True
    logger.debug(f"Boolean test cases: {uniq_test}")

    # A fresh pysmt environment per call, so the same name can be INT
    # in one decision and BOOL in another.
    push_env()
    try:
        symbols = smt.declare(decision.variables)
        formulas = {atom.name: smt.atom_to_smt(atom.node, symbols) for atom in decision.atoms}
        tests = []
        for test in uniq_test:
            assertions = [formulas[name] if value else Not(formulas[name])
                          for name, value in test.items()]
            solution = _sat_solve(assertions, symbols)
            if solution is None:
                # Known baseline gap (issue #2): one infeasible
                # combination discards the whole suite.
                logger.debug(f"{test} is UNSAT, discarding all tests")
                return McdcResult(decision=decision)
            tests.append(solution)
    finally:
        pop_env()

    return McdcResult(decision=decision, tests=tests, condition_values=uniq_test,
                      expected=expected, pairs=pairs)


def _to_pyeda(tree):
    # type: (object) -> pyeda_expr.Expression
    if isinstance(tree, python_ast.Leaf):
        return pyeda_expr.exprvar(tree.atom)
    if isinstance(tree, python_ast.Not):
        return pyeda_expr.Not(_to_pyeda(tree.operand))
    if isinstance(tree, python_ast.And):
        return pyeda_expr.And(*(_to_pyeda(t) for t in tree.operands))
    if isinstance(tree, python_ast.Or):
        return pyeda_expr.Or(*(_to_pyeda(t) for t in tree.operands))
    raise TypeError("unknown decision tree node {0!r}".format(tree))


def _key(test):
    # type: (dict) -> frozenset
    return frozenset(test.items())


def _sat_solve(assertions, symbols):
    # type: (list, dict) -> Optional[dict]
    # Returns {"x": 5, "flag": True} or None if UNSAT.
    with Solver(logic="QF_LIA") as solver:
        for assertion in assertions:
            solver.add_assertion(assertion)
        if not solver.solve():
            return None
        return {name: solver.get_value(symbol).constant_value() for name, symbol in symbols.items()}
