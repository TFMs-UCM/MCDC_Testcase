"""Tests for ``generator.solve``.

Every generated suite is validated with the independent
``check_mcdc``. The ``xfail`` case is a known baseline gap to fix, not a
scenario we expect to stay broken forever.

Requires ``pyeda`` (needs a C compiler to install) in addition to
``pysmt``/``z3-solver``, so the whole module is skipped when it is not
available.
"""
from random import Random

import pytest

pyeda = pytest.importorskip("pyeda")

from mcdc_testcase.checker import check_mcdc
from mcdc_testcase.generator.generator import solve
from mcdc_testcase.bdd_engine.path_search import LongestMayMerge
from mcdc_testcase.parser.python_ast import UnsupportedExpression


def _solve(expression):
    return solve(expression, reuse_h=LongestMayMerge, rng=Random(0))


def _assert_mcdc(expression):
    result = _solve(expression)
    report = check_mcdc(expression, result.tests)
    assert report["satisfied"], report
    return result


def test_single_condition():
    result = _assert_mcdc("n < 10")
    assert len(result.tests) == 2


def test_two_independent_conditions():
    result = _assert_mcdc("(a > 10) & (b < 9)")
    assert len(result.tests) == 3


def test_linear_arithmetic_condition():
    _assert_mcdc("(a + b < 10) & (b < 9)")


def test_multiplication_by_constant():
    _assert_mcdc("(a*2<10)&(b<9)|(c>1)&(d-b>10)")


@pytest.mark.xfail(reason="dependent conditions (x>5 vs x<3) yield one UNSAT combination, which discards all tests")
def test_dependent_conditions_return_no_tests():
    result = _solve("x > 5 and x < 3 or y > 1")
    assert result.tests != []


def test_multi_letter_variable_name():
    result = _assert_mcdc("count < 10")
    assert set(result.tests[0]) == {"count"}


def test_names_keep_their_case():
    result = _assert_mcdc("Count < 10")
    assert set(result.tests[0]) == {"Count"}


def test_plain_boolean_variables():
    result = _assert_mcdc("a and b")
    assert all(isinstance(v, bool) for test in result.tests for v in test.values())


@pytest.mark.parametrize("expression", [
    "n < 10 and flag",
    "a == 3 or not b",
    "0 < x < 10",
    "(n < 10) and (b == 3)",
    "x != 0 and -x < 5",
])
def test_python_syntax(expression):
    _assert_mcdc(expression)


def test_mixed_int_and_bool_values():
    result = _assert_mcdc("n < 10 and flag")
    for test in result.tests:
        assert isinstance(test["n"], int) and not isinstance(test["n"], bool)
        assert isinstance(test["flag"], bool)


def test_same_name_can_change_type_between_decisions():
    _assert_mcdc("flag")
    _assert_mcdc("flag > 3")


def test_pairs_point_to_tests_with_opposite_outcomes():
    result = _solve("(a<10) & ((b<1)|(c<1)) & ((d>10)|(e<12))")
    assert set(result.pairs) == {atom.name for atom in result.decision.atoms}
    for i, j in result.pairs.values():
        assert result.expected[i] is False and result.expected[j] is True


def test_constant_decision_is_rejected():
    with pytest.raises(ValueError, match="always True"):
        _solve("x > 1 or not x > 1")


def test_unsupported_expression_is_rejected():
    with pytest.raises(UnsupportedExpression):
        _solve("len(x) > 3")
