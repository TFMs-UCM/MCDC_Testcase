# MCDC_Testcase

Generation of MC/DC-compliant test cases for boolean and numeric
decisions, developed as a TFM (Master's thesis) at UCM.

This builds on the TFG (Bachelor's thesis) **"Generación automática de
casos de prueba mediante el uso de redes neuronales / Automatic test
case generation using neural networks"** by Gonzalo Contreras Gordo and
Ismael Barahona Cánovas
([`TGF-2023-24/testing-ai`](https://github.com/TGF-2023-24/testing-ai/tree/pruebas),
`pruebas` branch). The MC/DC boolean engine in
[`src/mcdc_testcase/bdd_engine`](src/mcdc_testcase/bdd_engine) traces
back further to Lukas Hofmann's MC/DC tool, credited in that thesis.

Only the core MC/DC engine (`mcdc_testcase/`) and the example
expressions were carried over — the LLM/Azure generator, the VS Code
extension and the Flask API from the original project were left out to
keep this repo focused. See [`docs/open-questions.md`](docs/open-questions.md)
for scope decisions still pending with tutors.

## What it does

Given a decision written in Python, such as `n < 10 and not flag`, it:

1. Parses the expression
   ([`parser/python_ast.py`](src/mcdc_testcase/parser/python_ast.py))
   into a decision tree whose leaves are the conditions (`a0`, `a1`,
   ...), and infers whether each variable is an integer or a boolean.
2. Builds a BDD from the tree and picks the boolean combinations of the
   conditions required by MC/DC.
3. Solves each combination with an SMT solver to find concrete values
   for the variables.

Supported syntax: `and`/`or`/`not` (and `&`/`|` between booleans),
comparisons `< <= > >= == !=` (chained ones like `0 < x < 10` count as
two conditions), boolean variables, and linear integer arithmetic (`+`,
`-`, `*` by a constant). Anything else (calls, floats, attributes, ...)
is rejected with an `UnsupportedExpression` error naming the
sub-expression.

[`docs/baseline-findings.md`](docs/baseline-findings.md) documents what
already works and what doesn't in the inherited engine, and
[`src/mcdc_testcase/checker.py`](src/mcdc_testcase/checker.py) is an
independent checker that verifies a set of tests actually satisfies
MC/DC for a given decision.

## Setup

Requires Python 3.11+. `pyeda` compiles a small C extension on
install, so a C compiler is required:

- **Linux/macOS:** usually available already (`gcc`/`clang`).
- **Windows:** install the "Desktop development with C++" workload
  from the
  [Visual Studio Build Tools](https://visualstudio.microsoft.com/visual-cpp-build-tools/),
  or install dependencies from inside WSL instead.

```bash
python -m venv .venv
.venv/Scripts/activate   # .venv/bin/activate on Linux/macOS
pip install -e ".[dev]"
```

No MathSAT / `pysmt-install` step is needed: the SMT solving uses the
bundled `z3-solver` backend, which `pysmt` picks up automatically.

## Usage

```python
from random import Random
from mcdc_testcase.generator.generator import solve
from mcdc_testcase.bdd_engine.path_search import LongestMayMerge

result = solve("n < 10 and flag", reuse_h=LongestMayMerge, rng=Random(0))
result.tests      # [{"n": 10, "flag": True}, {"n": 9, "flag": False}, {"n": 9, "flag": True}]
result.expected   # decision outcome of each test: [False, False, True]
result.pairs      # independence pair per condition: {"a0": (0, 2), "a1": (1, 2)}

result = solve("x > 5 and x < 3 or y > 1")
result.untestable # conditions no pair of possible inputs can show, with the reason: {"a0": "...", "a1": "..."}
result.impossible # ["no input makes `x > 5` True and `x < 3` True"]
```

`reuse_h` (default `LongestMayMerge`) is one of the pair-selection
heuristic classes in
[`bdd_engine/path_search.py`](src/mcdc_testcase/bdd_engine/path_search.py).

```python
from mcdc_testcase.checker import check_mcdc

report = check_mcdc("n < 10 and flag", result.tests)
report["satisfied"]   # True/False
report["conditions"]  # per-condition independence pair, or None
```

### Web UI

```bash
pip install -e ".[ui]"
mcdc-ui                  # or: python -m mcdc_testcase.app
```

Paste or upload Python functions (e.g.
[`examples/python_functions.py`](examples/python_functions.py)): every
`if`/`elif`/`while` decision gets test inputs for the function's
parameters, chosen so that execution reaches the decision. Or paste one
decision per line (e.g. [`examples/examples.txt`](examples/examples.txt)).
Each decision gets its test cases, independence pairs and MC/DC check.

### Decisions in functions

```python
from mcdc_testcase.parser.extract import extract_decisions
from mcdc_testcase.generator.generator import solve

for found in extract_decisions(source):        # every if/elif/while, in source order
    if found.decision is not None:             # otherwise found.error says why
        result = solve(found.decision, assume=found.path, types=found.types)
```

`found.decision` is the condition rewritten over the parameters (locals
assigned before it are replaced); `found.path` is what must hold to reach
it; `found.notes` lists parts of that path that could not be modelled.

## Tests

```bash
pytest
```

Tests that exercise the inherited engine (anything importing
`mcdc_testcase.generator`) require `pyeda` and are skipped
automatically if it isn't installed. Known baseline gaps are marked
`xfail` — see [`tests/test_generator.py`](tests/test_generator.py).

## Project layout

```
src/mcdc_testcase/
├── parser/       # Python expression -> decision tree + atoms (pure, stdlib only)
├── bdd_engine/   # inherited MC/DC boolean engine
├── generator/    # builds the BDD, runs the engine, solves via SMT (smt.py)
├── sat_solver/   # inherited SMT solver helpers (currently unused)
├── checker.py    # independent MC/DC checker for a set of tests
└── app.py        # Gradio web UI
examples/         # example decisions, incl. the TCAS-II expressions
tests/            # pytest suite
docs/             # meeting notes and design decisions
```

## License
BSD 2-Clause License.
