# Open questions for tutors

- Use `ast.Compare` for distinguishing types?
- **frontend plan**: input python expression strings, output decision tree + ordered list of atoms.
- **Decisions**: only if/while, or also asserts, filters, return a and b?
- (x>5 and y) or (x>5 and z) collapses x>5 into same atom. Is this correct?
- **None** support? x is None.
- x == 5, give both 4 and 6?
