"""A tiny, safe formula language for amounts that depend on other amounts.

Supports numbers, names such as ``pension.gross``, ``+ - * /``, parentheses,
``min()`` and ``max()``. Text is parsed but never executed: anything that is not
explicitly allowed below is rejected.
"""

import ast
import operator
from collections import ChainMap
from collections.abc import Mapping
from decimal import Decimal, DecimalException
from graphlib import CycleError, TopologicalSorter

from engine.taxes import to_cents

MAX_LENGTH = 500
MAX_RESULT = Decimal(10) ** 12
BINARY = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
FUNCTIONS = {"min": min, "max": max}


class FormulaError(ValueError):
    """The formula is invalid; the message is safe to show to the user."""


class Formula:
    def __init__(self, text: str):
        if len(text) > MAX_LENGTH:
            raise FormulaError(f"Formulas are limited to {MAX_LENGTH} characters.")
        self.text = text
        self.names: set[str] = set()
        try:
            self._root = ast.parse(text.strip(), mode="eval").body
            self._check(self._root)
        except FormulaError:
            raise
        except SyntaxError, ValueError, RecursionError, MemoryError:
            raise FormulaError("This formula could not be understood.") from None

    def _check(self, node: ast.AST) -> None:
        match node:
            case ast.Constant(value=value) if type(value) in (int, float):
                if not Decimal(str(value)).is_finite():
                    raise FormulaError("That number is too large.")
            case ast.Name() | ast.Attribute():
                self.names.add(_name(node))
            case ast.BinOp(left=left, op=op, right=right) if type(op) in BINARY:
                self._check(left)
                self._check(right)
            case ast.UnaryOp(op=op, operand=operand) if type(op) in UNARY:
                self._check(operand)
            case ast.Call(func=ast.Name(id=name), args=args, keywords=[]) if (
                name in FUNCTIONS and args
            ):
                for arg in args:
                    self._check(arg)
            case _:
                raise FormulaError("Only numbers, names, + - * /, min() and max() are allowed.")

    def evaluate(self, values: Mapping[str, Decimal]) -> Decimal:
        try:
            return self._evaluate(self._root, values)
        except ZeroDivisionError:
            raise FormulaError("This formula divides by zero.") from None
        except DecimalException:
            raise FormulaError("This formula has no valid result.") from None

    def _evaluate(self, node: ast.AST, values: Mapping[str, Decimal]) -> Decimal:
        match node:
            case ast.Constant(value=value):
                return Decimal(str(value))
            case ast.Name() | ast.Attribute():
                name = _name(node)
                if name not in values:
                    raise FormulaError(f"Unknown name: {name}")
                return values[name]
            case ast.BinOp(left=left, op=op, right=right):
                return BINARY[type(op)](self._evaluate(left, values), self._evaluate(right, values))
            case ast.UnaryOp(op=op, operand=operand):
                return UNARY[type(op)](self._evaluate(operand, values))
            case ast.Call(func=ast.Name(id=name), args=args):
                return FUNCTIONS[name](*(self._evaluate(arg, values) for arg in args))
        raise FormulaError("This formula could not be understood.")


def _name(node: ast.AST) -> str:
    match node:
        case ast.Name(id=name):
            return name
        case ast.Attribute(value=ast.Name(id=base), attr=attr):
            return f"{base}.{attr}"
    raise FormulaError("Names look like rent or pension.gross.")


def resolve(
    formulas: Mapping[str, Formula],
    inputs: Mapping[str, Decimal],
    overrides: Mapping[str, Mapping[str, Decimal]] | None = None,
) -> dict[str, Decimal]:
    """Evaluate formulas that may refer to inputs and to each other, in any order.

    ``overrides`` gives a single formula its own version of some inputs. Results are
    rounded to cents before other formulas use them, so shown amounts always add up.
    """
    overrides = overrides or {}
    if clash := formulas.keys() & inputs.keys():
        raise FormulaError(f"Name used twice: {min(clash)}")
    graph = {name: formula.names & formulas.keys() for name, formula in formulas.items()}
    try:
        order = list(TopologicalSorter(graph).static_order())
    except CycleError as error:
        raise FormulaError("Circular reference: " + " → ".join(error.args[1])) from None
    values = dict(inputs)
    for name in order:
        try:
            result = formulas[name].evaluate(ChainMap(overrides.get(name, {}), values))
        except FormulaError as error:
            raise FormulaError(f"{name}: {error}") from None
        if abs(result) > MAX_RESULT:
            raise FormulaError(f"{name}: The result is too large.")
        values[name] = to_cents(result)
    return {name: values[name] for name in formulas}
