# Baseline findings

## Initial tests

Results of running the inherited `generator.solve()` (from
[`TGF-2023-24/testing-ai@pruebas`](https://github.com/TGF-2023-24/testing-ai/tree/pruebas),
commit `3e56934`) before any changes, on Python 3.11 with
`pyeda`, `pysmt` and `z3-solver`.

| Expression | Result |
|---|---|
| `(n < 10)` | works — `n=10`, `n=9` |
| `(a > 10) & (b < 9)` | works — 3 tests |
| `(a + b < 10) & (b < 9)` | works (linear arithmetic) |
| `(x > 5) & (x < 3) \| (y > 1)` | fails — returns `[]`: `x>5` and `x<3` are treated as independent conditions; one MC/DC combination has no possible values, and `solve()` discards every test as a result |
| `(count < 10)` | crashes — only single-letter variable names are pre-declared as `INT` symbols |
| `(a & b)` | crashes — every symbol is declared as `INT`, so plain booleans can't mix with numeric comparisons |
| Python syntax (`and`, `==`) | not accepted — the parser expects `&`, `\|` and `=` |

These are captured as regression tests in
[`tests/test_generator.py`](../tests/test_generator.py) (the broken
cases are marked `xfail` until they're fixed).

See [`open-questions.md`](open-questions.md) for the scope decisions
this implies.

See tests:
```bash
.venv\Scripts\python.exe -m pytest -v                      # every test, one line each, PASSED/XFAIL
.venv\Scripts\python.exe -m pytest --collect-only -q       # just list the 45 tests
.venv\Scripts\python.exe -m pytest tests\test_python_ast.py -v   # one file
.venv\Scripts\python.exe -m pytest -k python_syntax -v     # by name
.venv\Scripts\python.exe -m pytest -rx                     # show why the xfail fails
```

## Python expressions

Results after adding the Python front end (branch
`parse-real-python-expressions`, October 2026), same environment.

### What changed

- **New parser** ([`parser/python_ast.py`](../src/mcdc_testcase/parser/python_ast.py)):
  reads the decision with Python's own `ast` module and returns a
  decision tree over numbered conditions (`a0`, `a1`, ... in source
  order) plus the inferred type of every variable (`int` or `bool`).
  It uses only the standard library.
- **`solve()` rewritten**: builds the BDD directly from the tree (no
  more string round-trip through pysmt's `&`/`|`/`=` syntax), translates
  each condition to SMT with the new
  [`generator/smt.py`](../src/mcdc_testcase/generator/smt.py), and
  returns a `McdcResult` (`tests`, `expected` outcomes, independence
  `pairs`) instead of a bare list. The BDD engine is unchanged.
- **Checker** uses the same parser but evaluates conditions with Python
  itself, so it stays independent of the SMT translation.
- **Web UI** ([`app.py`](../src/mcdc_testcase/app.py), Gradio):
  one decision per line, reports tests, pairs and the MC/DC check.
- `generator/ast.py` (the previous authors' unfinished attempt, which
  could not run) was removed.

### Baseline cases, revisited

| Expression | Before | Now |
|---|---|---|
| `(n < 10)` | works | works — `n=10`, `n=9` |
| `(a > 10) & (b < 9)` | works | works — 3 tests (`&`/`\|` still accepted between booleans) |
| `(a + b < 10) & (b < 9)` | works | works — 3 tests |
| `x > 5 and x < 3 or y > 1` | returns `[]` | **still returns no tests** (dependent conditions, see below) |
| `count < 10` | crashes | works — `count=10`, `count=9` |
| `a and b` | crashes | works — booleans get `True`/`False` values |
| `(n < 10) and (b == 3)` | not accepted | works — 3 tests |

### New Python cases

Every suite below was confirmed by `check_mcdc`.

| Expression | Tests generated |
|---|---|
| `n < 10 and flag` | `{n: 10, flag: True}`, `{n: 9, flag: False}`, `{n: 9, flag: True}` |
| `a == 3 or not b` | `{a: 4, b: False}`, `{a: 4, b: True}`, `{a: 3, b: True}` |
| `0 < x < 10` | split into 2 conditions — `x=0`, `x=10`, `x=1` |
| `Count < 10` | case is preserved (the old parser lowercased everything) |
| `x != 0 and -x < 5` | `x=0`, `x=-5`, `x=-1` (unary minus) |
| `(x > 5 and y) or (x > 5 and z)` | 4 tests; both `x > 5` are one condition |
| `x == 5` | `x=6`, `x=5` (the meeting asked for 4, 5 and 6 — not done yet) |

All 16 decisions in [`examples/examples.txt`](../examples/examples.txt),
including the TCAS-II ones with up to 14 conditions, produce a suite
that satisfies MC/DC, except line 7
(`((x > 0) & (y < 0)) & ((x < 0) & (y > 0))`), which is contradictory.
The two lines that used `=` for equality were changed to `==`.

### Rejected on purpose

Valid Python that falls outside the supported subset raises
`UnsupportedExpression` with the line, column and offending piece,
instead of being approximated:

| Expression | Error |
|---|---|
| `len(x) > 3`, `self.x > 0` | unsupported arithmetic (calls, attributes) |
| `x * y > 3` | non-linear multiplication (one side must be a constant) |
| `x > 1.5` | only integer constants are supported |
| `x in y`, `x is None` | unsupported comparison operator |
| `x + 1`, `~a` | not a condition |
| `x & 1` | bitwise operation on non-boolean operands |
| `True or x > 1` | constant condition |
| `x > 1 and x` | `x` used both as a number and as a boolean |
| `x > 1 or not x > 1` | `ValueError`: decision is always True |
| `(x = 0)` | `SyntaxError` (not Python) |

### Still open

- **Dependent conditions** (issue #2): when one required combination is
  impossible (e.g. `x > 5` true and `x < 3` true), `solve()` still
  discards the whole suite. Kept as the only `xfail` test.
- **Boundary values**: z3 often happens to pick boundary values
  (`n=10`/`n=9` for `n < 10`), but nothing guarantees it, and `x == 5`
  only gets one neighbour.
- **Whole functions**: decisions are still entered one expression per
  line; extracting them from `if`/`while` in source code is the next
  step.

Test suite: 44 passed, 1 xfailed (`pytest -rx`).
