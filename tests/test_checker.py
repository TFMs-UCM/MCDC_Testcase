from mcdc_testcase.checker import check_mcdc


def test_mcdc_satisfied_with_independence_pairs():
    expression = "(a<10)&(b>3)"
    tests = [
        {"a": 9, "b": 4},   # a<10=T, b>3=T -> decision T
        {"a": 10, "b": 4},  # a<10=F, b>3=T -> decision F  (independence pair for a<10)
        {"a": 9, "b": 3},   # a<10=T, b>3=F -> decision F  (independence pair for b>3)
    ]

    result = check_mcdc(expression, tests)

    assert result["satisfied"] is True
    assert result["conditions"]["(a < 10)"] == (0, 1)
    assert result["conditions"]["(3 < b)"] == (0, 2)


def test_mcdc_not_satisfied_when_a_condition_has_no_pair():
    expression = "(a<10)&(b>3)"
    tests = [
        {"a": 9, "b": 4},
        {"a": 10, "b": 4},
    ]

    result = check_mcdc(expression, tests)

    assert result["satisfied"] is False
    assert result["conditions"]["(a < 10)"] == (0, 1)
    assert result["conditions"]["(3 < b)"] is None


def test_mcdc_not_satisfied_with_empty_test_suite():
    result = check_mcdc("(a<10)&(b>3)", [])

    assert result["satisfied"] is False
    assert all(pair is None for pair in result["conditions"].values())
