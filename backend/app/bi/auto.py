"""Design a dashboard from whatever columns a dataset has."""
import re
from typing import Any

from app.bi.engine import Dataset, Query
from app.connectors.manager import execute_read_only_query

DATE_TEXT = re.compile(r"^\d{4}-\d{2}-\d{2}")
ID_NAME = re.compile(r"(^|_)(id|no|number|code|account|mobile|phone|pan|pin|pincode|ifsc)($|_)")
AVERAGED = re.compile(r"(pct|percent|rate|ratio|score|age|days|dpd|tenure|ltv|yield|month$|months|year)")
MONEY = ("outstanding", "balance", "amount", "disbursed", "value", "total", "collection", "overdue", "revenue",
         "income", "expense", "profit", "provision", "demand", "sanction", "principal", "credit", "debit", "limit")
NOT_MONEY = re.compile(r"(count|number|tenure|_no$|pct|percent|rate|ratio|score|days|age)")
# Dates a record happens on, best first; dates that lie ahead or describe a person are never trended.
EVENT_DATES = ("txn", "transaction", "posting", "value_date", "disburs", "open", "created", "sanction", "booking")
NOT_EVENT = re.compile(r"(maturity|expiry|expire|due|next|birth|dob|closure|close|end|review|renewal)")
PREFERRED = ("zone", "region", "product", "branch", "type", "category", "channel", "status", "segment", "state")


def label(column: str) -> str:
    words = column.replace("_", " ").strip()
    return words[:1].upper() + words[1:]


def profile(data: Dataset) -> tuple[list[dict[str, Any]], int]:
    """Classify each column as measure, dimension, date, id or text."""
    sample = execute_read_only_query(data.conn, data.sql, parameters=data.params, max_rows=500).rows
    query = Query(data)
    counts = ", ".join(f"COUNT(DISTINCT {data.quote(c)}) AS d{i}" for i, c in enumerate(data.columns))
    stats = query.run(f"SELECT COUNT(*) AS n, {counts} FROM ({data.sql}) bf", 1)[0]
    total = int(stats["n"])
    result = []
    for index, name in enumerate(data.columns):
        values = [r[name] for r in sample if r[name] not in (None, "")]
        distinct = int(stats[f"d{index}"])
        lower = name.lower()
        numeric = bool(values) and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values)
        dated = bool(values) and all(isinstance(v, str) and DATE_TEXT.match(v) for v in values)
        if dated:
            kind = "date"
        elif ID_NAME.search(lower) and distinct > 50:
            kind = "id"
        elif numeric:
            kind = "dimension" if distinct <= 6 and not any(k in lower for k in MONEY) else "measure"
        elif 2 <= distinct <= 60:
            kind = "dimension"
        else:
            kind = "id" if total and distinct > total * 0.9 else "text"
        result.append({"name": name, "kind": kind, "distinct": distinct})
    return result, total


def _measure_rank(column: dict[str, Any]) -> tuple[int, int]:
    lower = column["name"].lower()
    money = next((i for i, key in enumerate(MONEY) if key in lower), len(MONEY))
    return (1 if NOT_MONEY.search(lower) else 0, money)


def _is_money(name: str) -> bool:
    lower = name.lower()
    return any(k in lower for k in MONEY) and not NOT_MONEY.search(lower)


def _concept(name: str) -> str:
    """'principal_outstanding' and 'total_outstanding' measure the same thing."""
    return next((k for k in MONEY if k in name.lower() and k not in ("total", "amount")), name.lower())


def _event_date(columns: list[dict[str, Any]]) -> str | None:
    usable = [c["name"] for c in columns if c["kind"] == "date" and not NOT_EVENT.search(c["name"].lower())]
    ranked = sorted(usable, key=lambda n: next((i for i, k in enumerate(EVENT_DATES) if k in n.lower()), len(EVENT_DATES)))
    return ranked[0] if ranked else None


def _dimension_rank(column: dict[str, Any]) -> tuple[int, int]:
    lower = column["name"].lower()
    preferred = next((i for i, key in enumerate(PREFERRED) if key in lower), len(PREFERRED))
    return (preferred, column["distinct"])


