"""Built-in banking dashboard templates.

A template names the *fields* it needs, not column names. Each field lists common
spellings so an uploaded sheet can be matched automatically and corrected by the user.
A visual whose fields are not mapped is left out.
"""
import re
from typing import Any


def field(key: str, label: str, *aliases: str) -> dict[str, Any]:
    return {"key": key, "label": label, "aliases": [key, *aliases]}


def m(agg: str, name: str | None = None, **extra: Any) -> dict[str, Any]:
    return {"agg": agg, **({"field": name} if name else {}), **extra}


def ratio(num: dict, den: dict) -> dict[str, Any]:
    return {"agg": "ratio", "num": num, "den": den}


def kpi(
    title: str, measure: dict, fmt: str = "CURRENCY", rule: dict | None = None, span: int = 3, trend: str | None = None
) -> dict[str, Any]:
    return {"type": "KPI_CARD", "title": title, "measure": measure, "format": fmt, "rule": rule, "span": span, "date": trend}


def chart(kind: str, title: str, group: str, measure: dict, fmt: str = "CURRENCY", span: int = 6, **extra: Any) -> dict:
    return {"type": kind, "title": title, "group": group, "measure": measure, "format": fmt, "span": span, **extra}


def gauge(title: str, measure: dict, rule: dict | None = None, span: int = 3) -> dict[str, Any]:
    return {"type": "GAUGE", "title": title, "measure": measure, "format": "PERCENT", "rule": rule, "span": span}


def table(title: str, columns: list[str], sort: str | None = None, where: list | None = None) -> dict[str, Any]:
    return {"type": "DATA_TABLE", "title": title, "columns": columns, "sort": sort, "where": where, "span": 12}


def higher_is_bad(warn: float, bad: float) -> dict[str, Any]:
    return {"warn": warn, "bad": bad, "direction": "higher_is_bad"}


def higher_is_good(warn: float, bad: float) -> dict[str, Any]:
    return {"warn": warn, "bad": bad, "direction": "higher_is_good"}


ZERO_TOLERANCE = higher_is_bad(1, 1)

LOAN_FIELDS = [
    field("outstanding", "Principal outstanding", "principal_outstanding", "pos", "outstanding_amount", "total_outstanding", "balance_outstanding"),
    field("disbursed", "Disbursed amount", "disbursed_amount", "disbursement_amount", "loan_amount", "sanctioned_amount"),
    field("branch", "Branch", "branch_name", "branch_code"),
    field("product", "Product", "product_name", "loan_type", "scheme_name"),
    field("zone", "Zone / region", "region", "state"),
    field("dpd_bucket", "DPD bucket", "bucket", "ageing_bucket"),
    field("asset_class", "Asset classification", "asset_classification", "asset_category"),
    field("npa_flag", "NPA flag (Y/N)", "is_npa", "npa"),
    field("overdue", "Total overdue", "total_overdue", "overdue_amount"),
    field("provision", "Provision amount", "provision_amount"),
    field("demand", "Collection demand", "current_month_demand", "demand_amount"),
    field("collection", "Collection received", "current_month_collection", "collected_amount", "collection_amount"),
    field("disbursement_date", "Disbursement date", "disbursal_date", "sanction_date"),
    field("account", "Loan account number", "loan_account_no", "account_no", "loan_no"),
    field("customer", "Customer name", "customer_name", "borrower_name"),
    field("dpd", "Days past due", "dpd_days"),
]

NPA = ["npa_flag", "=", "Y"]
GNPA = ratio(m("sum", "outstanding", where=NPA), m("sum", "outstanding"))
EFFICIENCY = ratio(m("sum", "collection"), m("sum", "demand"))
NPA_RULE = higher_is_bad(3, 5)
EFF_RULE = higher_is_good(95, 90)

