"""Data validation rules, evaluated with Decimal arithmetic.

Rules with severity INFO or WARNING are recorded but do not block the report.
ERROR (default) and CRITICAL do.
"""
from decimal import Decimal, InvalidOperation
from typing import Any

SEVERITIES = ("INFO", "WARNING", "ERROR", "CRITICAL")
BLOCKING = ("ERROR", "CRITICAL")


class _RuleError(ValueError):
    pass


def _decimal(value: Any) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise _RuleError(f"'{value}' is not a number") from exc
    if not number.is_finite():
        raise _RuleError(f"'{value}' is not a finite number")
    return number


def _require(columns: set[str], *names: str) -> None:
    missing = [n for n in names if n not in columns]
    if missing:
        raise _RuleError(f"Rule refers to missing column(s): {missing}")


def _total(rows: list[dict[str, Any]], column: str, columns: set[str]) -> Decimal:
    _require(columns, column)
    return sum((_decimal(r[column]) for r in rows if r.get(column) is not None), Decimal(0))


def _evaluate(rule: dict[str, Any], col_names: set[str], rows: list[dict[str, Any]]) -> dict[str, Any]:
    rtype = str(rule.get("type", "")).upper()
    count = len(rows)

    if rtype == "NOT_EMPTY":
        return {"passed": count > 0, "expected": "> 0", "actual": str(count),
                "message": "Dataset is non-empty" if count else "Dataset is empty"}
    if rtype in ("MIN_ROWS", "MAX_ROWS"):
        bound = int(rule.get("value", 1 if rtype == "MIN_ROWS" else 100000))
        passed = count >= bound if rtype == "MIN_ROWS" else count <= bound
        sign = ">=" if rtype == "MIN_ROWS" else "<="
        return {"passed": passed, "expected": f"{sign} {bound}", "actual": str(count),
                "message": f"Row count {count}, expected {sign} {bound}"}
    if rtype == "NOT_NULL":
        column = rule.get("column", "")
        _require(col_names, column)
        nulls = sum(1 for r in rows if r.get(column) is None or r.get(column) == "")
        return {"passed": nulls == 0, "expected": "0", "actual": str(nulls),
                "message": f"Column '{column}' has {nulls} null/empty values"}
    if rtype == "NO_DUPLICATES":
        keys = rule.get("columns") or ([rule["column"]] if rule.get("column") else [])
        if not keys:
            raise _RuleError("NO_DUPLICATES needs at least one column")
        _require(col_names, *keys)
        dups = count - len({tuple(r.get(c) for c in keys) for r in rows})
        return {"passed": dups == 0, "expected": "0", "actual": str(dups),
                "message": f"Found {dups} duplicate record(s) on {keys}"}
    if rtype == "REQUIRED_COLUMNS":
        missing = sorted(set(rule.get("columns") or []) - col_names)
        return {"passed": not missing, "expected": "none missing", "actual": str(missing),
                "message": f"Missing columns: {missing}" if missing else "All required columns present"}
    if rtype == "TOTAL_AMOUNT":
        column = rule.get("column", "")
        total = _total(rows, column, col_names)
        low, high = rule.get("min"), rule.get("max")
        passed = (low is None or total >= _decimal(low)) and (high is None or total <= _decimal(high))
        return {"passed": passed, "expected": f"between {low} and {high}", "actual": str(total),
                "message": f"Total '{column}' = {total:,}"}
    if rtype == "RECONCILIATION":
        left = _total(rows, rule.get("left_column", ""), col_names)
        if rule.get("right_column"):
            right = _total(rows, rule["right_column"], col_names)
        elif rule.get("expected_total") is not None:
            right = _decimal(rule["expected_total"])
        else:
            raise _RuleError("RECONCILIATION needs right_column or expected_total")
        tolerance = _decimal(rule.get("tolerance", "0.01"))
        diff = abs(left - right)
        return {"passed": diff <= tolerance, "expected": str(right), "actual": str(left),
                "difference": str(diff), "tolerance": str(tolerance),
                "message": f"Reconciliation diff={diff} (tolerance={tolerance})"}
    raise _RuleError(f"Unknown validation rule type: {rtype}")


def run_validation_rules(
    rules: list[dict[str, Any]] | None,
    columns: list[dict[str, str]],
    rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Run every rule. `passed` is False only when a blocking rule fails."""
    col_names = {c["name"] for c in columns}
    checks: list[dict[str, Any]] = []
    for rule in rules or []:
        severity = str(rule.get("severity", "ERROR")).upper()
        if severity not in SEVERITIES:
            severity = "ERROR"
        try:
            outcome = _evaluate(rule, col_names, rows)
            if rule.get("message"):
                outcome["message"] = rule["message"]
        except (_RuleError, ValueError, TypeError) as exc:
            # A rule that cannot be evaluated is a failure, never a silent pass.
            outcome, severity = {"passed": False, "message": str(exc)}, "ERROR"
        checks.append({"rule": str(rule.get("type", "")).upper(), "severity": severity, **outcome})

    passed = not any(not c["passed"] and c["severity"] in BLOCKING for c in checks)
    return {"passed": passed, "checks": checks}
