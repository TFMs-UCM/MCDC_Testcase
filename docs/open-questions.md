# Open questions for tutors

## Updates

- New BSD-2-Clause License (pyeda uses it).
- Python expressions supported: new parser in
  [`parser/python_ast.py`](../src/mcdc_testcase/parser/python_ast.py)
  that turns a Python expression into a decision tree plus an ordered
  list of conditions, with `int`/`bool` types inferred from Python's
  `ast`. Multi-letter names, boolean variables,
  `and`/`or`/`not`, `==` and chained comparisons now work.
- New Gradio frontend (`mcdc-ui`): one decision per line, shows tests,
  independence pairs and the MC/DC check.
- `solve()` now returns the independence pairs and expected outcome of
  each test, not just the inputs (needed for boundary values).
- The inherited, non-working `generator/ast.py` was removed.

## Open questions

1. **Dependent conditions.** In `x > 5 and x < 3`, unique-cause
   MC/DC asks for combinations that can't happen, so we get no tests at
   all. Should we (a) skip impossible pairs and look for another pair,
   (b) accept masking MC/DC, or (c) report the
   condition as untestable?
2. **Whole functions.** When a variable is changed before the `if`
   (`y = x * 2` then `if y > 10:`), the test must set the *function
   inputs*, not `y`. Do we need to handle this (symbolic execution), or
   assume decisions only use parameters?
3. **More types.** Which ones matter most: `None` (`x is None`), floats
   (would need real arithmetic), strings, `len(...)`, attributes
   (`self.x`)? Could unknown calls just be treated as free inputs?
4. **Short-circuit evaluation.** In Python, `a and b` never evaluates
   `b` when `a` is False. Should a test where a condition is never
   evaluated count towards its MC/DC pair?
5. **Pair-selection heuristic.** The engine has 12 heuristics; we use
   `LongestMayMerge`. Should comparing them (number of tests vs the
   n + 1 minimum, on the TCAS-II examples) be part of the evaluation?
