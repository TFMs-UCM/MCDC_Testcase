# -*- coding: utf-8 -*-
"""Python front end: turn a decision written in Python into a decision tree.

``parse_decision("n < 10 and not flag")`` returns a :class:`Decision`
with:

- ``atoms``: the conditions (leaves) in source order, named ``a0``,
  ``a1``, ... (the same names the BDD engine works with);
- ``tree``: the boolean structure over those names
  (``And(Leaf("a0"), Not(Leaf("a1")))``);
- ``variables``: every program variable and its inferred type
  (``{"n": "int", "flag": "bool"}``).

This module is pure: it only uses the standard library ``ast`` module
and knows nothing about pyeda or pysmt. ``generator`` turns the tree
into a BDD and the atoms into SMT formulas; ``checker`` evaluates the
atoms with Python itself.

Supported subset (anything else raises :class:`UnsupportedExpression`):

- boolean structure: ``and``, ``or``, ``not``, and ``&`` / ``|`` when
  both operands are boolean (as in ``(a > 1) & (b < 2)``);
- conditions: comparisons (``<``, ``<=``, ``>``, ``>=``, ``==``,
  ``!=``, chained ones are split, so ``0 < x < 10`` is two conditions)
  and bare names used as booleans;
- arithmetic inside comparisons: integer constants, names, unary
  ``-``/``+``, ``+``, ``-``, and ``*`` when one side is a constant
  (linear integer arithmetic).
"""
import ast
import copy
from dataclasses import dataclass, field
from typing import Optional

INT = "int"
BOOL = "bool"


class UnsupportedExpression(ValueError):
    """The expression is valid Python but outside the supported subset."""

    def __init__(self, message, node=None):
        if node is not None and hasattr(node, "lineno"):
            message = "line {0}, col {1}: {2}: `{3}`".format(
                node.lineno, node.col_offset + 1, message, ast.unparse(node))
        super().__init__(message)
        self.node = node


# Decision tree. Leaves reference atoms by name ("a0", "a1", ...).

@dataclass(frozen=True)
class Leaf:
    atom: str


@dataclass(frozen=True)
class And:
    operands: tuple


@dataclass(frozen=True)
class Or:
    operands: tuple


@dataclass(frozen=True)
class Not:
    operand: object


@dataclass(frozen=True)
class Atom:
    name: str          # "a0", "a1", ... in source order
    node: ast.expr     # ast.Compare (single operator) or ast.Name
    text: str          # ast.unparse(node), e.g. "x > 5"
    lineno: int
    col_offset: int


@dataclass
class Decision:
    source: str
    node: ast.expr     # whole expression, chained comparisons split
    tree: object       # Leaf / And / Or / Not
    atoms: list
    variables: dict = field(default_factory=dict)  # name -> INT / BOOL

    def atom(self, name):
        # type: (str) -> Atom
        return next(a for a in self.atoms if a.name == name)


def parse_decision(source, lineno=1):
    # type: (str, int) -> Decision
    """Parse a single Python expression into a :class:`Decision`.

    ``lineno`` is the line the expression starts on, so that atom
    positions refer to the original file when the expression was cut
    out of a bigger source. Raises ``SyntaxError`` for invalid Python
    and :class:`UnsupportedExpression` for valid Python we can't handle.
    """
    node = ast.parse(source.strip(), mode="eval").body
    ast.increment_lineno(node, lineno - 1)
    return decision_from_ast(node, source)


def decision_from_ast(node, source=None):
    # type: (ast.expr, Optional[str]) -> Decision
    """Build a :class:`Decision` from an already parsed expression node,
    e.g. the ``test`` of an ``ast.If``. The node is not modified."""
    node = _SplitChainedComparisons().visit(copy.deepcopy(node))
    builder = _TreeBuilder()
    tree = builder.build(node)
    variables = _infer_types(builder.atoms)
    return Decision(source=source if source is not None else ast.unparse(node),
                    node=node, tree=tree, atoms=builder.atoms, variables=variables)


class _SplitChainedComparisons(ast.NodeTransformer):
    # Python reads `0 < x < 10` as `(0 < x) and (x < 10)`: two conditions.
    def visit_Compare(self, node):
        self.generic_visit(node)
        if len(node.ops) == 1:
            return node
        lefts = [node.left] + node.comparators[:-1]
        parts = [ast.copy_location(ast.Compare(left=l, ops=[op], comparators=[r]), node)
                 for l, op, r in zip(lefts, node.ops, node.comparators)]  # type: list[ast.expr]
        return ast.copy_location(ast.BoolOp(op=ast.And(), values=parts), node)


