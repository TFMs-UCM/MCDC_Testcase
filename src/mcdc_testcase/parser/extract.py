# -*- coding: utf-8 -*-
"""Find the decisions of ``if``/``elif``/``while`` statements in functions.

A test can only choose a function's *parameters*, so for every decision
this module works out, in terms of the parameters:

- the decision itself: local variables assigned before it in
  straight-line code are replaced by their definition
  (``y = n * 2`` then ``if y > 10:`` gives ``n * 2 > 10``), and so are
  module-level integer/boolean constants;
- its *path condition*: what must hold for execution to reach it
  (the tests of enclosing ``if``s, earlier ``elif`` tests that were
  False, earlier ``if ...: return`` that did not return, ``assert``s).

What cannot be traced is reported instead of guessed: a local assigned
inside a branch or a loop makes the decisions that use it unsupported,
and path conditions that cannot be modelled are listed in ``notes``.

Pure: standard library only, like ``python_ast``.
"""
import ast
import copy
from dataclasses import dataclass, field
from typing import Optional

from mcdc_testcase.parser.python_ast import Decision, UnsupportedExpression, decision_from_ast, int_constant

_ANNOTATED_TYPES = {"int": "int", "bool": "bool"}


@dataclass
class ExtractedDecision:
    function: str                  # "classify", or "Account.withdraw" for methods
    kind: str                      # "if", "elif" or "while"
    lineno: int
    text: str                      # the test as written in the source
    parameters: list               # the function's parameter names
    types: dict                    # types from annotations, e.g. {"n": "int"}
    # The decision in terms of the parameters, or None if `error` says why not.
    decision: Optional[Decision] = None
    # Conditions that must all be True to reach the decision.
    path: list = field(default_factory=list)
    # Locals and constants replaced in the decision, e.g. {"y": "n * 2"}.
    substituted: dict = field(default_factory=dict)
    error: Optional[str] = None
    # Parts of the path condition that could not be modelled.
    notes: list = field(default_factory=list)


@dataclass(frozen=True)
class _Unknown:
    # A local whose value cannot be traced; `reason` completes "`y` ...".
    reason: str


def extract_decisions(source):
    # type: (str) -> list
    """Every ``if``/``elif``/``while`` decision of every function in
    ``source``, in source order. Raises ``SyntaxError`` for invalid
    Python."""
    tree = ast.parse(source)
    constants = _module_constants(tree)
    found = []
    for name, function in _functions(tree):
        _FunctionWalker(name, function, constants, found).run()
    return sorted(found, key=lambda d: d.lineno)


def _functions(node, prefix=""):
    # (qualified name, FunctionDef) for functions, methods and nested functions.
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield prefix + child.name, child
            yield from _functions(child, prefix + child.name + ".")
        elif isinstance(child, ast.ClassDef):
            yield from _functions(child, prefix + child.name + ".")
        else:
            yield from _functions(child, prefix)


def _module_constants(tree):
    # type: (ast.Module) -> dict
    # Module-level names bound exactly once, to an integer or boolean literal.
    counts, values = {}, {}
    for stmt in tree.body:
        for name in _assigned([stmt]):
            counts[name] = counts.get(name, 0) + 1
        if (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name)):
            value = stmt.value
            if isinstance(value, ast.Constant) and isinstance(value.value, bool) \
                    or int_constant(value) is not None:
                values[stmt.targets[0].id] = value
    return {name: value for name, value in values.items() if counts.get(name) == 1}


def _assigned(stmts):
    # type: (list) -> set
    # Names (re)bound anywhere in these statements.
    names = set()
    for stmt in stmts:
        for node in ast.walk(stmt):
            if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
                names.add(node.id)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(node.name)
            elif isinstance(node, ast.alias):
                names.add((node.asname or node.name).split(".")[0])
            elif isinstance(node, ast.ExceptHandler) and node.name:
                names.add(node.name)
            elif isinstance(node, (ast.Global, ast.Nonlocal)):
                names.update(node.names)
    return names


def _target_names(targets):
    # type: (list) -> list
    # Names bound by assignment targets (`a`, `a, b`, `*rest`, ...).
    return [n.id for target in targets for n in ast.walk(target)
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)]


