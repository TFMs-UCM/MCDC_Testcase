# -*- coding: utf-8 -*-
"""Translate parser atoms (Python ``ast`` nodes) into pysmt formulas.

Only covers the linear integer arithmetic subset accepted by
``mcdc_testcase.parser.python_ast``; anything else raises
``UnsupportedExpression`` instead of being silently approximated.
"""
import ast

from pysmt.shortcuts import Symbol, Int, Plus, Minus, Times, LT, LE, GT, GE, Equals, NotEquals
from pysmt.shortcuts import And as SmtAnd, Not as SmtNot, Or as SmtOr
from pysmt.typing import INT, BOOL

from mcdc_testcase.parser import python_ast
from mcdc_testcase.parser.python_ast import UnsupportedExpression

_TYPES = {python_ast.INT: INT, python_ast.BOOL: BOOL}

_COMPARISONS = {
    ast.Lt: LT,
    ast.LtE: LE,
    ast.Gt: GT,
    ast.GtE: GE,
    ast.Eq: Equals,
    ast.NotEq: NotEquals,
}


def declare(variables):
    # type: (dict) -> dict
    # {"x": "int", "flag": "bool"} -> {"x": Symbol(x, INT), "flag": Symbol(flag, BOOL)}
    return {name: Symbol(name, _TYPES[typ]) for name, typ in variables.items()}


def decision_to_smt(decision, symbols):
    # type: (python_ast.Decision, dict) -> object
    # The whole decision as one formula (used for path conditions).
    atoms = {atom.name: atom_to_smt(atom.node, symbols) for atom in decision.atoms}

    def build(tree):
        if isinstance(tree, python_ast.Leaf):
            return atoms[tree.atom]
        if isinstance(tree, python_ast.Not):
            return SmtNot(build(tree.operand))
        operands = [build(t) for t in tree.operands]
        return SmtAnd(operands) if isinstance(tree, python_ast.And) else SmtOr(operands)

    return build(decision.tree)


def atom_to_smt(node, symbols):
    # type: (ast.expr, dict) -> object
    if isinstance(node, ast.Name):
        return symbols[node.id]
    if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _COMPARISONS:
        compare = _COMPARISONS[type(node.ops[0])]
        return compare(_term(node.left, symbols), _term(node.comparators[0], symbols))
    raise UnsupportedExpression("cannot translate condition to SMT", node)


def _term(node, symbols):
    # type: (ast.expr, dict) -> object
    if isinstance(node, ast.Name):
        return symbols[node.id]
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return Int(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return Minus(Int(0), _term(node.operand, symbols))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd):
        return _term(node.operand, symbols)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return Plus(_term(node.left, symbols), _term(node.right, symbols))
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Sub):
        return Minus(_term(node.left, symbols), _term(node.right, symbols))
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult) and (
            python_ast.int_constant(node.left) is not None
            or python_ast.int_constant(node.right) is not None):
        return Times(_term(node.left, symbols), _term(node.right, symbols))
    raise UnsupportedExpression("cannot translate arithmetic to SMT", node)