class _TreeBuilder:
    def __init__(self):
        self.atoms = []
        self._by_structure = {}  # ast.dump(node) -> atom name

    def build(self, node):
        if isinstance(node, ast.BoolOp):
            operands = tuple(self.build(v) for v in node.values)
            return And(operands) if isinstance(node.op, ast.And) else Or(operands)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return Not(self.build(node.operand))
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.BitAnd, ast.BitOr)):
            # `&`/`|` are logical only between booleans; between numbers
            # they are bitwise operations, which we don't support.
            if not (_is_boolean(node.left) and _is_boolean(node.right)):
                raise UnsupportedExpression("bitwise operation on non-boolean operands", node)
            operands = (self.build(node.left), self.build(node.right))
            return And(operands) if isinstance(node.op, ast.BitAnd) else Or(operands)
        if isinstance(node, (ast.Compare, ast.Name)):
            return Leaf(self._atom(node))
        if isinstance(node, ast.Constant) and isinstance(node.value, bool):
            raise UnsupportedExpression("constant condition, it can never change value", node)
        raise UnsupportedExpression(
            "not a condition (expected a comparison, a boolean name, and/or/not)", node)

    def _atom(self, node):
        # Identical conditions are the same atom: in `(x > 5 and y) or
        # (x > 5 and z)` both `x > 5` are a0 (same as the pysmt-based
        # parser did). See docs/open-questions.md.
        key = ast.dump(node)
        if key not in self._by_structure:
            name = "a{0}".format(len(self.atoms))
            self._by_structure[key] = name
            self.atoms.append(Atom(name=name, node=node, text=ast.unparse(node),
                                   lineno=node.lineno, col_offset=node.col_offset))
        return self._by_structure[key]


def _is_boolean(node):
    # type: (ast.expr) -> bool
    if isinstance(node, (ast.Compare, ast.BoolOp, ast.Name)):
        return True
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return True
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.BitAnd, ast.BitOr)):
        return _is_boolean(node.left) and _is_boolean(node.right)
    return False


_COMPARISON_OPS = (ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq)


def _infer_types(atoms):
    # type: (list) -> dict
    # A name used directly as a condition is BOOL; a name inside a
    # comparison or arithmetic is INT; both at once is an error.
    types = {}

    def declare(name, typ, node):
        if types.setdefault(name, typ) != typ:
            raise UnsupportedExpression(
                "`{0}` is used both as a number and as a boolean".format(name), node)

    for atom in atoms:
        node = atom.node
        if isinstance(node, ast.Name):
            declare(node.id, BOOL, node)
            continue
        op = node.ops[0]
        if not isinstance(op, _COMPARISON_OPS):
            raise UnsupportedExpression(
                "unsupported comparison operator `{0}`".format(type(op).__name__), node)
        names = []
        _check_arithmetic(node.left, names)
        _check_arithmetic(node.comparators[0], names)
        if not names:
            raise UnsupportedExpression("condition has no variables, it is constant", node)
        for name_node in names:
            declare(name_node.id, INT, name_node)
    return types


def _check_arithmetic(node, names):
    # type: (ast.expr, list) -> None
    # Validates linear integer arithmetic and collects the Name nodes.
    if isinstance(node, ast.Name):
        names.append(node)
    elif isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, int):
            raise UnsupportedExpression("only integer constants are supported in arithmetic", node)
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        _check_arithmetic(node.operand, names)
    elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
        _check_arithmetic(node.left, names)
        _check_arithmetic(node.right, names)
    elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
        if int_constant(node.left) is None and int_constant(node.right) is None:
            raise UnsupportedExpression(
                "non-linear multiplication (one side must be a constant)", node)
        _check_arithmetic(node.left, names)
        _check_arithmetic(node.right, names)
    else:
        raise UnsupportedExpression("unsupported arithmetic", node)


def int_constant(node):
    # type: (ast.expr) -> Optional[int]
    """Value of an integer literal such as ``3`` or ``-3``, else None."""
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = int_constant(node.operand)
        if value is not None:
            return -value if isinstance(node.op, ast.USub) else value
    return None
