"""The report behind the Gradio UI; doesn't need gradio installed."""
import pytest

pytest.importorskip("pyeda")

from mcdc_testcase.app import generate_report, split_decisions


def test_split_skips_blank_lines_and_comments():
    text = "a < 1\n\n# TCAS\n  b or c  \n"

    assert split_decisions(text) == [(1, "a < 1"), (4, "b or c")]


def test_report_lists_tests_and_check_per_decision():
    report = generate_report("n < 10 and flag")

    assert "a0  n < 10" in report
    assert "Variables: n: int, flag: bool" in report
    assert "MC/DC check: satisfied" in report


def test_one_bad_decision_does_not_stop_the_others():
    report = generate_report("(x = 0)\nlen(x) > 3\nx > 5 and x < 3 or y > 1\na or b")

    assert "Line 1: (x = 0)\n  Error: not a valid Python expression" in report
    assert "Line 2: len(x) > 3\n  Error: line 2, col 1: unsupported arithmetic" in report
    assert "No test suite" in report
    assert report.count("MC/DC check: satisfied") == 1
