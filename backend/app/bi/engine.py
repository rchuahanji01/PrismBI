"""Server-side aggregation for dashboard visuals.

Each visual becomes one GROUP BY query around the report's SQL, so figures cover every
row and only the result travels to the application. Column names are accepted only if the
report really returns them, and every value is bound.
"""
from typing import Any

from app.bi.formula import FormulaError, compile_formula
from app.connectors.manager import execute_read_only_query
from app.models.connection import DatabaseConnection, DatabaseType
from app.models.report import ReportDefinition
from app.security.sql_policy import extract_sql_parameters

AGGREGATES = ("sum", "avg", "min", "max", "count", "count_distinct", "ratio", "mismatch", "formula")
OPERATORS = ("=", "!=", ">", ">=", "<", "<=", "empty", "not_empty")
MAX_GROUPS = 100


class QuerySpecError(ValueError):
    pass


class Dataset:
    """A report viewed as a table that visuals can aggregate."""

    def __init__(self, report: ReportDefinition, conn: DatabaseConnection, filters: dict[str, Any] | None = None):
        self.sql = report.sql_query.strip().rstrip(";")
        self.conn = conn
        self.filters = filters or {}
        names = set(extract_sql_parameters(self.sql))
        self.params = {
            p["name"]: p["default"]
            for p in report.parameters_schema or []
            if p.get("name") in names and p.get("default") is not None
        }
        # A slicer named like a query parameter feeds the parameter instead of filtering columns.
        for key, value in self.filters.items():
            if key in names and value not in (None, "") and not isinstance(value, (list, dict)):
                self.params[key] = value
        self.sql_params = names
        self._columns: list[str] | None = None

    @property
    def columns(self) -> list[str]:
        if self._columns is None:
            result = execute_read_only_query(self.conn, self.sql, parameters=self.params, max_rows=1)
            self._columns = [c["name"] for c in result.columns]
        return self._columns

    def quote(self, column: str) -> str:
        if column not in self.columns or ":" in column:
            raise QuerySpecError(f"Column '{column}' is not in this dataset")
        if self.conn.db_type == DatabaseType.MYSQL:
            return "`" + column.replace("`", "``") + "`"
        if self.conn.db_type == DatabaseType.MSSQL:
            return "[" + column.replace("]", "]]") + "]"
        return '"' + column.replace('"', '""') + '"'

    def as_text(self, column: str) -> str:
        kind = "CHAR" if self.conn.db_type == DatabaseType.MYSQL else "VARCHAR(400)"
        return f"LOWER(CAST({self.quote(column)} AS {kind}))"

    def month(self, column: str) -> str:
        quoted = self.quote(column)
        if self.conn.db_type == DatabaseType.ORACLE:
            return f"TO_CHAR({quoted}, 'YYYY-MM')"
        if self.conn.db_type == DatabaseType.MSSQL:
            return f"CONVERT(VARCHAR(7), {quoted}, 23)"
        kind = "CHAR" if self.conn.db_type == DatabaseType.MYSQL else "VARCHAR(40)"
        return f"SUBSTR(CAST({quoted} AS {kind}), 1, 7)"


