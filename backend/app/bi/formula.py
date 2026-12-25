"""Calculated measures, e.g.  SUM(overdue) / SUM(outstanding) * 100  or  SUMIF(amount, status = 'FAILED').

The text is parsed into a syntax tree and only the node types listed here are turned into
SQL. Column names are checked against the dataset and every literal string is bound.
"""
import ast
import re
from collections.abc import Callable

MAX_LENGTH = 300
AGGREGATES = {"SUM": "SUM", "AVG": "AVG", "MIN": "MIN", "MAX": "MAX"}
ARITHMETIC = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*"}
COMPARE = {ast.Eq: "=", ast.NotEq: "!=", ast.Gt: ">", ast.GtE: ">=", ast.Lt: "<", ast.LtE: "<="}


class FormulaError(ValueError):
    pass


def _pythonise(text: str) -> str:
    """Accept SQL-like '=', '<>', AND and OR outside quoted strings."""
    parts = re.split(r"('[^']*'|\"[^\"]*\")", text)
    for i in range(0, len(parts), 2):
        part = parts[i].replace("<>", "!=")
        part = re.sub(r"(?<![<>!=])=(?!=)", "==", part)
        parts[i] = re.sub(r"\b(AND|OR)\b", lambda m: m.group(1).lower(), part, flags=re.I)
    return "".join(parts).strip()


def compile_formula(
    text: str,
    column: Callable[[str], str],
    condition: Callable[[str, str, object], str],
) -> str:
    """Return an SQL aggregate expression. `column` quotes a name, `condition` builds a test."""
    if not text or len(text) > MAX_LENGTH:
        raise FormulaError(f"A formula must be 1 to {MAX_LENGTH} characters")
    try:
        tree = ast.parse(_pythonise(text), mode="eval").body
    except (SyntaxError, ValueError) as exc:
        raise FormulaError("The formula is not well formed") from exc

    def name_of(node: ast.expr) -> str:
        if not isinstance(node, ast.Name):
            raise FormulaError("Expected a column name")
        return node.id

    def test(node: ast.expr) -> str:
        if isinstance(node, ast.BoolOp):
            joiner = " AND " if isinstance(node.op, ast.And) else " OR "
            return "(" + joiner.join(test(v) for v in node.values) + ")"
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in COMPARE:
            right = node.comparators[0]
            sign = 1
            if isinstance(right, ast.UnaryOp) and isinstance(right.op, ast.USub):
                right, sign = right.operand, -1
            if not isinstance(right, ast.Constant) or not isinstance(right.value, (str, int, float)):
                raise FormulaError("Compare a column with a number or a quoted text")
            value = right.value * sign if sign < 0 else right.value
            return condition(name_of(node.left), COMPARE[type(node.ops[0])], value)
        raise FormulaError("Unsupported condition")

    def value(node: ast.expr) -> str:
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return repr(float(node.value))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return f"(-{value(node.operand)})"
        if isinstance(node, ast.BinOp):
            if type(node.op) in ARITHMETIC:
                return f"({value(node.left)} {ARITHMETIC[type(node.op)]} {value(node.right)})"
            if isinstance(node.op, ast.Div):
                return f"(({value(node.left)}) * 1.0 / NULLIF({value(node.right)}, 0))"
            raise FormulaError("Only + - * / are allowed")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
            fn, args = node.func.id.upper(), node.args
            if fn in AGGREGATES and len(args) == 1:
                return f"{fn}({column(name_of(args[0]))})"
            if fn == "COUNT" and not args:
                return "COUNT(*)"
            if fn == "DISTINCT" and len(args) == 1:
                return f"COUNT(DISTINCT {column(name_of(args[0]))})"
            if fn == "SUMIF" and len(args) == 2:
                return f"COALESCE(SUM(CASE WHEN {test(args[1])} THEN {column(name_of(args[0]))} END), 0)"
            if fn == "COUNTIF" and len(args) == 1:
                return f"COUNT(CASE WHEN {test(args[0])} THEN 1 END)"
        raise FormulaError("Use SUM, AVG, MIN, MAX, COUNT(), DISTINCT, SUMIF or COUNTIF")

    return value(tree)
