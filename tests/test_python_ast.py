import ast

import pytest

from mcdc_testcase.parser.python_ast import (
    And, Leaf, Not, Or, UnsupportedExpression, parse_decision,
)


def test_atoms_are_numbered_in_source_order():
    decision = parse_decision("n < 10 and not flag or count == 3")

    assert [(a.name, a.text) for a in decision.atoms] == [
        ("a0", "n < 10"), ("a1", "flag"), ("a2", "count == 3"),
    ]
    assert decision.tree == Or((And((Leaf("a0"), Not(Leaf("a1")))), Leaf("a2")))


def test_types_are_inferred_per_variable():
    decision = parse_decision("n + 2 * m < 10 and flag")

    assert decision.variables == {"n": "int", "m": "int", "flag": "bool"}


def test_names_keep_their_case():
    decision = parse_decision("Count < 10")

    assert decision.variables == {"Count": "int"}


def test_chained_comparison_is_two_conditions():
    decision = parse_decision("0 < x < 10")

    assert [a.text for a in decision.atoms] == ["0 < x", "x < 10"]
    assert decision.tree == And((Leaf("a0"), Leaf("a1")))


def test_bitwise_operators_between_booleans_are_logical():
    decision = parse_decision("(a > 10) & (b < 9) | c")

    assert decision.tree == Or((And((Leaf("a0"), Leaf("a1"))), Leaf("a2")))


def test_identical_conditions_share_one_atom():
    decision = parse_decision("(x > 5 and y) or (x > 5 and z)")

    assert [a.text for a in decision.atoms] == ["x > 5", "y", "z"]


def test_atom_positions_follow_the_given_line():
    decision = parse_decision("a < 1 or b", lineno=12)

    assert [(a.lineno, a.col_offset) for a in decision.atoms] == [(12, 0), (12, 9)]


def test_the_input_ast_is_not_modified():
    node = ast.parse("0 < x < 10", mode="eval").body
    before = ast.dump(node)

    from mcdc_testcase.parser.python_ast import decision_from_ast
    decision_from_ast(node)

    assert ast.dump(node) == before


@pytest.mark.parametrize("expression, message", [
    ("len(x) > 3", "unsupported arithmetic"),
    ("x * y > 3", "non-linear multiplication"),
    ("x > 1.5", "only integer constants"),
    ("x in y", "unsupported comparison operator"),
    ("x + 1", "not a condition"),
    ("x & 1", "bitwise operation on non-boolean operands"),
    ("True or x > 1", "constant condition"),
    ("3 < 5", "condition has no variables"),
    ("x > 1 and x", "used both as a number and as a boolean"),
])
def test_unsupported_expressions_are_rejected_with_a_reason(expression, message):
    with pytest.raises(UnsupportedExpression, match=message):
        parse_decision(expression)


def test_legacy_assignment_syntax_is_a_syntax_error():
    with pytest.raises(SyntaxError):
        parse_decision("(x = 0) & (y = 0)")