class _FunctionWalker:
    def __init__(self, name, function, constants, found):
        args = function.args
        regular = args.posonlyargs + args.args + args.kwonlyargs
        self.name = name
        self.found = found
        self.parameters = [a.arg for a in regular]
        self.types = {a.arg: _ANNOTATED_TYPES[a.annotation.id] for a in regular
                      if isinstance(a.annotation, ast.Name) and a.annotation.id in _ANNOTATED_TYPES}
        self.env = {n: v for n, v in constants.items() if n not in self.parameters}
        for extra in (args.vararg, args.kwarg):
            if extra is not None:
                self.env[extra.arg] = _Unknown("collects extra arguments (*args/**kwargs)")
        self.function = function

    def run(self):
        self._block(self.function.body, [], self.env, [])

    # -- statements -------------------------------------------------------

    def _block(self, stmts, path, env, notes, elif_first=False):
        # type: (list, list, dict, list, bool) -> tuple
        """Walk a block; `env` is updated in place. Returns
        ``(exits, path, notes)``: whether the block always leaves
        (return/raise/break/continue), and otherwise the path condition
        and notes that hold where it falls through."""
        path, notes = list(path), list(notes)
        for stmt in stmts:
            if isinstance(stmt, ast.If):
                kind = "elif" if elif_first and len(stmts) == 1 else "if"
                exits, path, notes = self._if(stmt, path, env, notes, kind)
                if exits:
                    return True, path, notes
            elif isinstance(stmt, ast.While):
                self._while(stmt, path, env, notes)
            elif isinstance(stmt, (ast.For, ast.AsyncFor)):
                self._loop_bodies(stmt, [stmt.body, stmt.orelse], path, env, notes,
                                  _assigned([stmt]), "inside the loop at line {0}")
            elif isinstance(stmt, (ast.Return, ast.Raise, ast.Continue, ast.Break)):
                return True, path, notes
            elif isinstance(stmt, ast.Assign):
                unpacking = any(isinstance(t, (ast.Tuple, ast.List, ast.Starred)) for t in stmt.targets)
                value = self._value(stmt.value, env) if not unpacking else _Unknown(
                    "is assigned by unpacking at line {0}".format(stmt.lineno))
                for name in _target_names(stmt.targets):
                    env[name] = value
            elif isinstance(stmt, ast.AnnAssign):
                if isinstance(stmt.target, ast.Name) and stmt.value is not None:
                    env[stmt.target.id] = self._value(stmt.value, env)
            elif isinstance(stmt, ast.AugAssign):
                if isinstance(stmt.target, ast.Name) and not isinstance(env.get(stmt.target.id), _Unknown):
                    # x += e  is  x = x + e
                    target = ast.Name(id=stmt.target.id, ctx=ast.Load())
                    expanded = ast.copy_location(ast.BinOp(left=target, op=stmt.op, right=stmt.value), stmt)
                    env[stmt.target.id] = self._value(expanded, env)
            elif isinstance(stmt, ast.Assert):
                path, notes = self._extended(path, notes, stmt.test, True, env)
            elif isinstance(stmt, (ast.With, ast.AsyncWith)):
                self._forget(env, _target_names([i.optional_vars for i in stmt.items if i.optional_vars]),
                             "is bound by the `with` at line {0}".format(stmt.lineno))
                exits, path, notes = self._block(stmt.body, path, env, notes)
                if exits:
                    return True, path, notes
            elif isinstance(stmt, (ast.Try, getattr(ast, "TryStar", ast.Try))):
                handler_note = ("inside an `except` of the `try` at line {0}; which exceptions "
                                "lead there is not modelled".format(stmt.lineno))
                self._block(stmt.body, path, dict(env), notes)
                for handler in stmt.handlers:
                    self._block(handler.body, path, dict(env), notes + [handler_note])
                self._block(stmt.orelse, path, dict(env), notes)
                self._block(stmt.finalbody, path, dict(env), notes)
                self._forget(env, _assigned([stmt]), "is assigned inside the `try` at line {0}".format(stmt.lineno))
            elif isinstance(stmt, ast.Match):
                note = "inside the `match` at line {0}; case patterns are not modelled".format(stmt.lineno)
                for case in stmt.cases:
                    self._block(case.body, path, dict(env), notes + [note])
                self._forget(env, _assigned([stmt]), "is assigned inside the `match` at line {0}".format(stmt.lineno))
            else:
                # Imports, nested definitions, global/del, expressions with :=, ...
                self._forget(env, _assigned([stmt]), "is bound at line {0}".format(stmt.lineno))
        return False, path, notes

    def _if(self, stmt, path, env, notes, kind):
        # type: (ast.If, list, dict, list, str) -> tuple
        # Same result as _block, for the code after the `if` statement.
        self._record(kind, stmt.test, path, env, notes)
        when_true = self._extended(path, notes, stmt.test, True, env)
        when_false = self._extended(path, notes, stmt.test, False, env)
        body = self._block(stmt.body, when_true[0], dict(env), when_true[1])
        orelse = self._block(stmt.orelse, when_false[0], dict(env), when_false[1], elif_first=True)
        self._forget(env, _assigned(stmt.body + stmt.orelse),
                     "is assigned inside the `if` at line {0}".format(stmt.lineno))
        if body[0] and orelse[0]:
            return True, path, notes
        if body[0]:
            return False, orelse[1], orelse[2]
        if orelse[0]:
            return False, body[1], body[2]
        # Both branches fall through: (what the true branch requires) or
        # (what the false branch requires).
        merged_notes = notes + [n for n in body[2] + orelse[2] if n not in notes]
        return False, self._either(path, body[1], orelse[1]), list(dict.fromkeys(merged_notes))

    @staticmethod
    def _either(path, one, other):
        # type: (list, list, list) -> list
        # `path` extended with (one's extra conditions) or (other's).
        sides = [one[len(path):], other[len(path):]]
        if not all(sides):
            return list(path)  # one side adds nothing: the "or" always holds
        conjunctions = [d[0].node if len(d) == 1 else ast.copy_location(
                            ast.BoolOp(op=ast.And(), values=[c.node for c in d]), d[0].node)
                        for d in sides]
        either = ast.copy_location(ast.BoolOp(op=ast.Or(), values=conjunctions), conjunctions[0])
        return path + [decision_from_ast(either)]

    def _while(self, stmt, path, env, notes):
        # The decision is recorded for its first evaluation, with the
        # values from before the loop.
        self._record("while", stmt.test, path, env, notes)
        changed = _assigned(stmt.body + stmt.orelse)
        tested = {n.id for n in ast.walk(stmt.test) if isinstance(n, ast.Name)}
        if tested & changed:
            inside = (list(path), notes + ["inside the loop at line {0}, whose condition `{1}` "
                                           "changes from one iteration to the next; it is not "
                                           "modelled".format(stmt.lineno, ast.unparse(stmt.test))])
        else:
            inside = self._extended(path, notes, stmt.test, True, env)
        loop_env = dict(env)
        self._forget(loop_env, changed, "changes inside the loop at line {0}".format(stmt.lineno))
        self._block(stmt.body, inside[0], loop_env, inside[1])
        self._block(stmt.orelse, path, dict(loop_env), notes)
        self._forget(env, changed, "changes inside the loop at line {0}".format(stmt.lineno))

    def _loop_bodies(self, stmt, bodies, path, env, notes, changed, where):
        loop_env = dict(env)
        self._forget(loop_env, changed, "changes " + where.format(stmt.lineno))
        for body in bodies:
            self._block(body, path, dict(loop_env), notes)
        self._forget(env, changed, "changes " + where.format(stmt.lineno))

    @staticmethod
    def _forget(env, names, reason):
        for name in names:
            env[name] = _Unknown(reason)

    # -- conditions -------------------------------------------------------

    def _value(self, expr, env):
        # type: (ast.expr, dict) -> ast.expr | _Unknown
        # What a local becomes when assigned `expr`.
        problem = self._problem(expr, env)
        return _Unknown(problem) if problem else self._substitute(expr, env)

    def _substitute(self, expr, env):
        # type: (ast.expr, dict) -> ast.expr
        # Replace traced locals/constants by their value (a copy). Unknown
        # locals are left as names; `_problem` reports them.
        class Substitute(ast.NodeTransformer):
            def visit_Name(self, node):
                value = env.get(node.id)
                if value is None or isinstance(value, _Unknown):
                    return node
                return ast.copy_location(copy.deepcopy(value), node)
        return Substitute().visit(copy.deepcopy(expr))

    def _problem(self, expr, env):
        # type: (ast.expr, dict) -> Optional[str]
        for node in ast.walk(expr):
            if isinstance(node, ast.Name) and isinstance(env.get(node.id), _Unknown):
                return "depends on `{0}`, which {1}".format(node.id, env[node.id].reason)
        return None

    def _build(self, expr, env):
        # type: (ast.expr, dict) -> tuple
        # (Decision in terms of the parameters, None) or (None, why not).
        problem = self._problem(expr, env)
        if problem is not None:
            return None, problem
        try:
            decision = decision_from_ast(self._substitute(expr, env))
        except UnsupportedExpression as error:
            return None, str(error)
        for variable in decision.variables:
            if variable not in self.parameters:
                return None, "depends on `{0}`, which is not a parameter of `{1}`".format(
                    variable, self.name)
        return decision, None

    def _extended(self, path, notes, test, value, env):
        # type: (list, list, ast.expr, bool, dict) -> tuple
        # path/notes after requiring `test` to have `value`.
        condition = test if value else ast.copy_location(ast.UnaryOp(op=ast.Not(), operand=test), test)
        decision, problem = self._build(condition, env)
        if decision is None:
            return list(path), notes + ["requires `{0}` to be {1} (line {2}), which is not modelled: {3}"
                                        .format(ast.unparse(test), value, test.lineno, problem)]
        return path + [decision], list(notes)

    def _record(self, kind, test, path, env, notes):
        entry = ExtractedDecision(function=self.name, kind=kind, lineno=test.lineno,
                                  text=ast.unparse(test), parameters=list(self.parameters),
                                  types=dict(self.types), path=list(path), notes=list(notes))
        names = [n.id for n in ast.walk(test) if isinstance(n, ast.Name)]
        entry.substituted = {n: ast.unparse(env[n]) for n in dict.fromkeys(names)
                             if n in env and not isinstance(env[n], _Unknown)}
        entry.decision, entry.error = self._build(test, env)
        self.found.append(entry)
