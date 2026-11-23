"""Which combinations of condition values can happen."""
import pytest

pytest.importorskip("pyeda")

from pysmt.environment import push_env, pop_env

from mcdc_testcase.generator import feasibility, smt
from mcdc_testcase.parser.python_ast import parse_decision


def _feasibility(expression):
    decision = parse_decision(expression)
    push_env()
    try:
        symbols = smt.declare(decision.variables)
        formulas = {a.name: smt.atom_to_smt(a.node, symbols) for a in decision.atoms}
        return decision, feasibility.compute_feasibility(decision, formulas)
    finally:
        pop_env()


def test_conditions_are_grouped_by_shared_variables():
    _, result = _feasibility("x > 5 and y or x + z < 3 and w")

    assert result.groups == [["a0", "a2"], ["a1"], ["a3"]]


def test_independent_conditions_allow_every_combination():
    _, result = _feasibility("a > 1 and b < 2")

    assert result.constraint.is_one()
    assert result.impossible == []
    assert result.exact


def test_impossible_combinations_are_minimal_and_explained():
    decision, result = _feasibility("x > 5 and x < 3 or y > 1")

    assert result.impossible == [{"a0": True, "a1": True}]
    assert feasibility.describe(result.impossible[0], decision) == "`x > 5` True and `x < 3` True"
    assert not result.allows({"a0": True, "a1": True, "a2": False})
    assert result.allows({"a0": True, "a1": False, "a2": False})


def test_forbid_learns_a_combination():
    _, result = _feasibility("a > 1 and b < 2")

    result.forbid({"a0": True, "a1": True})

    assert not result.allows({"a0": True, "a1": True})
    assert result.allows({"a0": False, "a1": True})


def test_large_groups_only_get_pairwise_constraints(monkeypatch):
    monkeypatch.setattr(feasibility, "MAX_EXACT_GROUP", 1)

    _, result = _feasibility("x > 5 and x < 3 or y > 1")

    assert not result.exact
    assert not result.allows({"a0": True, "a1": True, "a2": True})
