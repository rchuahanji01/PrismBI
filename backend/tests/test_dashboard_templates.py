"""Templates and server-side aggregation on synthetic data."""
import uuid

from fastapi.testclient import TestClient

from app.bi.engine import Dataset
from app.bi.templates import TEMPLATES, bind_visual, match_columns
from tests.test_hardening import admin, make_report, make_user

# 700 loans: more than the old 500-row ceiling. Every 10th is NPA.
LOANS_SQL = (
    "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 700) "
    "SELECT 'LN' || i AS loan_account_no, 100 AS principal_outstanding, "
    "CASE WHEN i % 10 = 0 THEN 'Y' ELSE 'N' END AS npa_flag, "
    "CASE WHEN i <= 500 THEN 'North' ELSE 'South' END AS zone, "
    "CASE WHEN i % 2 = 0 THEN 'Home' ELSE 'Gold' END AS product_name FROM n"
)


def build(client: TestClient, monkeypatch, rules=()) -> tuple[int, int, dict]:
    report = make_report(client, admin(client), monkeypatch, sql=LOANS_SQL)
    match = client.post(
        "/api/v1/dashboards/templates/loan_portfolio/match", headers=admin(client), json={"report_ids": [report["id"]]}
    )
    assert match.status_code == 200, match.text
    res = client.post(
        "/api/v1/dashboards/from-template", headers=admin(client),
        json={"template": "loan_portfolio", "name": f"d-{uuid.uuid4().hex[:8]}",
              "sources": match.json()["suggestions"], "rules": list(rules)},
    )
    assert res.status_code == 201, res.text
    return res.json()["id"], report["id"], res.json()


def execute(client: TestClient, dashboard_id: int, headers, **body) -> tuple[dict, dict]:
    dash = client.get(f"/api/v1/dashboards/{dashboard_id}", headers=headers).json()
    res = client.post(f"/api/v1/dashboards/{dashboard_id}/execute", headers=headers, json=body)
    assert res.status_code == 200, res.text
    return {(w["page"], w["title"]): res.json()["widget_data"][w["id"]] for w in dash["widgets"] if w["id"] in res.json()["widget_data"]}, res.json()


def test_template_totals_cover_every_row_and_apply_rules(client: TestClient, monkeypatch) -> None:
    rule = {"name": "South zone loans", "source": "loans", "column": "zone", "operator": "=", "value": "south",
            "warn_at": 100, "bad_at": 500}
    dashboard_id, _, created = build(client, monkeypatch, [rule])
    assert any("Collections" in s for s in created["skipped"])  # no demand/collection columns
    data, response = execute(client, dashboard_id, admin(client))
    assert data[("Portfolio Overview", "Principal Outstanding")]["kpi_value"] == 70000
    npa = data[("Portfolio Overview", "Gross NPA %")]
    assert (npa["kpi_value"], npa["status"]) == (10.0, "bad")
    mine = data[("My Rules", "South zone loans")]
    assert (mine["kpi_value"], mine["status"]) == (200, "warn")
    assert response["available_fields"]["zone"] == ["North", "South"]
    assert not [d["error"] for d in data.values() if d["error"]]


def test_slicers_and_click_filters_apply_in_the_database(client: TestClient, monkeypatch) -> None:
    dashboard_id, _, _ = build(client, monkeypatch)
    data, _ = execute(client, dashboard_id, admin(client), filters={"zone": ["South"]},
                      cross_filter={"field": "product_name", "value": "Home"}, page="Portfolio Overview")
    assert data.get(("Portfolio Overview", "Loan Accounts"))["kpi_value"] == 100


def test_mapping_rejects_unknown_columns_and_hidden_reports(client: TestClient, monkeypatch) -> None:
    dashboard_id, report_id, _ = build(client, monkeypatch)
    res = client.post(
        "/api/v1/dashboards/from-template", headers=admin(client),
        json={"template": "loan_portfolio", "name": "bad-map",
              "sources": {"loans": {"report_id": report_id, "mapping": {"outstanding": "1); DROP TABLE users;--"}}}},
    )
    assert res.status_code == 400 and "unknown columns" in res.text
    _, _, outsider = make_user(client, "REPORT_CREATOR")
    assert client.post(
        "/api/v1/dashboards/templates/loan_portfolio/match", headers=outsider, json={"report_ids": [report_id]}
    ).status_code == 404
    data, response = execute(client, dashboard_id, outsider)
    assert all(d["kpi_value"] is None and not d["rows"] for d in data.values())
    assert response["available_fields"] == {}


def test_trend_keeps_the_latest_months_and_unmatched_filters_are_reported(client: TestClient, monkeypatch) -> None:
    sql = (
        "WITH RECURSIVE n(i) AS (SELECT 0 UNION ALL SELECT i + 1 FROM n WHERE i < 59) "
        "SELECT printf('%d-%02d-01', 2020 + i / 12, i % 12 + 1) AS txn_date, 10 AS amount FROM n"
    )
    report = make_report(client, admin(client), monkeypatch, sql=sql)
    # The stand-in connection runs on SQLite, so use its month expression.
    monkeypatch.setattr(Dataset, "month", lambda self, column: f"SUBSTR({self.quote(column)}, 1, 7)")
    res = client.post(
        "/api/v1/dashboards/from-template", headers=admin(client),
        json={"template": "transactions", "name": f"t-{uuid.uuid4().hex[:8]}",
              "sources": {"transactions": {"report_id": report["id"], "mapping": {"amount": "amount", "txn_date": "txn_date"}}}},
    )
    assert res.status_code == 201, res.text
    data, _ = execute(client, res.json()["id"], admin(client), filters={"zone": ["North"]})
    trend = data[("Transactions", "Value by Month")]
    assert not trend["error"], trend["error"]
    labels = [r["label"] for r in trend["rows"]]
    assert (labels[0], labels[-1], len(labels)) == ("2022-01", "2024-12", 36)
    assert trend["ignored_filters"] == ["zone"]


def test_every_template_binds_when_all_fields_are_mapped() -> None:
    for template in TEMPLATES.values():
        for page in template["pages"]:
            source = next(s for s in template["sources"] if s["key"] == page["source"])
            mapping = match_columns(source["fields"], [f["key"] for f in source["fields"]])
            assert all(bind_visual(v, mapping) for v in page["visuals"]), (template["key"], page["name"])


def test_uploaded_sheet_can_be_exported_without_a_restart(client: TestClient) -> None:
    res = client.post(
        "/api/v1/datasets/upload", headers=admin(client), data={"dataset_name": f"up-{uuid.uuid4().hex[:6]}"},
        files={"file": ("a.csv", b"account_no,closing_balance\nA1,10\nA2,20\n", "text/csv")},
    )
    assert res.status_code == 201, res.text
    from app.database.session import SessionLocal
    from app.models.report import ReportDefinition, ReportTemplateVersion

    with SessionLocal() as db:
        report = db.get(ReportDefinition, res.json()[0]["report_id"])
        assert db.query(ReportTemplateVersion).filter_by(report_id=report.id, version=report.current_version).count() == 1
