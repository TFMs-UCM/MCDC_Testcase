# Open questions for tutors

## Updates

- Handling dependent conditions now works. Before `x > 5 and x < 3` solve() threw away the case.
- Feasability: out of the z3 combinations of each group of conditions from each variables keep the possible ones. More than 10 conditions do only pairwise checks (exponential grow). Condition `(x < y)` will go to both groups of *x* conditions and *y* conditions. Then, new **pair selection** from Generator.py replaces impossible pairs with the option that adds the fewest new tests.
- No possible pairs are truly **untestable**: `b` in `a or (a and b)`, `x - x > 0` (constant), etc.
- Contradictory decisions now raise ValueError.

## Open questions

- Now if/while.