class Query:
    def __init__(self, data: Dataset):
        self.data = data
        self.values: dict[str, Any] = dict(data.params)
        self._n = 0

    def bind(self, value: Any) -> str:
        self._n += 1
        name = f"bf_{self._n}"
        self.values[name] = value
        return f":{name}"

    def condition(self, rule: list[Any]) -> str:
        """rule is [column, operator, value]."""
        if len(rule) < 2 or rule[1] not in OPERATORS:
            raise QuerySpecError("A condition needs a column, an operator and usually a value")
        column, op = rule[0], rule[1]
        value = rule[2] if len(rule) > 2 else None
        if op in ("empty", "not_empty"):
            text = self.data.as_text(column)
            clause = f"({self.data.quote(column)} IS NULL OR {text} = '')"
            return clause if op == "empty" else f"NOT {clause}"
        if value is None:
            raise QuerySpecError(f"Operator {op} needs a value")
        try:
            number: float | None = float(value)
        except (TypeError, ValueError):
            number = None
        if number is not None and op not in ("=", "!="):
            return f"{self.data.quote(column)} {op} {self.bind(number)}"
        sql_op = "<>" if op == "!=" else op
        return f"{self.data.as_text(column)} {sql_op} {self.bind(str(value).lower())}"

    def where(self, cross: list[dict[str, Any]]) -> str:
        """Global slicers and click-through filters that apply to this dataset's columns."""
        clauses: list[str] = []
        for field, value in self.data.filters.items():
            if field in self.data.sql_params or field not in self.data.columns or value in (None, "", []):
                continue
            if isinstance(value, dict):
                for key, op in (("min", ">="), ("max", "<=")):
                    if value.get(key) not in (None, ""):
                        clauses.append(f"{self.data.quote(field)} {op} {self.bind(float(value[key]))}")
                continue
            clauses.append(self._any_of(field, value if isinstance(value, list) else [value]))
        for item in cross:
            field, value = item.get("field"), item.get("value")
            if field in self.data.columns and value is not None:
                if item.get("bucket") == "month":
                    clauses.append(f"{self.data.month(field)} = {self.bind(str(value))}")
                else:
                    clauses.append(self._any_of(field, [value]))
        return f" WHERE {' AND '.join(clauses)}" if clauses else ""

    def _any_of(self, field: str, values: list[Any]) -> str:
        marks = ", ".join(self.bind(str(v).lower()) for v in values)
        return f"{self.data.as_text(field)} IN ({marks})"

    def aggregate(self, measure: dict[str, Any]) -> str:
        agg = str(measure.get("agg", "")).lower()
        if agg not in AGGREGATES:
            raise QuerySpecError(f"Unknown aggregation: {agg}")
        if agg == "ratio":
            return (
                f"({self.aggregate(measure['num'])}) * 100.0 / NULLIF(({self.aggregate(measure['den'])}), 0)"
            )
        if agg == "formula":
            try:
                return compile_formula(
                    str(measure.get("text", "")), self.data.quote,
                    lambda column, op, value: self.condition([column, op, value]),
                )
            except FormulaError as exc:
                raise QuerySpecError(str(exc)) from exc
        if agg == "mismatch":
            # Rows where opening + credits - debits does not equal closing.
            opening, credit, debit, closing = (self.data.quote(c) for c in measure["columns"])
            return f"COUNT(CASE WHEN ABS({opening} + {credit} - {debit} - {closing}) > 0.01 THEN 1 END)"
        when = self.condition(measure["where"]) if measure.get("where") else None
        if agg == "count":
            return f"COUNT(CASE WHEN {when} THEN 1 END)" if when else "COUNT(*)"
        column = self.data.quote(measure.get("field", ""))
        inner = f"CASE WHEN {when} THEN {column} END" if when else column
        if agg == "count_distinct":
            return f"COUNT(DISTINCT {inner})"
        total = f"{agg.upper()}({inner})"
        return f"COALESCE({total}, 0)" if agg == "sum" else total

    def run(self, sql: str, max_rows: int) -> list[dict[str, Any]]:
        return execute_read_only_query(self.data.conn, sql, parameters=self.values, max_rows=max_rows).rows


def _number(value: Any) -> float | int | None:
    if value is None or isinstance(value, int):
        return value
    return round(float(value), 2)


def single_value(data: Dataset, measure: dict[str, Any], cross: list[dict[str, Any]]) -> tuple[Any, int]:
    """(measure, number of rows in scope) for a KPI card."""
    query = Query(data)
    expression = query.aggregate(measure)
    sql = f"SELECT {expression} AS bf_value, COUNT(*) AS bf_rows FROM ({data.sql}) bf{query.where(cross)}"
    row = query.run(sql, 1)[0]
    return _number(row["bf_value"]), int(row["bf_rows"])


