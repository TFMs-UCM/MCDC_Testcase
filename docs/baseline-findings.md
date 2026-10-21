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

## Python expressions
