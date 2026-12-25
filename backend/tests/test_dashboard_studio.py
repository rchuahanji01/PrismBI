"""Formulas, pivots, auto-designed dashboards and joins, on synthetic data."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.bi.formula import FormulaError, compile_formula
from tests.test_dashboard_templates import LOANS_SQL, execute
from tests.test_hardening import admin, make_report


def compile_(text: str) -> str:
    def column(name: str) -> str:
        if name not in ("amount", "status"):
            raise ValueError(f"unknown {name}")
        return f'"{name}"'

    return compile_formula(text, column, lambda c, op, v: f"{column(c)} {op} ?")


def test_formulas_allow_arithmetic_and_nothing_else() -> None:
    sql = compile_("SUMIF(amount, status = 'A=B' AND amount > -5) / SUM(amount) * 100")
    assert "NULLIF" in sql and "CASE WHEN" in sql and "'A=B'" not in sql
    for bad in ("__import__('os')", "SUM(amount); DROP TABLE users", "amount.__class__", "SUM(password)",
                "pg_sleep(10)", "SUM(amount) ** 99", "(SELECT 1)", "x" * 400):
        with pytest.raises((FormulaError, ValueError)):
            compile_(bad)


def test_auto_dashboard_formula_and_pivot(client: TestClient, monkeypatch) -> None:
    report = make_report(client, admin(client), monkeypatch, sql=LOANS_SQL)
    res = client.post("/api/v1/dashboards/auto", headers=admin(client),
                      json={"report_id": report["id"], "name": f"auto-{uuid.uuid4().hex[:8]}"})
    assert res.status_code == 201, res.text
    dashboard_id = res.json()["id"]
    data, _ = execute(client, dashboard_id, admin(client))
    assert not {k: d["error"] for k, d in data.items() if d["error"]}
    assert data[("Overview", "Records")]["kpi_value"] == 700
    assert data[("Overview", "Principal outstanding")]["kpi_value"] == 70000
    pivot = next(d for d in data.values() if d.get("series"))
    assert sum(v for row in pivot["rows"] for k, v in row.items() if k != "label" and v) == 70000

    widgets = client.get(f"/api/v1/dashboards/{dashboard_id}", headers=admin(client)).json()["widgets"]
    widgets[0]["query"] = {"measure": {"agg": "formula",
                                       "text": "SUMIF(principal_outstanding, npa_flag = 'Y') / SUM(principal_outstanding) * 100"}}
    saved = client.patch(f"/api/v1/dashboards/{dashboard_id}", headers=admin(client), json={"widgets": widgets})
    assert saved.status_code == 200, saved.text
    data, _ = execute(client, dashboard_id, admin(client))
    assert data[("Overview", "Records")]["kpi_value"] == 10.0


def test_combine_joins_a_lookup_and_refuses_repeated_keys(client: TestClient, monkeypatch) -> None:
    loans = make_report(client, admin(client), monkeypatch, sql=LOANS_SQL)
    lookup = make_report(client, admin(client), monkeypatch,
                         sql="SELECT 'North' AS zone, 'Asha' AS head UNION ALL SELECT 'South', 'Ravi'")
    # Both must share a connection.
    body = {"name": f"j-{uuid.uuid4().hex[:8]}", "left_report_id": loans["id"], "right_report_id": lookup["id"],
            "left_key": "zone", "right_key": "zone"}
    assert "same database connection" in client.post("/api/v1/dashboards/combine", headers=admin(client), json=body).text

    from app.database.session import SessionLocal
    from app.models.report import ReportDefinition

    with SessionLocal() as db:
        db.get(ReportDefinition, lookup["id"]).connection_id = loans["connection_id"]
        db.commit()
    res = client.post("/api/v1/dashboards/combine", headers=admin(client), json=body)
    assert res.status_code == 201, res.text
    columns = client.get(f"/api/v1/dashboards/columns/{res.json()['report_id']}", headers=admin(client)).json()
    assert columns["rows"] == 700 and "head" in [c["name"] for c in columns["columns"]]

    repeated = {**body, "name": "j-bad", "left_report_id": lookup["id"], "right_report_id": loans["id"]}
    assert "counted more than once" in client.post("/api/v1/dashboards/combine", headers=admin(client), json=repeated).text


def test_auto_design_ignores_future_dates_and_counts_are_not_money(client: TestClient, monkeypatch) -> None:
    sql = (
        "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 80) "
        "SELECT i * 100 AS outstanding, i % 7 + 20 AS emi_balance_count, '2045-01-01' AS maturity_date, "
        "CASE WHEN i % 2 = 0 THEN 'A' ELSE 'B' END AS zone FROM n"
    )
    report = make_report(client, admin(client), monkeypatch, sql=sql)
    res = client.post("/api/v1/dashboards/auto", headers=admin(client),
                      json={"report_id": report["id"], "name": f"auto-{uuid.uuid4().hex[:8]}"})
    assert res.status_code == 201, res.text
    widgets = client.get(f"/api/v1/dashboards/{res.json()['id']}", headers=admin(client)).json()["widgets"]
    assert not [w for w in widgets if w["widget_type"] == "AREA_CHART" or (w["query"] or {}).get("date")]
    formats = {w["title"]: w["value_format"] for w in widgets if w["widget_type"] == "KPI_CARD"}
    assert formats["Outstanding"] == "CURRENCY" and formats["Emi balance count"] == "NUMBER"
