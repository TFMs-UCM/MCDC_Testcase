import pytest

from mcdc_testcase.checker import check_mcdc, reaches


def test_mcdc_satisfied_with_independence_pairs():
    expression = "(a<10)&(b>3)"
    tests = [
        {"a": 9, "b": 4},   # a<10=T, b>3=T -> decision T
        {"a": 10, "b": 4},  # a<10=F, b>3=T -> decision F  (independence pair for a<10)
        {"a": 9, "b": 3},   # a<10=T, b>3=F -> decision F  (independence pair for b>3)
    ]

    result = check_mcdc(expression, tests)

    assert result["satisfied"] is True
    assert result["conditions"]["a < 10"] == (0, 1)
    assert result["conditions"]["b > 3"] == (0, 2)


def test_mcdc_not_satisfied_when_a_condition_has_no_pair():
    expression = "(a<10)&(b>3)"
    tests = [
        {"a": 9, "b": 4},
        {"a": 10, "b": 4},
    ]

    result = check_mcdc(expression, tests)

    assert result["satisfied"] is False
    assert result["conditions"]["a < 10"] == (0, 1)
    assert result["conditions"]["b > 3"] is None


def test_mcdc_not_satisfied_with_empty_test_suite():
    result = check_mcdc("(a<10)&(b>3)", [])

    assert result["satisfied"] is False
    assert all(pair is None for pair in result["conditions"].values())


def test_python_syntax_with_boolean_variables():
    tests = [
        {"n": 9, "flag": True},
        {"n": 10, "flag": True},
        {"n": 9, "flag": False},
    ]

    result = check_mcdc("n < 10 and flag", tests)

    assert result["satisfied"] is True
    assert result["conditions"] == {"n < 10": (0, 1), "flag": (0, 2)}


def test_chained_comparison_is_checked_as_two_conditions():
    tests = [{"x": 5}, {"x": 0}, {"x": 10}]

    result = check_mcdc("0 < x < 10", tests)

    assert result["satisfied"] is True
    assert set(result["conditions"]) == {"0 < x", "x < 10"}


def test_missing_variable_is_reported():
    with pytest.raises(ValueError, match="test case 0"):
        check_mcdc("a < 1 and b < 1", [{"a": 0}])


def test_reaches_checks_every_path_condition():
    tests = [{"x": 1, "y": 7}, {"x": 9, "y": 7}, {"x": 1, "y": 0}]

    assert reaches(["x < 5", "not y == 0"], tests) == [True, False, False]
    assert reaches([], tests) == [True, True, True]