LOAN_PAGES = [
    {"name": "Portfolio Overview", "visuals": [
        kpi("Principal Outstanding", m("sum", "outstanding")),
        kpi("Loan Accounts", m("count"), "NUMBER"),
        kpi("Disbursed", m("sum", "disbursed"), trend="disbursement_date"),
        gauge("Gross NPA %", GNPA, NPA_RULE),
        chart("BAR_CHART", "Outstanding by Product", "product", m("sum", "outstanding"), span=4),
        chart("DONUT_CHART", "Outstanding by Zone", "zone", m("sum", "outstanding"), span=4),
        chart("HBAR_CHART", "Top Branches", "branch", m("sum", "outstanding"), span=4),
        chart("STACKED_BAR", "Zone by Product", "zone", m("sum", "outstanding"), series="product", span=6),
        chart("TREEMAP", "Branch Share of Book", "branch", m("sum", "outstanding"), span=6),
        chart("AREA_CHART", "Disbursement Trend", "disbursement_date", m("sum", "disbursed"), bucket="month", span=12),
    ]},
    {"name": "Asset Quality", "visuals": [
        kpi("NPA Outstanding", m("sum", "outstanding", where=NPA), span=4),
        kpi("Total Overdue", m("sum", "overdue"), span=4),
        kpi("Provision Held", m("sum", "provision"), span=4),
        chart("WATERFALL", "Book Build-up by DPD Bucket", "dpd_bucket", m("sum", "outstanding")),
        chart("PIE_CHART", "Asset Classification", "asset_class", m("count"), "NUMBER"),
        chart("BAR_CHART", "Gross NPA % by Product", "product", GNPA, "PERCENT"),
        chart("BAR_CHART", "Gross NPA % by Branch", "branch", GNPA, "PERCENT"),
        chart("MATRIX", "NPA Outstanding: Zone × Product", "zone", m("sum", "outstanding", where=NPA), series="product", span=12),
        table("Largest NPA Accounts", ["account", "customer", "branch", "product", "dpd", "outstanding"], "outstanding", NPA),
    ]},
    {"name": "Collections", "visuals": [
        kpi("Current Demand", m("sum", "demand"), span=4),
        kpi("Collected", m("sum", "collection"), span=4),
        gauge("Collection Efficiency %", EFFICIENCY, EFF_RULE, span=4),
        chart("COMBO", "Demand and Collection by Zone", "zone", m("sum", "demand"), measure2=m("sum", "collection"), span=12),
        chart("BAR_CHART", "Efficiency % by Branch", "branch", EFFICIENCY, "PERCENT", span=12),
        chart("BAR_CHART", "Efficiency % by Product", "product", EFFICIENCY, "PERCENT"),
        chart("BAR_CHART", "Overdue by Zone", "zone", m("sum", "overdue")),
    ]},
    {"name": "Data Checks", "visuals": [
        kpi("Rows without account number", m("count", where=["account", "empty"]), "NUMBER", ZERO_TOLERANCE, span=4),
        kpi("Rows without outstanding", m("count", where=["outstanding", "empty"]), "NUMBER", ZERO_TOLERANCE, span=4),
        kpi("Negative outstanding", m("count", where=["outstanding", "<", 0]), "NUMBER", ZERO_TOLERANCE, span=4),
    ]},
]

DEPOSIT_FIELDS = [
    field("closing", "Closing balance", "closing_balance", "current_balance", "balance"),
    field("opening", "Opening balance", "opening_balance"),
    field("credit", "Total credits", "total_credit", "credits"),
    field("debit", "Total debits", "total_debit", "debits"),
    field("branch", "Branch", "branch_name", "branch_code"),
    field("zone", "Zone / region", "region", "state"),
    field("account_type", "Account type", "product_name", "deposit_type"),
    field("status", "Account status", "account_status"),
    field("account", "Account number", "account_no", "account_id"),
    field("customer", "Customer name", "customer_name"),
    field("open_date", "Opening date", "opened_date", "account_open_date"),
]

CASA = ratio(
    m("sum", "closing", where=["account_type", "=", "Savings"]),
    m("sum", "closing"),
)

