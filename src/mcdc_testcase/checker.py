# -*- coding: utf-8 -*-
"""Independent MC/DC checker.

Given a decision written in Python and a set of concrete test cases,
verify that the tests actually satisfy the MC/DC criterion: every
condition in the decision must have at least one pair of tests where
that condition's value changes, every other condition stays fixed, and
the decision's outcome changes too (unique-cause MC/DC).

It shares only the parser with the generator. Conditions are evaluated
by Python itself (not through the SMT translation or the BDD engine),
so it can validate test suites regardless of how they were produced.
"""
import ast

from mcdc_testcase.parser.python_ast import Decision, parse_decision


def check_mcdc(expression, test_cases):
    # type: (str | Decision, list) -> dict
    """Check whether ``test_cases`` satisfies MC/DC for ``expression``.

    ``test_cases`` is a list of dicts mapping variable name to a
    concrete value, e.g. ``[{"a": 9, "flag": True}, {"a": 10, "flag": True}]``
    (the format of ``generator.solve(...).tests``).

    Returns a dict with:
      - ``satisfied``: True iff every condition has an independence pair.
      - ``conditions``: for each condition (its source text, e.g.
        ``"a < 10"``), the pair of test indices that proves
        independence, or None if no such pair exists in ``test_cases``.
    """
    decision = expression if isinstance(expression, Decision) else parse_decision(expression)

    decisions = _evaluate_all(decision.node, test_cases)
    condition_values = [_evaluate_all(atom.node, test_cases) for atom in decision.atoms]

    report = {}
    for atom, values in zip(decision.atoms, condition_values):
        report[atom.text] = _find_independence_pair(values, condition_values, decisions)

    return {
        "satisfied": all(pair is not None for pair in report.values()),
        "conditions": report,
    }


def _evaluate_all(node, test_cases):
    # type: (ast.expr, list) -> list
    # The parser only accepts names, integer constants, arithmetic,
    # comparisons and boolean operators, so evaluating without builtins
    # can't run anything else.
    code = compile(ast.Expression(body=node), "<decision>", "eval")
    values = []
    for i, test in enumerate(test_cases):
        try:
            values.append(bool(eval(code, {"__builtins__": {}}, dict(test))))
        except NameError as error:
            raise ValueError("test case {0} {1}: {2}".format(i, test, error)) from error
    return values


def _find_independence_pair(target_values, all_condition_values, decisions):
    # type: (list, list, list) -> tuple
    n = len(decisions)
    for i in range(n):
        for j in range(i + 1, n):
            if target_values[i] == target_values[j]:
                continue
            if decisions[i] == decisions[j]:
                continue
            others_fixed = all(
                values[i] == values[j]
                for values in all_condition_values
                if values is not target_values
            )
            if others_fixed:
                return (i, j)
    return None
