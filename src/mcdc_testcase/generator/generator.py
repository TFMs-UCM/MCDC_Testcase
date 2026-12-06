# -*- coding: utf-8 -*-
"""Generate MC/DC test cases for a decision written in Python.

Pipeline:
1. ``parser.python_ast`` turns the expression into a decision tree over
   atoms ``a0, a1, ...`` plus the type of every variable.
2. The tree is built directly as a pyeda BDD (no string round-trip).
3. ``feasibility`` asks the SMT solver which combinations of atom values
   can actually happen (``x > 5`` and ``x < 3`` cannot both be true).
4. The BDD engine (``bdd_engine.path_search``) picks, for each atom, a
   pair of boolean assignments that shows its independent effect. Pairs
   that need an impossible combination are replaced by possible ones;
   atoms with no possible pair are reported as untestable.
5. Each boolean assignment is solved with an SMT solver (z3 via pysmt)
   to get concrete values for the program variables.
"""
import itertools
from dataclasses import dataclass, field
from random import Random
from typing import Iterator, Optional

from pyeda.boolalg import expr as pyeda_expr
from pyeda.boolalg.bdd import BinaryDecisionDiagram, bddvar, expr2bdd
from pysmt.environment import push_env, pop_env
from pysmt.shortcuts import Not, Solver

from mcdc_testcase.bdd_engine.path_search import run_one_pathsearch, LongestMayMerge
from mcdc_testcase.generator import logger
from mcdc_testcase.generator import smt
from mcdc_testcase.generator.feasibility import Feasibility, compute_feasibility, describe, point
from mcdc_testcase.parser import python_ast
from mcdc_testcase.parser.python_ast import Decision, UnsupportedExpression, parse_decision

# How many impossible combinations solve() may learn from the solver
# before giving up. Only used when a group of conditions sharing variables
# was too large to enumerate exactly (see feasibility.MAX_EXACT_GROUP).
MAX_LEARNED = 50

# Fresh pairs considered per condition when repairing (they are scored by
# how many other repairs could reuse their rows).
MAX_FRESH_OPTIONS = 256


@dataclass
class McdcResult:
    decision: Decision
    # Concrete inputs, e.g. [{"n": 10, "flag": True}, ...]
    tests: list = field(default_factory=list)
    # Condition values of each test, e.g. [{"a0": False, "a1": True}, ...]
    condition_values: list = field(default_factory=list)
    # Expected decision outcome for each test.
    expected: list = field(default_factory=list)
    # Independence pair per atom: {"a0": (i, j)} where tests[i] makes the
    # decision False and tests[j] makes it True.
    pairs: dict = field(default_factory=dict)
    # Atoms that no pair of possible inputs can show, with the reason:
    # {"a0": "is always False for every input"}.
    untestable: dict = field(default_factory=dict)
    # Combinations of condition values no input can produce (minimal ones),
    # e.g. ["no input makes `x > 5` True and `x < 3` True"]. Informative:
    # normal for ranges like `0 < x < 10`; problems show up in `untestable`.
    impossible: list = field(default_factory=list)


