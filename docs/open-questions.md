# Open questions for tutors

Carried over from initial project scoping, before deciding how to
prioritize the work in [`baseline-findings.md`](baseline-findings.md).

- **Numeric comparisons** (n<10 & b>3) partly work. Is the goal to work on real Python
  functions (whole `if`/`while` conditions, several decisions per
  function)?
- **Dependent conditions:** (x > 5 & x < 3) | (y > 1) doesn't work, what MC/DC for this? unique-cause, masking, or
  unique-cause+masking? (`checker.py` currently implements unique-cause
  only.)
- **Boundary values:** should picking boundary values (e.g. `n=9` /
  `n=10`) be an explicit goal? MC/DC alone doesn't guarantee them.
- **Other parts of the inherited project:** the LLM/Azure generator,
  the VS Code extension and the Flask API were left out of this repo to
  stay focused on the MC/DC engine. Will need this in the future.
- **Licensing and credit:** the boolean engine traces back to Lukas
  Hofmann's MC/DC tool (credited in the original thesis). Can it be
  copied into this repo, or should it be a dependency instead? Which
  license should this repo use? (`pyproject.toml` has a placeholder for
  now.)
- **Evaluation:** which benchmarks to use (the TCAS-II examples already
  in [`examples/examples.txt`](../examples/examples.txt)?), and what
  metrics or comparisons should I use?
