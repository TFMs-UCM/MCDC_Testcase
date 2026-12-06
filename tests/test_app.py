"""The report behind the Gradio UI; doesn't need gradio installed."""
import pytest

pytest.importorskip("pyeda")

from mcdc_testcase.app import generate_report, is_source_code, split_decisions


def test_split_skips_blank_lines_and_comments():
    text = "a < 1\n\n# TCAS\n  b or c  \n"

    assert split_decisions(text) == [(1, "a < 1"), (4, "b or c")]


def test_report_lists_tests_and_check_per_decision():
    report = generate_report("n < 10 and flag")

    assert "a0  n < 10" in report
    assert "Variables: n: int, flag: bool" in report
    assert "MC/DC check: satisfied" in report


def test_one_bad_decision_does_not_stop_the_others():
    report = generate_report("(x = 0)\nlen(x) > 3\n(x > 0) & (x < 0)\na or b")

    assert "Line 1: (x = 0)\n  Error: not a valid Python expression" in report
    assert "Line 2: len(x) > 3\n  Error: line 2, col 1: unsupported arithmetic" in report
    assert "Line 3: (x > 0) & (x < 0)\n  Error: decision `(x > 0) & (x < 0)` is always False" in report
    assert report.count("MC/DC check: satisfied") == 1


def test_report_explains_dependent_conditions():
    report = generate_report("x > 5 and x < 3 or y > 1")

    assert "no input makes `x > 5` True and `x < 3` True" in report
    assert "a0  x > 5: none, untestable: cannot be shown to affect the outcome on its own" in report
    assert "a2  y > 1: T1 / T2" in report
    assert "MC/DC check: satisfied (1 of 3 conditions covered, 2 untestable)" in report


def test_python_code_is_reported_per_decision():
    source = (
        "def f(n: int, flag: bool, items):\n"
        "    if n < 0:\n"
        "        return 0\n"
        "    y = n * 2\n"
        "    if y < 20 and flag:\n"
        "        return 1\n"
        "    for item in items:\n"
        "        if item > n:\n"
        "            return 2\n"
    )

    report = generate_report(source)

    assert "Function f, line 5 (if): y < 20 and flag" in report
    assert "  Reached when: `not n < 0`" in report
    assert "  Replaced: y = n * 2" in report
    assert "  As a condition on the parameters: n * 2 < 20 and flag" in report
    assert "  Other parameters (any value): items" in report
    assert "  Reaches the decision: 3 of 3 tests" in report
    assert ("Function f, line 8 (if): item > n\n"
            "  Error: depends on `item`, which changes inside the loop at line 7") in report


def test_text_without_functions_is_read_line_by_line():
    assert not is_source_code("n < 10 and flag\nx > 0")
    assert is_source_code("def f(x):\n    return x")
