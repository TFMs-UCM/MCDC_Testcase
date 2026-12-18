"""Finding if/elif/while decisions in functions (pure, no pyeda needed)."""
import textwrap

from mcdc_testcase.parser.extract import extract_decisions


def _decisions(source):
    return {d.lineno: d for d in extract_decisions(textwrap.dedent(source))}


def _path(decision):
    return [p.source for p in decision.path]


def test_finds_if_elif_and_while_with_their_function():
    found = _decisions("""
        def f(n: int, flag: bool):
            if n < 0:
                return 1
            elif flag:
                return 2
            while n > 10:
                n -= 1
    """)

    assert [(d.function, d.kind, d.text) for d in found.values()] == [
        ("f", "if", "n < 0"), ("f", "elif", "flag"), ("f", "while", "n > 10")]
    assert found[3].types == {"n": "int", "flag": "bool"}
    assert found[3].parameters == ["n", "flag"]


def test_methods_and_nested_functions_get_qualified_names():
    found = _decisions("""
        class Account:
            def withdraw(self, amount: int):
                if amount > 0:
                    return True
                def helper(x: int):
                    if x < 1:
                        return 0
    """)

    assert [d.function for d in found.values()] == ["Account.withdraw", "Account.withdraw.helper"]


def test_locals_and_module_constants_are_replaced():
    found = _decisions("""
        LIMIT = 100
        def f(n: int):
            y = n * 2
            y += 1
            if y > LIMIT:
                return 1
    """)

    decision = found[6]
    assert decision.decision.source == "n * 2 + 1 > 100"
    assert decision.substituted == {"y": "n * 2 + 1", "LIMIT": "100"}


def test_reassigned_parameter_is_traced():
    found = _decisions("""
        def f(n: int):
            n = n + 1
            if n > 10:
                return 1
    """)

    assert found[4].decision.source == "n + 1 > 10"


def test_early_returns_elif_and_assert_build_the_path():
    found = _decisions("""
        def f(n: int, flag: bool):
            assert n != 3
            if n < 0:
                return 0
            if n > 100:
                return 1
            elif n < 10 and flag:
                return 2
            if n == 50:
                return 3
    """)

    assert _path(found[4]) == ["n != 3"]
    assert _path(found[8]) == ["n != 3", "not n < 0", "not n > 100"]
    assert _path(found[10]) == ["n != 3", "not n < 0", "not n > 100", "not (n < 10 and flag)"]


def test_nested_if_requires_the_enclosing_condition():
    found = _decisions("""
        def f(a: int, b: int):
            if a > 0:
                if b > 0:
                    return 1
            else:
                if b < 5:
                    return 2
    """)

    assert _path(found[4]) == ["a > 0"]
    assert found[7].kind == "elif"  # `else: if` and `elif` are the same AST
    assert _path(found[7]) == ["not a > 0"]


def test_branches_that_both_fall_through_are_combined():
    found = _decisions("""
        def f(a: int, b: int, c: bool):
            if a > 0:
                if b > 0:
                    return 1
            else:
                if c:
                    return 2
            if a + b > 5:
                return 3
    """)

    assert _path(found[9]) == ["a > 0 and (not b > 0) or (not a > 0 and (not c))"]


def test_while_is_tested_with_the_values_before_the_loop():
    found = _decisions("""
        def f(start: int):
            n = start
            while n > 0:
                n -= 1
                if n == 5:
                    break
            if n < 0:
                return 1
    """)

    assert found[4].decision.source == "start > 0"
    assert "changes inside the loop at line 4" in found[6].error
    assert "changes inside the loop at line 4" in found[8].error


def test_locals_that_cannot_be_traced_are_reported():
    found = _decisions("""
        def f(x: int, items):
            a, b = x, x + 1
            if a > 0:
                return 1
            for item in items:
                if item > x:
                    return 2
            if GLOBAL > x:
                return 3
            if len(items) > x:
                return 4
    """)

    assert found[4].error == "depends on `a`, which is assigned by unpacking at line 3"
    assert found[7].error == "depends on `item`, which changes inside the loop at line 6"
    assert found[9].error == "depends on `GLOBAL`, which is not a parameter of `f`"
    assert "unsupported arithmetic: `len(items)`" in found[11].error


def test_unmodelled_path_conditions_become_notes():
    found = _decisions("""
        def f(items, k: int):
            if len(items) > 3:
                return 0
            try:
                pass
            except ValueError:
                if k > 1:
                    return 1
            if k > 2:
                return 2
    """)

    assert found[10].path == []
    assert "requires `len(items) > 3` to be False (line 3), which is not modelled" in found[10].notes[0]
    assert any("`except`" in note for note in found[8].notes)