DEPOSIT_PAGES = [
    {"name": "Deposits Overview", "visuals": [
        kpi("Total Deposits", m("sum", "closing")),
        kpi("Accounts", m("count"), "NUMBER"),
        kpi("Average Balance", m("avg", "closing")),
        kpi("Savings Share %", CASA, "PERCENT"),
        chart("DONUT_CHART", "Balance by Account Type", "account_type", m("sum", "closing")),
        chart("BAR_CHART", "Balance by Zone", "zone", m("sum", "closing")),
        chart("HBAR_CHART", "Top Branches by Balance", "branch", m("sum", "closing"), span=4),
        chart("STACKED_BAR", "Zone by Account Type", "zone", m("sum", "closing"), series="account_type", span=8),
        chart("COMBO", "Credits and Debits by Zone", "zone", m("sum", "credit"), measure2=m("sum", "debit"), span=12),
        table("Largest Accounts", ["account", "customer", "branch", "account_type", "closing"], "closing"),
    ]},
    {"name": "Balance Checks", "visuals": [
        kpi("Balance mismatches", {"agg": "mismatch", "columns": ["opening", "credit", "debit", "closing"]}, "NUMBER", ZERO_TOLERANCE, span=4),
        kpi("Negative balances", m("count", where=["closing", "<", 0]), "NUMBER", ZERO_TOLERANCE, span=4),
        kpi("Dormant accounts", m("count", where=["status", "=", "Dormant"]), "NUMBER", span=4),
    ]},
]

TXN_FIELDS = [
    field("amount", "Amount", "txn_amount", "transaction_amount"),
    field("txn_date", "Transaction date", "transaction_date", "value_date"),
    field("channel", "Channel", "mode", "payment_mode"),
    field("txn_type", "Type (credit/debit)", "transaction_type", "dr_cr"),
    field("status", "Status", "txn_status"),
    field("zone", "Zone / region", "region"),
    field("branch", "Branch", "branch_code", "branch_name"),
    field("txn_id", "Transaction id", "transaction_id", "reference_no"),
]

FAILED = ["status", "=", "FAILED"]

TXN_PAGES = [
    {"name": "Transactions", "visuals": [
        kpi("Transaction Value", m("sum", "amount"), trend="txn_date"),
        kpi("Transactions", m("count"), "NUMBER", trend="txn_date"),
        kpi("Average Ticket", m("avg", "amount")),
        kpi("Failure Rate %", ratio(m("count", where=FAILED), m("count")), "PERCENT", higher_is_bad(2, 5)),
        chart("AREA_CHART", "Value by Month", "txn_date", m("sum", "amount"), bucket="month", span=12),
        chart("HBAR_CHART", "Value by Channel", "channel", m("sum", "amount"), span=4),
        chart("DONUT_CHART", "Credit vs Debit", "txn_type", m("sum", "amount"), span=4),
        chart("TREEMAP", "Value by Zone", "zone", m("sum", "amount"), span=4),
        chart("MATRIX", "Zone × Channel", "zone", m("sum", "amount"), series="channel", span=12),
    ]},
    {"name": "Exceptions", "visuals": [
        chart("BAR_CHART", "Failed by Channel", "channel", m("count", where=FAILED), "NUMBER", span=12),
        table("Largest Failed Transactions", ["txn_id", "txn_date", "channel", "branch", "amount", "status"], "amount", FAILED),
    ]},
]


def source(key: str, label: str, fields: list, required: list[str], slicers: list[str]) -> dict[str, Any]:
    return {"key": key, "label": label, "fields": fields, "required": required, "slicers": slicers}


LOANS = source("loans", "Loan data", LOAN_FIELDS, ["outstanding"], ["zone", "branch", "product"])
DEPOSITS = source("deposits", "Deposit data", DEPOSIT_FIELDS, ["closing"], ["zone", "branch", "account_type"])
TXNS = source("transactions", "Transaction data", TXN_FIELDS, ["amount"], ["zone", "channel"])


def _pages(source_key: str, pages: list) -> list[dict[str, Any]]:
    return [{**page, "source": source_key} for page in pages]


