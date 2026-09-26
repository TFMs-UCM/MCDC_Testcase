# -*- coding: utf-8 -*-
"""Independent MC/DC checker.

Given a decision (expressed in the same syntax accepted by
``mcdc_testcase.generator.generator.solve``) and a set of concrete test
cases, verify that the tests actually satisfy the MC/DC criterion: every
condition in the decision must have at least one pair of tests where
that condition's value changes, every other condition stays fixed, and
the decision's outcome changes too (unique-cause MC/DC).

This module is independent from the BDD/SAT generation pipeline in
``bdd_engine`` and ``generator``, so it can be used to validate test
suites regardless of how they were produced.
"""
import string

from pysmt.parsing import parse
from pysmt.shortcuts import Symbol, Int
from pysmt.typing import INT

_INT_VARIABLES = {s: Symbol(s, INT) for s in string.ascii_lowercase}


def _parse(expression):
    # type: (str) -> object
    return parse(expression.lower())


def _evaluate(node, assignment):
    # type: (object, dict) -> bool
    mapping = {
        _INT_VARIABLES[name]: Int(value)
        for name, value in assignment.items()
        if name in _INT_VARIABLES
    }
    return node.substitute(mapping).simplify().is_true()


def check_mcdc(expression, test_cases):
    # type: (str, list) -> dict
    """Check whether ``test_cases`` satisfies MC/DC for ``expression``.

    ``test_cases`` is a list of dicts mapping variable name to a
    concrete integer value, e.g. ``[{"a": 9, "b": 4}, {"a": 10, "b": 4}]``
    (the format produced by ``generator.solve``).

    Returns a dict with:
      - ``satisfied``: True iff every condition has an independence pair.
      - ``conditions``: for each condition (its string form), the pair of
        test indices that proves independence, or None if no such pair
        exists in ``test_cases``.
    """
    formula = _parse(expression)
    conditions = list(formula.get_atoms())

    decisions = [_evaluate(formula, test) for test in test_cases]
    condition_values = [
        [_evaluate(condition, test) for test in test_cases]
        for condition in conditions
    ]

    report = {}
    for condition, values in zip(conditions, condition_values):
        pair = _find_independence_pair(values, condition_values, decisions)
        report[str(condition)] = pair

    return {
        "satisfied": all(pair is not None for pair in report.values()),
        "conditions": report,
    }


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