def solve(expression, reuse_h=LongestMayMerge, rng=None, assume=(), types=None):
    # type: (str | Decision, type, Optional[Random], tuple, Optional[dict]) -> McdcResult
    """Generate an MC/DC test suite for ``expression``.

    ``reuse_h`` is one of the pair-selection heuristic classes in
    ``bdd_engine.path_search``.

    ``assume`` lists conditions every test must also satisfy (decisions
    or expression strings), typically the path condition that makes a
    decision inside a function reachable; their variables become part of
    the tests. ``types`` gives known variable types (e.g. from parameter
    annotations), checked against how the variables are used.

    Raises ``SyntaxError`` / ``UnsupportedExpression`` for input the
    parser rejects and ``ValueError`` for a decision that is always True
    or always False (syntactically, or because its conditions contradict
    each other) or that can never be reached.
    """
    decision = expression if isinstance(expression, Decision) else parse_decision(expression)
    assume = [a if isinstance(a, Decision) else parse_decision(a) for a in assume]
    variables = _variables(decision, assume, types or {})
    rng = rng if rng is not None else Random(0)

    bdd = expr2bdd(_to_pyeda(decision.tree))
    if bdd.is_zero() or bdd.is_one():
        raise ValueError("decision `{0}` is always {1}, MC/DC is undefined".format(
            decision.source, bdd.is_one()))

    # A fresh pysmt environment per call, so the same name can be INT
    # in one decision and BOOL in another.
    push_env()
    try:
        symbols = smt.declare(variables)
        formulas = {atom.name: smt.atom_to_smt(atom.node, symbols) for atom in decision.atoms}
        assumptions = [(set(a.variables), smt.decision_to_smt(a, symbols)) for a in assume]
        required = [formula for _, formula in assumptions]
        if required and _sat_solve(required, symbols) is None:
            raise ValueError("decision `{0}` can never be reached: the conditions needed to "
                             "reach it contradict each other".format(decision.source))
        feasibility = compute_feasibility(decision, formulas, assumptions)
        _check_not_constant(decision, bdd, feasibility, reached=bool(assume))
        engine_pairs = _engine_pairs(bdd, reuse_h, rng)

        order = [atom.name for atom in decision.atoms]
        for _ in range(MAX_LEARNED):
            chosen, untestable = _select_pairs(decision, bdd, engine_pairs, feasibility, reached=bool(assume))
            rows = sorted({_key(row): row for pair in chosen.values() for row in pair}.values(),
                          key=lambda row: [row[name] for name in order])
            logger.debug(f"Boolean test cases: {rows}")
            tests, rejected = [], None
            for row in rows:
                assertions = [formulas[name] if value else Not(formulas[name])
                              for name, value in row.items()]
                solution = _sat_solve(assertions + required, symbols)
                if solution is None:
                    rejected = row
                    break
                tests.append(solution)
            if rejected is None:
                break
            # Only reachable when feasibility is not exact: learn and retry.
            logger.debug(f"{rejected} is UNSAT, forbidding it")
            feasibility.forbid(rejected)
        else:
            raise RuntimeError("no possible inputs found for `{0}` after {1} attempts".format(
                decision.source, MAX_LEARNED))
    finally:
        pop_env()

    index = {_key(row): i for i, row in enumerate(rows)}
    pairs = {name: (index[_key(row_false)], index[_key(row_true)])
             for name, (row_false, row_true) in chosen.items()}
    expected = [bdd.restrict(point(row)).is_one() for row in rows]
    impossible = ["no input makes " + describe(row, decision) for row in feasibility.impossible]
    return McdcResult(decision=decision, tests=tests, condition_values=rows, expected=expected,
                      pairs=pairs, untestable=untestable, impossible=impossible)


def _variables(decision, assume, types):
    # type: (Decision, list, dict) -> dict
    # Types of every variable of the decision and the assumptions; a
    # variable used as a number in one place and as a boolean in another,
    # or contradicting its annotation, is an error.
    kinds = {"int": "a number", "bool": "a boolean"}
    merged = dict(decision.variables)
    for condition in assume:
        for name, typ in condition.variables.items():
            if merged.setdefault(name, typ) != typ:
                raise UnsupportedExpression(
                    "`{0}` is used as {1} in the decision but as {2} in a condition needed "
                    "to reach it".format(name, kinds[merged[name]], kinds[typ]))
    for name, typ in types.items():
        if name in merged and merged[name] != typ:
            raise UnsupportedExpression("`{0}` is annotated `{1}` but used as {2}".format(
                name, typ, kinds[merged[name]]))
    return merged


def _check_not_constant(decision, bdd, feasibility, reached=False):
    # type: (Decision, BinaryDecisionDiagram, Feasibility, bool) -> None
    # The decision may be constant only on the inputs that can happen,
    # e.g. ((x > 0) and (y < 0)) and ((x < 0) and (y > 0)), or, inside a
    # function, on the inputs that reach it.
    for outcome, rest in ((False, bdd), (True, ~bdd)):
        if (rest & feasibility.constraint).is_zero():
            why = ("for every input that reaches it" if reached else
                   "for every possible input (its conditions contradict each other)")
            raise ValueError("decision `{0}` is always {1} {2}, MC/DC is undefined"
                             .format(decision.source, outcome, why))


def _engine_pairs(bdd, reuse_h, rng):
    # type: (BinaryDecisionDiagram, type, Random) -> dict
    # {"a0": ({"a0": False, "a1": True}, {"a0": True, "a1": True})}, false outcome first.
    test_case_pairs, _, _ = run_one_pathsearch(bdd, reuse_h, rng)
    return {str(condition): tuple({str(k): bool(v) for k, v in path.items()} for path in pair)
            for condition, pair in test_case_pairs.items()}