TEMPLATES: dict[str, dict[str, Any]] = {
    t["key"]: t for t in (
        {"key": "loan_portfolio", "name": "Loan Portfolio & NPA", "description": "Outstanding, asset quality, DPD, collections and data checks.",
         "sources": [LOANS], "pages": _pages("loans", LOAN_PAGES)},
        {"key": "deposits", "name": "Deposits & Balances", "description": "Deposit book, account mix, branch balances and reconciliation checks.",
         "sources": [DEPOSITS], "pages": _pages("deposits", DEPOSIT_PAGES)},
        {"key": "transactions", "name": "Transactions & Channels", "description": "Volume, value, channel mix, failures and exceptions.",
         "sources": [TXNS], "pages": _pages("transactions", TXN_PAGES)},
        {"key": "bank_360", "name": "Bank 360", "description": "Loans, deposits and transactions in one multi-page dashboard. Any source may be left out.",
         "sources": [LOANS, DEPOSITS, TXNS],
         "pages": _pages("loans", LOAN_PAGES[:3]) + _pages("deposits", DEPOSIT_PAGES[:1]) + _pages("transactions", TXN_PAGES[:1])},
        {"key": "generic", "name": "Any Spreadsheet", "description": "Totals, breakdowns and a trend for data that is not loans, deposits or transactions.",
         "sources": [source("data", "Your data", [
             field("value", "Number to total", "amount", "balance", "total"),
             field("category", "Group by", "branch_name", "branch", "product_name", "category", "type"),
             field("category2", "Second group", "zone", "region", "state", "status"),
             field("date", "Date", "as_on_date", "txn_date", "created_date"),
         ], ["value"], ["category", "category2"])],
         "pages": _pages("data", [{"name": "Summary", "visuals": [
             kpi("Total", m("sum", "value"), "NUMBER", span=4),
             kpi("Records", m("count"), "NUMBER", span=4),
             kpi("Average", m("avg", "value"), "NUMBER", span=4),
             chart("BAR_CHART", "Total by group", "category", m("sum", "value"), "NUMBER"),
             chart("DONUT_CHART", "Share by second group", "category2", m("sum", "value"), "NUMBER"),
             chart("LINE_CHART", "Monthly trend", "date", m("sum", "value"), "NUMBER", bucket="month", span=12),
         ]}])},
    )
}


def _normal(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def match_columns(fields: list[dict[str, Any]], columns: list[str]) -> dict[str, str]:
    """Map template fields to columns by name; first alias wins."""
    lookup = {_normal(c): c for c in columns}
    mapping: dict[str, str] = {}
    for spec in fields:
        for alias in spec["aliases"]:
            if (column := lookup.get(_normal(alias))) is not None:
                mapping[spec["key"]] = column
                break
    return mapping


class _Unmapped(Exception):
    pass


def _column(mapping: dict[str, str], key: str) -> str:
    if not mapping.get(key):
        raise _Unmapped(key)
    return mapping[key]


def _bind_measure(measure: dict[str, Any], mapping: dict[str, str]) -> dict[str, Any]:
    bound = dict(measure)
    if "field" in bound:
        bound["field"] = _column(mapping, bound["field"])
    if bound.get("where"):
        bound["where"] = [_column(mapping, bound["where"][0]), *bound["where"][1:]]
    if "columns" in bound:
        bound["columns"] = [_column(mapping, c) for c in bound["columns"]]
    for part in ("num", "den"):
        if part in bound:
            bound[part] = _bind_measure(bound[part], mapping)
    return bound


def bind_visual(visual: dict[str, Any], mapping: dict[str, str]) -> dict[str, Any] | None:
    """The stored query for a visual, or None when a field it needs is not mapped."""
    try:
        if visual["type"] == "DATA_TABLE":
            columns = [mapping[c] for c in visual["columns"] if mapping.get(c)]
            if not columns:
                return None
            where = visual.get("where")
            return {
                "columns": columns,
                "sort": mapping.get(visual.get("sort") or ""),
                "where": [_column(mapping, where[0]), *where[1:]] if where else None,
            }
        query: dict[str, Any] = {"measure": _bind_measure(visual["measure"], mapping)}
        if visual.get("date") and mapping.get(visual["date"]):
            query["date"] = mapping[visual["date"]]
        if visual.get("series"):
            query["series"] = _column(mapping, visual["series"])
        if visual.get("measure2"):
            query["measure2"] = _bind_measure(visual["measure2"], mapping)
        if visual.get("group"):
            query["group"] = _column(mapping, visual["group"])
            query["bucket"] = visual.get("bucket")
        return query
    except _Unmapped:
        return None
