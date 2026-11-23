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
  *Fixed afterwards, see [Dependent conditions](#dependent-conditions).*
- **Boundary values**: z3 often happens to pick boundary values
  (`n=10`/`n=9` for `n < 10`), but nothing guarantees it, and `x == 5`
  only gets one neighbour.
- **Whole functions**: decisions are still entered one expression per
  line; extracting them from `if`/`while` in source code is the next
  step.

Test suite: 44 passed, 1 xfailed (`pytest -rx`).

## Dependent conditions

Results after handling dependent conditions (branch
`dependent-conditions`, November 2026).

### The problem

The BDD engine works on placeholders `a0, a1, …`, one per condition,
and treats them as independent. Conditions that share variables are
not: no integer makes both `x > 5` and `x < 3` true. When the engine
asked for such a combination, the SMT query was UNSAT and `solve()`
returned **no tests at all**. This happened even when every condition
could be tested: for `(x > 5 and y) or (x < 3 and z)` every pair the
engine proposes needs `x > 5` and `x < 3` together, although other,
possible pairs exist for all four conditions.

### How it works now

1. **Which combinations can happen**
   ([`generator/feasibility.py`](../src/mcdc_testcase/generator/feasibility.py)).
   Conditions are grouped by shared variables (`x > 5` and `x < 3`
   share `x`; `y > 1` is alone). For each group, every combination of
   its condition values is checked with z3, and the possible ones form
   a BDD over the placeholders: the *feasibility constraint* `C`. Only
   conditions in the same group can constrain each other, so this costs
   `2^size` queries per group, not `2^n` overall. The smallest
   impossible combinations are kept to explain them
   ("no input makes `x > 5` True and `x < 3` True").
2. **A pair per condition, both of whose tests can happen**
   (`_select_pairs` in
   [`generator/generator.py`](../src/mcdc_testcase/generator/generator.py)).
   For condition `c`, the pairs that exist are the assignments of the
   other conditions where flipping `c` flips the decision (the Boolean
   difference `∂D/∂c`) *and* both values of `c` are possible
   (`C|c=0 ∧ C|c=1`), computed with BDD operations:
   - the engine's pair is kept whenever both of its tests are possible,
     so decisions without dependent conditions get exactly the engine's
     suite as before;
   - otherwise the pair is replaced, choosing among reuses of tests
     already chosen and fresh pairs the one that adds the fewest new
     tests, with a one-step lookahead over the conditions still to be
     repaired;
   - a condition with no possible pair is **untestable**, with a reason:
     *redundant* (never changes the outcome, e.g. `b` in `a or (a and b)`),
     *constant* (e.g. `x - x > 0` is always False), or *coupled*
     (it cannot change without another condition sharing its variables
     changing too).
3. **Contradictory decisions.** If the decision is always False (or
   always True) on every possible input, `solve()` raises `ValueError`
   with an explanation, as it already did for syntactically constant
   decisions.
4. **Large groups.** Groups of more than 10 conditions sharing
   variables only get pairwise constraints. Anything missed shows up
   later as an UNSAT test; that combination is added to `C` and the
   selection is redone (up to 50 times). Tests force this path to check
   it gives the same results.

`McdcResult` has two new fields: `untestable` (condition → reason) and
`impossible` (the explained impossible combinations, informative: they
are normal for ranges like `0 < x < 10`). The Gradio report shows both
and states coverage as "covered of total, untestable".

### Results

Decisions that used to fail:

| Decision | Before | Now |
|---|---|---|
| `x > 5 and x < 3 or y > 1` | no tests | 2 tests covering `y > 1`; `x > 5` and `x < 3` untestable (coupled) |
| `(x > 5 and y) or (x < 3 and z)` | no tests | 5 tests, full MC/DC |
| `(x > 2 and y > 2) or (x + y < 4 and z)` (only all three comparisons together are impossible) | no tests | 5 tests, full MC/DC |
| `(x > 5 and y) or (5 < x and z)` | no tests | 3 tests; `x > 5` and `5 < x` untestable (the same condition written twice) |
| `x - x > 0 or y` | no tests | 2 tests; `x - x > 0` untestable (always False) |
| `((x > 0) & (y < 0)) & ((x < 0) & (y > 0))` | no tests | `ValueError`: always False for every possible input |
| `a or (a and b)` | `b` silently without a pair | `b` reported untestable (redundant) |

On 12 decisions with dependent conditions, the generated suite has the
**minimum possible size** in all 12 (minimum computed by brute force
over the possible combinations), every testable condition is covered
according to `check_mcdc`, and generation takes 15–30 ms.

Everything that worked before produces **exactly the same tests**:
comparing against the previous version on all 35 expressions of
`examples/` plus 5 extra cases, 30 of the 40 give identical results,
including the TCAS-II variants. The other 10 are the 5 expressions the
parser rejects (unchanged) and the 5 dependent-condition cases of the
table above.

Example report:

```
Line 1: x > 5 and x < 3 or y > 1
  Impossible combinations (taken into account):
    no input makes `x > 5` True and `x < 3` True
  Test cases:
    T1: x=0, y=1  ->  False
    T2: x=0, y=2  ->  True
  Independence pairs:
    a0  x > 5: none, untestable: cannot be shown to affect the outcome on its own: wherever it would, it cannot change without `x < 3` changing too (shared variables)
    a1  x < 3: none, untestable: cannot be shown to affect the outcome on its own: wherever it would, it cannot change without `x > 5` changing too (shared variables)
    a2  y > 1: T1 / T2
  MC/DC check: satisfied (1 of 3 conditions covered, 2 untestable)
```

### Limits

- **Unique-cause only.** Coupled conditions (such as the same
  condition written twice) are reported untestable; masking MC/DC,
  which could cover some of them, is not attempted.
- **The repair is greedy.** It reached the minimum on every case tried,
  but nothing guarantees it in general.
- **Group size.** Exact enumeration is exponential in the size of a
  group of conditions sharing variables. Up to 10 is cheap; beyond that
  the solver learns impossible combinations as it finds them.
- **Equivalent conditions are not merged.** `x > 5` and `5 < x` are
  still two conditions; the tool now explains why neither can be shown
  instead of failing, but rewriting them into one would be better.

Test suite: 62 passed (`pytest`), no `xfail` left. New tests:
[`tests/test_feasibility.py`](../tests/test_feasibility.py) and the
dependent-condition cases in
[`tests/test_generator.py`](../tests/test_generator.py) and
[`tests/test_app.py`](../tests/test_app.py).