def _select_pairs(decision, bdd, engine_pairs, feasibility, reached=False):
    # type: (Decision, BinaryDecisionDiagram, dict, Feasibility, bool) -> tuple
    """One unique-cause pair per atom whose two rows are both possible.

    Returns ``(chosen, untestable)``: ``chosen`` maps an atom to its
    ``(row_false, row_true)``, rows giving a value to every atom;
    ``untestable`` maps atoms without a possible pair to the reason.
    """
    names = [atom.name for atom in decision.atoms]
    chosen, untestable, rows, to_repair = {}, {}, [], {}

    def choose(name, others):
        pair = [{n: others[n] if n != name else value for n in names} for value in (False, True)]
        if bdd.restrict(point(pair[0])).is_one():
            pair.reverse()
        for row in pair:
            if row not in rows:
                rows.append(row)
        chosen[name] = tuple(pair)

    # Pass 1: keep the engine's pair wherever both of its rows can happen
    # (so decisions without dependent conditions keep the engine's suite).
    for name in names:
        var = bddvar(name)
        # ∂D/∂c: values of the other atoms for which flipping c flips D.
        flips = bdd.restrict({var: 1}) ^ bdd.restrict({var: 0})
        if flips.is_zero():
            untestable[name] = "never changes the outcome of the decision (redundant condition)"
            continue
        # ... and for which both values of c can actually happen.
        both = feasibility.constraint.restrict({var: 0}) & feasibility.constraint.restrict({var: 1})
        candidates = flips & both
        if candidates.is_zero():
            untestable[name] = _untestable_reason(name, decision, feasibility, reached)
            continue
        others = _from_engine(name, names, candidates, engine_pairs.get(name))
        if others is None:
            to_repair[name] = candidates
        else:
            choose(name, others)

    # Pass 2: replace the impossible ones. Pick the pair that minimises the
    # new rows it adds plus an estimate of what the remaining repairs will
    # still need once its rows exist (a one-step lookahead).
    pending = dict(to_repair)
    for name, candidates in to_repair.items():
        del pending[name]
        best = min(_options(name, names, candidates, rows),
                   key=lambda option: option[0] + _lookahead(name, option[1], pending, rows))
        choose(name, best[1])
    return chosen, untestable


def _options(name, names, candidates, rows):
    # type: (str, list, BinaryDecisionDiagram, list) -> Iterator[tuple]
    # (new rows needed, values of the other atoms) for possible pairs of `name`.
    for row in rows:
        others = {n: v for n, v in row.items() if n != name}
        if candidates.restrict(point(others)).is_one():
            yield _new_rows(row, name, rows), others
    for others in itertools.islice(_assignments(candidates, names, name), MAX_FRESH_OPTIONS):
        yield 2, others


def _new_rows(row, name, rows):
    # type: (dict, str, list) -> int
    # Rows to add for the pair of `name` built on `row` (which is in `rows`).
    return 0 if dict(row, **{name: not row[name]}) in rows else 1


def _assignments(candidates, names, name):
    # type: (BinaryDecisionDiagram, list, str) -> Iterator[dict]
    # Every assignment of the atoms other than `name` that `candidates` allows.
    for partial in candidates.satisfy_all():
        partial = {str(k): bool(v) for k, v in partial.items()}
        free = [n for n in names if n != name and n not in partial]
        for values in itertools.product([False, True], repeat=len(free)):
            yield dict(partial, **dict(zip(free, values)))


def _lookahead(name, others, pending, rows):
    # type: (str, dict, dict, list) -> int
    # New rows the pending repairs would need if this pair were chosen,
    # each counted on its own: 0 or 1 when reusing a row, 2 otherwise.
    extended = rows + [row for row in (dict(others, **{name: v}) for v in (False, True))
                       if row not in rows]
    total = 0
    for other, candidates in pending.items():
        costs = [_new_rows(row, other, extended) for row in extended
                 if candidates.restrict(point({n: v for n, v in row.items() if n != other})).is_one()]
        total += min(costs, default=2)
    return total


def _from_engine(name, names, candidates, engine_pair):
    # type: (str, list, BinaryDecisionDiagram, Optional[tuple]) -> Optional[dict]
    # Values of the other atoms in the engine's pair for `name`, if possible.
    if engine_pair is None:
        return None
    others = {n: v for n, v in engine_pair[0].items() if n != name}
    rest = candidates.restrict(point(others))
    if rest.is_zero():
        return None
    # The engine leaves out atoms the decision does not depend on.
    return _complete(others, rest, names, name)


def _complete(fixed, candidates, names, name):
    # type: (dict, BinaryDecisionDiagram, list, str) -> dict
    # Extend `fixed` to all atoms but `name` inside `candidates`; atoms the
    # BDD does not mention can take any value, so they get False.
    others = dict(fixed)
    others.update({str(k): bool(v) for k, v in (candidates.satisfy_one() or {}).items()})
    for n in names:
        if n != name and n not in others:
            others[n] = False
    return others


def _untestable_reason(name, decision, feasibility, reached=False):
    # type: (str, Decision, Feasibility, bool) -> str
    constraint, var = feasibility.constraint, bddvar(name)
    for value in (True, False):
        if constraint.restrict({var: int(not value)}).is_zero():
            return "is always {0} for every {1}".format(
                value, "input that reaches the decision" if reached else "possible input")
    others = ", ".join("`{0}`".format(decision.atom(n).text)
                       for n in feasibility.group_of(name) if n != name)
    if not others:  # coupled only through the conditions needed to reach the decision
        return ("cannot be shown to affect the outcome on its own among the inputs that "
                "reach the decision")
    return ("cannot be shown to affect the outcome on its own: wherever it would, "
            "it cannot change without {0} changing too (shared variables)".format(others))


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
