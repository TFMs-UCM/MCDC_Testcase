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


def _assert_mcdc_for_testable(expression, untestable):
    # Every condition is either covered or reported untestable (with a reason).
    result = _solve(expression)
    report = check_mcdc(expression, result.tests)["conditions"]
    texts = {result.decision.atom(name).text for name in result.untestable}
    assert texts == set(untestable), result.untestable
    for atom in result.decision.atoms:
        assert (report[atom.text] is None) == (atom.name in result.untestable), report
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


def test_dependent_conditions_keep_the_testable_ones():
    # x > 5 and x < 3 can never both hold, so neither can be shown;
    # y > 1 still gets its pair instead of the whole suite being lost.
    result = _assert_mcdc_for_testable("x > 5 and x < 3 or y > 1", untestable=["x > 5", "x < 3"])
    assert len(result.tests) == 2
    assert result.impossible == ["no input makes `x > 5` True and `x < 3` True"]
    assert "cannot be shown to affect the outcome on its own" in result.untestable["a0"]


@pytest.mark.parametrize("expression", [
    # Every pair the engine proposes needs x > 5 and x < 3 together.
    "(x > 5 and y) or (x < 3 and z)",
    # Only all three comparisons together are impossible.
    "(x > 2 and y > 2) or (x + y < 4 and z)",
    "(x < 0 or x > 10) and (y > x or z)",
    "(a > b and b > c) or (c > a and d)",
])
def test_dependent_conditions_that_are_all_testable(expression):
    # Impossible pairs are replaced, and the repair still reaches n + 1
    # (the minimum, checked by brute force for these decisions).
    result = _assert_mcdc(expression)
    assert len(result.tests) == len(result.decision.atoms) + 1


def test_same_condition_written_twice_is_untestable():
    _assert_mcdc_for_testable("(x > 5 and y) or (5 < x and z)", untestable=["x > 5", "5 < x"])


def test_redundant_condition_is_untestable():
    result = _assert_mcdc_for_testable("a or (a and b)", untestable=["b"])
    assert "redundant" in result.untestable["a1"]


def test_condition_that_never_changes_is_untestable():
    result = _assert_mcdc_for_testable("x - x > 0 or y", untestable=["x - x > 0"])
    assert result.untestable["a0"] == "is always False for every possible input"


def test_contradictory_decision_is_rejected():
    with pytest.raises(ValueError, match="always False for every possible input"):
        _solve("((x > 0) & (y < 0)) & ((x < 0) & (y > 0))")


def test_large_groups_learn_impossible_combinations(monkeypatch):
    # Force the pairwise-only path: everything missed is learned from UNSAT rows.
    from mcdc_testcase.generator import feasibility
    monkeypatch.setattr(feasibility, "MAX_EXACT_GROUP", 1)
    _assert_mcdc("(x > 5 and y) or (x < 3 and z)")
    _assert_mcdc_for_testable("x > 5 and x < 3 or y > 1", untestable=["x > 5", "x < 3"])


@pytest.mark.parametrize("max_exact", [10, 1])
def test_three_way_dependency(monkeypatch, max_exact):
    # No two of x > 2, y > 2, x + y < 4 conflict; only all three together.
    # With max_exact = 1 that is only discovered by learning from UNSAT rows.
    from mcdc_testcase.generator import feasibility
    monkeypatch.setattr(feasibility, "MAX_EXACT_GROUP", max_exact)
    # The conjunction can never hold, so the decision is just `z`.
    _assert_mcdc_for_testable("(x > 2 and y > 2 and x + y < 4) or z",
                              untestable=["x > 2", "y > 2", "x + y < 4"])
    # Here every condition can still be shown.
    _assert_mcdc("(x > 2 and y > 2) or (x + y < 4 and z)")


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