def design(data: Dataset, currency: str) -> list[dict[str, Any]]:
    """Visual definitions (without ids or report ids) for a four page dashboard."""
    columns, _ = profile(data)
    measures = sorted((c for c in columns if c["kind"] == "measure"), key=_measure_rank)
    dims = sorted((c for c in columns if c["kind"] == "dimension" and c["distinct"] >= 2), key=_dimension_rank)
    # Keep one of a code/name pair, and leave out staff or officer columns as breakdowns.
    names = {c["name"] for c in dims}
    dims = [
        c for c in dims
        if not (c["name"].endswith(("_code", "_id")) and c["name"].rsplit("_", 1)[0] + "_name" in names)
    ]
    dims.sort(key=lambda c: bool(re.search(r"(agent|officer|user|maker|checker|_by$)", c["name"].lower())))
    ids = [c for c in columns if c["kind"] == "id"]
    date = _event_date(columns)
    # A sparkline and month-on-month change only mean something for things that flow, like transactions.
    flows = bool(date) and any(k in date.lower() for k in ("txn", "transaction", "posting", "value_date"))
    widgets: list[dict[str, Any]] = []

    def agg_of(name: str) -> dict[str, Any]:
        return {"agg": "avg" if AVERAGED.search(name.lower()) else "sum", "field": name}

    def fmt(name: str) -> str:
        return "CURRENCY" if _is_money(name) else "NUMBER"

    def title(name: str) -> str:
        return f"Average {label(name).lower()}" if agg_of(name)["agg"] == "avg" else label(name)

    def add(page: str, kind: str, heading: str, query: dict, value_format: str = "NUMBER", span: int = 6,
            height: int = 240) -> None:
        widgets.append({"page": page, "widget_type": kind, "title": heading, "query": query,
                        "value_format": value_format, "col_span": span, "height_px": height, "currency": currency})

    primary = measures[0]["name"] if measures else None
    main = agg_of(primary) if primary else {"agg": "count"}
    main_title = title(primary) if primary else "Records"
    main_fmt = fmt(primary) if primary else "NUMBER"

    kpis = [("Records", {"agg": "count"}, "NUMBER")]
    kpis += [(title(m["name"]), agg_of(m["name"]), fmt(m["name"])) for m in measures[:5]]
    span = {1: 12, 2: 6, 3: 4, 4: 3, 5: 2, 6: 2}[len(kpis)]
    for heading, measure, value_format in kpis:
        add("Overview", "KPI_CARD", heading, {"measure": measure, "date": date if flows else None}, value_format, span, 140)

    if date:
        add("Overview", "AREA_CHART", f"{main_title} by month", {"measure": main, "group": date, "bucket": "month"},
            main_fmt, 8)
    if dims:
        add("Overview", "DONUT_CHART", f"{main_title} by {label(dims[0]['name']).lower()}",
            {"measure": main, "group": dims[0]["name"]}, main_fmt, 4 if date else 6)
    for index, dim in enumerate(dims[1:4]):
        kind = ("HBAR_CHART", "TREEMAP", "BAR_CHART")[index]
        add("Overview", kind, f"{main_title} by {label(dim['name']).lower()}",
            {"measure": main, "group": dim["name"]}, main_fmt, 4)

    if len(dims) >= 2:
        first, second = dims[0]["name"], min(dims[1:4], key=lambda c: c["distinct"])["name"]
        across = next((c["name"] for c in dims[1:] if c["name"] != second), first)
        add("Breakdown", "STACKED_BAR", f"{main_title}: {label(first).lower()} by {label(second).lower()}",
            {"measure": main, "group": first, "series": second}, main_fmt, 12, 280)
        add("Breakdown", "MATRIX", f"{label(across)} × {label(second).lower()}",
            {"measure": main, "group": across, "series": second},
            main_fmt, 12, 300)
    for dim in dims[4:10]:
        add("Breakdown", "HBAR_CHART", f"{main_title} by {label(dim['name']).lower()}",
            {"measure": main, "group": dim["name"]}, main_fmt, 4)
    if primary and dims and main["agg"] == "sum":
        add("Breakdown", "WATERFALL", f"How {label(dims[0]['name']).lower()} adds up",
            {"measure": main, "group": dims[0]["name"]}, main_fmt, 12, 260)

    if len(measures) >= 2 and dims:
        widest = max(dims[:4], key=lambda c: c["distinct"])["name"]
        other = next((m["name"] for m in measures[1:] if _concept(m["name"]) != _concept(primary)), measures[1]["name"])
        add("Compare", "SCATTER", f"{title(primary)} against {title(other).lower()} per {label(widest).lower()}",
            {"measure": main, "measure2": agg_of(other), "group": widest}, main_fmt, 12, 320)
        for dim in dims[:2]:
            if fmt(other) == main_fmt and agg_of(other)["agg"] == main["agg"]:
                add("Compare", "COMBO", f"{title(primary)} and {title(other).lower()} by {label(dim['name']).lower()}",
                    {"measure": main, "measure2": agg_of(other), "group": dim["name"]}, main_fmt, 6)

    shown = [c["name"] for c in [*ids[:1], *dims[:4], *measures[:4]]] or data.columns[:10]
    add("Details", "DATA_TABLE", f"Top rows by {label(primary).lower()}" if primary else "Rows",
        {"columns": shown, "sort": primary, "where": None}, main_fmt, 12, 420)
    return widgets
