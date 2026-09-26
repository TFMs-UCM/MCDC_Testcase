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

Given a boolean/numeric decision such as `(a > 10) & (b < 9)`, it:

1. Parses the expression and abstracts each comparison ("condition")
   into a boolean placeholder.
2. Picks the boolean combinations of those placeholders required by
   MC/DC.
3. Solves each combination with an SMT solver to find concrete integer
   values for the variables.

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

tests = solve("(a > 10) & (b < 9)", reuse_h=False, rng=Random(0))
```

```python
from mcdc_testcase.checker import check_mcdc

report = check_mcdc("(a > 10) & (b < 9)", tests)
report["satisfied"]   # True/False
report["conditions"]  # per-condition independence pair, or None
```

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
├── bdd_engine/   # inherited MC/DC boolean engine
├── generator/    # inherited: parses a decision, solves it via SMT
├── sat_solver/   # inherited SMT solver helpers
└── checker.py    # independent MC/DC checker for a set of tests
examples/         # example decisions, incl. the TCAS-II expressions
tests/            # pytest suite
docs/             # meeting notes and design decisions
```

## License

Not yet decided — see [`docs/open-questions.md`](docs/open-questions.md).
