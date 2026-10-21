"""Regression tests for the inherited ``generator.solve`` pipeline.

These exercise the baseline behaviour documented while scoping this
project: some numeric decisions already work, others crash or return no
tests. The ``xfail`` cases are exactly that: known baseline gaps to fix,
not scenarios we expect to stay broken forever.

Requires ``pyeda`` (needs a C compiler to install) in addition to
``pysmt``/``z3-solver``, so the whole module is skipped when it is not
available.
"""
from random import Random

import pytest

pyeda = pytest.importorskip("pyeda")

from mcdc_testcase.generator.generator import solve
from mcdc_testcase.bdd_engine.path_search import LongestMayMerge



def _solve(expression):
    return solve(expression, reuse_h=LongestMayMerge, rng=Random(0))


def test_single_condition():
    solutions = _solve("(n < 10)")
    assert len(solutions) == 2


def test_two_independent_conditions():
    solutions = _solve("(a > 10) & (b < 9)")
    assert len(solutions) == 3


def test_linear_arithmetic_condition():
    solutions = _solve("(a + b < 10) & (b < 9)")
    assert len(solutions) > 0


@pytest.mark.xfail(reason="dependent conditions (x>5 vs x<3) yield one UNSAT combination, which discards all tests")
def test_dependent_conditions_return_no_tests():
    solutions = _solve("(x > 5) & (x < 3) | (y > 1)")
    assert solutions != []


@pytest.mark.xfail(reason="only single-letter variable names are pre-declared as INT symbols")
def test_multi_letter_variable_name():
    _solve("(count < 10)")


@pytest.mark.xfail(reason="all symbols are declared as INT, so plain booleans cannot be mixed with numeric comparisons")
def test_plain_boolean_variables():
    _solve("(a & b)")


@pytest.mark.xfail(reason="only '&', '|' and '=' are accepted; Python syntax like 'and'/'==' is not")
def test_python_syntax_not_accepted():
    _solve("(n < 10) and (b == 3)")
