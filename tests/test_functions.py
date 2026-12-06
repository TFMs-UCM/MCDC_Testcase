"""Tests for decisions inside functions, checked by running the functions.

Every generated test is executed against the real function, with the
decision's `if`/`while` instrumented to record whether it was reached and
what it evaluated to (first evaluation for a `while`). That checks the
whole chain: extraction, path condition, generation.
"""
import ast
import textwrap
from pathlib import Path

import pytest

pytest.importorskip("pyeda")

from mcdc_testcase.checker import check_mcdc, reaches
from mcdc_testcase.generator.generator import solve
from mcdc_testcase.parser.extract import extract_decisions
from mcdc_testcase.parser.python_ast import UnsupportedExpression

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "python_functions.py"

SOURCE = textwrap.dedent("""
    LIMIT = 100

    def classify(n: int, flag: bool):
        if n < 0:
            return "negative"
        y = n * 2
        if n > LIMIT:
            return "big"
        elif y < 20 and flag:
            return "small"
        while y > 0 and not flag:
            y -= 1
        return "other"

    def branches(a: int, b: int, c: bool):
        if a > 0:
            if b > 0:
                return 1
        else:
            if c:
                return 2
        if a + b > 5:
            return 3

    def reassigned(n: int, m: int):
        n = n + 1
        n *= 2
        if n > 10 and m < n:
            return 1

    def dead_after_guard(x: int, y: int):
        if x > 10:
            return 0
        if x > 20 or y < 0:
            return 1
""")


def _run_and_record(source):
    # Load `source` with every if/while test wrapped in a recorder.
    seen = {}

    class Probe(ast.NodeTransformer):
        def _wrap(self, node):
            node.test = ast.Call(ast.Name("_probe", ast.Load()),
                                 [ast.Constant(node.test.lineno), node.test], [])
            self.generic_visit(node)
            return node
        visit_If = visit_While = _wrap

    def probe(line, value):
        seen.setdefault(line, bool(value))
        return value

    module = ast.fix_missing_locations(Probe().visit(ast.parse(source)))
    namespace = {"_probe": probe}
    exec(compile(module, "<functions>", "exec"), namespace)
    return namespace, seen


def _function(namespace, qualname):
    obj = namespace[qualname.split(".")[0]]
    for part in qualname.split(".")[1:]:
        obj = getattr(obj, part)
    return obj


def _check_by_execution(source, defaults=None):
    namespace, seen = _run_and_record(source)
    checked = 0
    for found in extract_decisions(source):
        if found.decision is None:
            continue
        try:
            result = solve(found.decision, assume=found.path, types=found.types)
        except ValueError:
            continue
        report = check_mcdc(found.decision, result.tests)["conditions"]
        for atom in found.decision.atoms:
            assert (report[atom.text] is None) == (atom.name in result.untestable), (found.lineno, report)
        assert all(reaches(found.path, result.tests))
        function = _function(namespace, found.function)
        for test, expected in zip(result.tests, result.expected):
            args = {p: test.get(p, (defaults or {}).get(p, 0)) for p in found.parameters if p != "self"}
            seen.clear()
            try:
                function(None, **args) if "self" in found.parameters else function(**args)
            except Exception:
                pass  # raising after the decision is the function's own behaviour
            assert seen.get(found.lineno) == expected, (found.function, found.lineno, args)
            checked += 1
    return checked


def test_generated_tests_reach_each_decision_with_the_expected_outcome():
    assert _check_by_execution(SOURCE) == 25


def test_example_functions_by_execution():
    assert _check_by_execution(EXAMPLES.read_text(), defaults={"items": []}) == 29


def test_condition_impossible_after_an_early_return_is_untestable():
    found = {d.lineno: d for d in extract_decisions(SOURCE)}[35]

    result = solve(found.decision, assume=found.path, types=found.types)

    assert result.untestable == {"a0": "is always False for every input that reaches the decision"}
    assert len(result.tests) == 2


def test_decision_always_false_where_it_is_reached():
    with pytest.raises(ValueError, match="always False for every input that reaches it"):
        solve("x < 3", assume=["x > 5"])


def test_unreachable_decision():
    with pytest.raises(ValueError, match="can never be reached"):
        solve("y > 0", assume=["x > 5", "x < 3"])


def test_path_variables_are_part_of_the_tests():
    result = solve("n < 10", assume=["m > 3"])

    assert all(set(test) == {"n", "m"} and test["m"] > 3 for test in result.tests)


def test_annotations_must_match_the_use():
    with pytest.raises(UnsupportedExpression, match="`flag` is annotated `int` but used as a boolean"):
        solve("flag and x > 0", types={"flag": "int", "x": "int"})


def test_variable_used_differently_in_the_path():
    with pytest.raises(UnsupportedExpression, match="used as a boolean in the decision"):
        solve("flag", assume=["flag > 3"])