def grouped(
    data: Dataset,
    group: str,
    measure: dict[str, Any],
    cross: list[dict[str, Any]],
    bucket: str | None = None,
    limit: int = 20,
) -> list[tuple[Any, Any]]:
    """Top groups by value; for months, the most recent ones in chronological order."""
    query = Query(data)
    label = data.month(group) if bucket == "month" else data.quote(group)
    value = query.aggregate(measure)
    # Newest months first so the row limit drops the oldest; put back in order below.
    order = "CASE WHEN {0} IS NULL THEN 1 ELSE 0 END, 1 DESC".format(label) if bucket == "month" else "2 DESC"
    sql = (
        f"SELECT {label} AS bf_label, {value} AS bf_value FROM ({data.sql}) bf{query.where(cross)} "
        f"GROUP BY {label} ORDER BY {order}"
    )
    rows = query.run(sql, max(1, min(limit, MAX_GROUPS)))
    if bucket == "month":
        rows = rows[::-1]
    return [("(blank)" if r["bf_label"] is None else r["bf_label"], _number(r["bf_value"])) for r in rows]


def table_rows(
    data: Dataset, columns: list[str], cross: list[dict[str, Any]], sort: str | None = None,
    where: list[Any] | None = None, limit: int = 50,
) -> list[dict[str, Any]]:
    query = Query(data)
    select = ", ".join(data.quote(c) for c in columns or data.columns[:12])
    clause = query.where(cross)
    if where:
        clause += (" AND " if clause else " WHERE ") + query.condition(where)
    order = ""
    if sort:
        column = data.quote(sort)
        order = f" ORDER BY CASE WHEN {column} IS NULL THEN 1 ELSE 0 END, {column} DESC"  # blanks last
    return query.run(f"SELECT {select} FROM ({data.sql}) bf{clause}{order}", min(limit, MAX_GROUPS))


def distinct_values(data: Dataset, column: str, limit: int = 100) -> list[Any]:
    query = Query(data)
    quoted = data.quote(column)
    sql = f"SELECT DISTINCT {quoted} AS bf_value FROM ({data.sql}) bf WHERE {quoted} IS NOT NULL ORDER BY 1"
    return [r["bf_value"] for r in query.run(sql, limit)]


def cross_tab(
    data: Dataset, group: str, series: str, measure: dict[str, Any], cross: list[dict[str, Any]],
    bucket: str | None = None, max_groups: int = 15, max_series: int = 8,
) -> tuple[list[str], list[dict[str, Any]]]:
    """Values for every group x series pair, limited to the largest of each."""
    query = Query(data)
    g = data.month(group) if bucket == "month" else data.quote(group)
    h = data.quote(series)
    value = query.aggregate(measure)
    sql = (
        f"SELECT {g} AS bf_label, {h} AS bf_series, {value} AS bf_value FROM ({data.sql}) bf{query.where(cross)} "
        f"GROUP BY {g}, {h} ORDER BY 3 DESC"
    )
    table: dict[str, dict[str, Any]] = {}
    weight: dict[str, float] = {}
    for row in query.run(sql, 2000):
        name = "(blank)" if row["bf_label"] is None else str(row["bf_label"])
        part = "(blank)" if row["bf_series"] is None else str(row["bf_series"])
        number = _number(row["bf_value"]) or 0
        table.setdefault(name, {})[part] = number
        weight[part] = weight.get(part, 0) + abs(number)
    parts = sorted(sorted(weight, key=weight.get, reverse=True)[:max_series])
    if bucket == "month":
        names = sorted(table)[-max_groups:]
    else:
        names = sorted(table, key=lambda n: sum(abs(v) for v in table[n].values()), reverse=True)[:max_groups]
    return parts, [{"label": n, **{p: table[n].get(p) for p in parts}} for n in names]


def paired(
    data: Dataset, group: str, first: dict[str, Any], second: dict[str, Any], cross: list[dict[str, Any]],
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Two measures per group, for comparison and scatter visuals."""
    query = Query(data)
    label = data.quote(group)
    one, two = query.aggregate(first), query.aggregate(second)
    sql = (
        f"SELECT {label} AS bf_label, {one} AS bf_value, {two} AS bf_second FROM ({data.sql}) bf{query.where(cross)} "
        f"GROUP BY {label} ORDER BY 2 DESC"
    )
    return [
        {"label": "(blank)" if r["bf_label"] is None else r["bf_label"], "value": _number(r["bf_value"]),
         "value2": _number(r["bf_second"])}
        for r in query.run(sql, limit)
    ]
