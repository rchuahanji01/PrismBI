"""Security and integrity behaviour. Uses synthetic data on SQLite."""
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.models.audit import AuditLog
from app.models.report import (
    ApprovalRequest,
    DeliveryLog,
    DeliveryStatus,
    DeliveryType,
    ExecutionStatus,
    OutputFormat,
    ReportExecution,
    ReportSchedule,
    ScheduleFrequency,
)
from app.reporting.excel_generator import generate_excel_report
from app.scheduling.runner import _compute_next_run
from app.security import totp
from app.security.sql_policy import SQLPolicyViolation, validate_read_only_sql
from app.services.delivery_service import deliver_execution_reports, validate_destination
from app.services.execution_service import run_execution_pipeline
from app.validation.engine import run_validation_rules
from tests.conftest import TestingSessionLocal, get_auth_headers

ADMIN_PASSWORD = "Admin@BankFlow2026"
PASSWORD = "Synthetic#Pass2026"


def admin(client: TestClient) -> dict[str, str]:
    return get_auth_headers(client, "admin", ADMIN_PASSWORD)


def make_user(client: TestClient, role: str) -> tuple[str, int, dict[str, str]]:
    name = f"u{uuid.uuid4().hex[:10]}"
    res = client.post(
        "/api/v1/users", headers=admin(client),
        json={"username": name, "email": f"{name}@example.test", "full_name": "Synthetic User",
              "password": PASSWORD, "role": role},
    )
    assert res.status_code == 201, res.text
    return name, res.json()["id"], get_auth_headers(client, name, PASSWORD)


@pytest.fixture()
def storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("REPORT_STORAGE_DIR", str(tmp_path))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def make_report(client: TestClient, headers: dict[str, str], monkeypatch, sql="SELECT 1 AS val", **extra) -> dict:
    """A report whose 'external' database is the test SQLite file."""
    from sqlalchemy import create_engine

    monkeypatch.setattr(
        "app.connectors.manager.create_external_engine",
        lambda conn, timeout_seconds=None: create_engine("sqlite:///./test_bankflow.db"),
    )
    # SQLite has no SET TRANSACTION, so present the connection as SQL Server.
    conn = client.post(
        "/api/v1/connections", headers=admin(client),
        json={"name": f"c-{uuid.uuid4().hex[:8]}", "db_type": "MSSQL", "host": "db.example.test",
              "port": 1433, "database_name": "core", "username": "ro", "password": "synthetic"},
    ).json()
    res = client.post(
        "/api/v1/reports", headers=headers,
        json={"name": f"r-{uuid.uuid4().hex[:8]}", "connection_id": conn["id"], "sql_query": sql, **extra},
    )
    assert res.status_code == 201, res.text
    return res.json()


def run_sync(client: TestClient, headers, report_id: int) -> dict:
    res = client.post("/api/v1/executions", headers=headers, json={"report_id": report_id, "run_async": False})
    assert res.status_code == 201, res.text
    return res.json()


@pytest.mark.parametrize(
    "dialect,sql",
    [
        ("MSSQL", "SELECT * INTO stolen FROM accounts"),
        ("POSTGRESQL", "SELECT pg_read_file('/etc/passwd')"),
        ("POSTGRESQL", "SELECT set_config('transaction_read_only', 'off', false)"),
        ("POSTGRESQL", "WITH d AS (DELETE FROM accounts RETURNING *) SELECT * FROM d"),
        ("POSTGRESQL", "SELECT * FROM pg_catalog.pg_authid"),
        ("ORACLE", "SELECT * FROM accounts FOR UPDATE"),
        ("ORACLE", "SELECT utl_http.request('http://example.test') FROM dual"),
        ("MSSQL", "SELECT * FROM OPENROWSET('x', 'y', 'z') AS t"),
        ("MYSQL", "SELECT LOAD_FILE('/etc/passwd')"),
        ("MYSQL", "SELECT /*!50000 SLEEP(100) */ 1"),
    ],
)
def test_sql_guard_blocks_read_shaped_attacks(dialect: str, sql: str) -> None:
    with pytest.raises(SQLPolicyViolation):
        validate_read_only_sql(sql, dialect)


@pytest.mark.parametrize(
    "dialect,sql",
    [
        ("POSTGRESQL", "SELECT REPLACE(name, 'a', 'b'), created_at::date FROM t WHERE d >= :d AND n = ':x'"),
        ("MSSQL", "SELECT TOP 5 name FROM dbo.accounts WHERE amount > :min_amount"),
        ("ORACLE", "SELECT NVL(a, 0) FROM accounts WHERE status = :status"),
        ("MYSQL", "SELECT `name`, SUM(amount) FROM t GROUP BY `name` HAVING SUM(amount) > :m"),
    ],
)
def test_sql_guard_accepts_normal_reporting_sql(dialect: str, sql: str) -> None:
    assert validate_read_only_sql(sql, dialect)


def test_viewer_sees_only_what_is_shared(client: TestClient, monkeypatch, storage) -> None:
    report = make_report(client, admin(client), monkeypatch)
    rid = report["id"]
    done = run_sync(client, admin(client), rid)
    assert done["status"] == "COMPLETED", done
    _, viewer_id, viewer = make_user(client, "REPORT_VIEWER")

    assert rid not in [r["id"] for r in client.get("/api/v1/reports", headers=viewer).json()]
    assert client.get(f"/api/v1/reports/{rid}", headers=viewer).status_code == 404
    assert client.post(f"/api/v1/reports/{rid}/run-view", headers=viewer, json={}).status_code == 404
    assert client.get(f"/api/v1/executions/{done['id']}/download", headers=viewer).status_code == 404
    assert client.get(f"/api/v1/reports/{rid}/shares", headers=viewer).status_code == 404
    assert all(e["report_id"] != rid for e in client.get("/api/v1/executions", headers=viewer).json())
    assert client.get("/api/v1/connections", headers=viewer).status_code == 403
    assert client.get("/api/v1/deliveries/configs", headers=viewer).json() == []
    assert client.get("/api/v1/schedules", headers=viewer).status_code == 200
    summary = client.get("/api/v1/dashboard/summary", headers=viewer).json()
    assert summary["recent_executions"] == [] and summary["total_reports"] == 0
    assert summary["status_breakdown"] == [] and summary["executed_today"] == 0

    dash = client.post(
        "/api/v1/dashboards", headers=admin(client),
        json={"name": f"d-{uuid.uuid4().hex[:8]}",
              "widgets": [{"id": "w", "title": "t", "report_id": rid, "widget_type": "DATA_TABLE"}]},
    ).json()
    data = client.post(f"/api/v1/dashboards/{dash['id']}/execute", headers=viewer, json={}).json()
    assert data["widget_data"]["w"]["rows"] == []

    share = client.post(
        f"/api/v1/reports/{rid}/shares", headers=admin(client), json={"shared_with_user_id": viewer_id}
    )
    assert share.status_code == 201
    assert client.get(f"/api/v1/reports/{rid}", headers=viewer).status_code == 200
    assert client.get(f"/api/v1/executions/{done['id']}/download", headers=viewer).status_code == 200
    # View access never becomes edit access.
    assert client.get(f"/api/v1/reports/{rid}/shares", headers=viewer).status_code == 403


def test_creator_cannot_touch_another_creators_report(client: TestClient, monkeypatch) -> None:
    report = make_report(client, admin(client), monkeypatch)
    _, _, other = make_user(client, "REPORT_CREATOR")
    assert client.patch(f"/api/v1/reports/{report['id']}", headers=other, json={"name": "mine"}).status_code == 404
    assert client.post(
        f"/api/v1/reports/{report['id']}/shares", headers=other, json={"shared_with_role": "REPORT_CREATOR"}
    ).status_code == 404


def test_approval_gate(client: TestClient, monkeypatch, storage) -> None:
    _, _, maker = make_user(client, "REPORT_CREATOR")
    _, _, checker = make_user(client, "REPORT_REVIEWER")
    report = make_report(client, maker, monkeypatch, requires_approval=True)
    ex = run_sync(client, maker, report["id"])
    assert ex["status"] == "AWAITING_APPROVAL" and ex["report_version"] == 1 and ex["file_sha256"]
    url = f"/api/v1/executions/{ex['id']}/download"
    assert client.get(url, headers=maker).status_code == 403
    assert client.get(url, headers=checker).status_code == 200

    pending = [a for a in client.get("/api/v1/approvals", headers=checker).json() if a["execution_id"] == ex["id"]]
    approve = f"/api/v1/approvals/{pending[0]['id']}/approve"
    reject = f"/api/v1/approvals/{pending[0]['id']}/reject"
    assert client.post(reject, headers=checker, json={"comments": "  "}).status_code == 400
    # The maker may not switch the control off.
    assert client.patch(
        f"/api/v1/reports/{report['id']}", headers=maker, json={"requires_approval": False}
    ).status_code == 403

    # A tampered artifact cannot be approved.
    path = next(storage.glob(f"*exec{ex['id']}_*"))
    original = path.read_bytes()
    path.write_bytes(original + b"x")
    assert client.post(approve, headers=checker, json={}).status_code == 409
    path.write_bytes(original)
    assert client.post(approve, headers=checker, json={}).status_code == 200
    assert client.get(url, headers=maker).status_code == 200


def test_report_change_supersedes_pending_approval(client: TestClient, monkeypatch, storage) -> None:
    _, _, maker = make_user(client, "REPORT_CREATOR")
    _, _, checker = make_user(client, "REPORT_REVIEWER")
    report = make_report(client, maker, monkeypatch, requires_approval=True)
    ex = run_sync(client, maker, report["id"])
    assert client.patch(
        f"/api/v1/reports/{report['id']}", headers=maker, json={"sql_query": "SELECT 2 AS val"}
    ).status_code == 200
    db = TestingSessionLocal()
    try:
        request = db.query(ApprovalRequest).filter_by(execution_id=ex["id"]).one()
        assert request.status.value == "REJECTED"
        approval_id = request.id
    finally:
        db.close()
    assert client.post(f"/api/v1/approvals/{approval_id}/approve", headers=checker, json={}).status_code == 400


def test_queued_job_keeps_its_version_and_runs_once(client: TestClient, monkeypatch, storage) -> None:
    report = make_report(client, admin(client), monkeypatch, sql="SELECT 1 AS val")
    db = TestingSessionLocal()
    try:
        ex = ReportExecution(report_id=report["id"], report_version=1, status=ExecutionStatus.QUEUED,
                             output_format=OutputFormat.CSV)
        db.add(ex)
        db.commit()
        client.patch(f"/api/v1/reports/{report['id']}", headers=admin(client), json={"sql_query": "SELECT 2 AS val"})
        first = run_execution_pipeline(db, ex.id)
        assert first.status == ExecutionStatus.COMPLETED, first.failure_reason
        assert Path(first.file_path).read_text().split() == ["val", "1"]
        name = first.file_name
        assert run_execution_pipeline(db, ex.id).file_name == name  # redelivered message is a no-op
    finally:
        db.close()


def test_truncated_result_produces_no_file(client: TestClient, monkeypatch, storage) -> None:
    monkeypatch.setenv("MAX_EXPORT_ROWS", "1")
    get_settings.cache_clear()
    report = make_report(client, admin(client), monkeypatch, sql="SELECT 1 AS v UNION ALL SELECT 2")
    ex = run_sync(client, admin(client), report["id"])
    assert (ex["status"], ex["failure_code"], ex["file_name"]) == ("FAILED", "TRUNCATED", None)


def test_delivery_is_sent_once(client: TestClient, monkeypatch, storage) -> None:
    report = make_report(client, admin(client), monkeypatch)
    res = client.post(
        "/api/v1/deliveries/configs", headers=admin(client),
        json={"report_id": report["id"], "name": "drop", "delivery_type": "LOCAL", "destination": "finance"},
    )
    assert res.status_code == 201, res.text
    ex = run_sync(client, admin(client), report["id"])
    db = TestingSessionLocal()
    try:
        row = db.query(ReportExecution).filter_by(id=ex["id"]).one()
        deliver_execution_reports(db, row)
        logs = db.query(DeliveryLog).filter_by(execution_id=ex["id"]).all()
        assert [(log.status, log.attempt_count) for log in logs] == [(DeliveryStatus.DELIVERED, 1)]
    finally:
        db.close()


def test_delivery_destination_rules(monkeypatch) -> None:
    with pytest.raises(ValueError, match="host_key_sha256"):
        validate_destination(DeliveryType.SFTP, "sftp.example.test", {})
    monkeypatch.setenv("DELIVERY_ALLOWED_EMAIL_DOMAINS", "bank.example")
    get_settings.cache_clear()
    validate_destination(DeliveryType.EMAIL, "mis@bank.example", None)
    with pytest.raises(ValueError, match="approved"):
        validate_destination(DeliveryType.EMAIL, "mis@bank.example,x@evil.example", None)
    get_settings.cache_clear()


def test_lockout_and_token_revocation(client: TestClient) -> None:
    name, user_id, headers = make_user(client, "REPORT_VIEWER")
    for _ in range(5):
        assert client.post("/api/v1/auth/login", json={"username": name, "password": "no"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"username": name, "password": PASSWORD}).status_code == 401
    assert client.patch(f"/api/v1/users/{user_id}", headers=admin(client), json={"unlock": True}).status_code == 200
    fresh = get_auth_headers(client, name, PASSWORD)
    assert client.post("/api/v1/auth/logout", headers=fresh).status_code == 204
    assert client.get("/api/v1/auth/me", headers=fresh).status_code == 401
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_password_policy_and_change(client: TestClient) -> None:
    res = client.post(
        "/api/v1/users", headers=admin(client),
        json={"username": "weakpw", "email": "weak@example.test", "full_name": "Weak", "password": "password1"},
    )
    assert res.status_code == 400
    name, _, headers = make_user(client, "REPORT_VIEWER")
    changed = client.post(
        "/api/v1/auth/change-password", headers=headers,
        json={"current_password": PASSWORD, "new_password": "Another#Pass2026"},
    )
    assert changed.status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    new = {"Authorization": f"Bearer {changed.json()['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=new).status_code == 200


def test_totp_matches_rfc6238_vector() -> None:
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # gitleaks:allow (synthetic test value)
    assert totp.code_at(secret, 59 // 30) == "287082"


def test_mfa_login_and_replay(client: TestClient, monkeypatch) -> None:
    name, _, headers = make_user(client, "REPORT_VIEWER")
    secret = client.post("/api/v1/auth/mfa/setup", headers=headers).json()["secret"]
    clock = [1_900_000_000.0]
    monkeypatch.setattr(totp.time, "time", lambda: clock[0])
    code = lambda: totp.code_at(secret, int(clock[0] // 30))  # noqa: E731
    assert client.post("/api/v1/auth/mfa/enable", headers=headers, json={"code": code()}).status_code == 200
    monkeypatch.undo()
    monkeypatch.setattr(totp.time, "time", lambda: clock[0])
    clock[0] += 60
    base = {"username": name, "password": PASSWORD}
    assert client.post("/api/v1/auth/login", json=base).json()["detail"] == "MFA_REQUIRED"
    good = code()
    assert client.post("/api/v1/auth/login", json={**base, "otp": good}).status_code == 200
    assert client.post("/api/v1/auth/login", json={**base, "otp": good}).status_code == 401


def test_validation_uses_decimals_and_never_skips_silently() -> None:
    cols = [{"name": "dr", "type": "Decimal"}, {"name": "cr", "type": "Decimal"}]
    rows = [{"dr": Decimal("0.10"), "cr": Decimal("0.30")}, {"dr": Decimal("0.20"), "cr": Decimal("0")}]
    rule = {"type": "RECONCILIATION", "left_column": "dr", "right_column": "cr", "tolerance": "0"}
    assert run_validation_rules([rule], cols, rows)["passed"]
    assert not run_validation_rules([{"type": "TOTAL_AMOUNT", "column": "typo"}], cols, rows)["passed"]
    warn = run_validation_rules([{"type": "MIN_ROWS", "value": 5, "severity": "WARNING"}], cols, rows)
    assert warn["passed"] and not warn["checks"][0]["passed"]


def test_excel_does_not_emit_formulas(tmp_path: Path) -> None:
    out = tmp_path / "x.xlsx"
    generate_excel_report(
        output_path=out, report_name="=cmd", columns=[{"name": "=h", "type": "str"}],
        rows=[{"=h": "=HYPERLINK(\"http://example.test\")"}], parameters={},
    )
    wb = openpyxl.load_workbook(out)
    assert not [c.coordinate for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.data_type == "f"]


def test_audit_chain_detects_edits(client: TestClient) -> None:
    headers = admin(client)
    assert client.get("/api/v1/audit/verify", headers=headers).json()["valid"]
    db = TestingSessionLocal()
    try:
        row = db.query(AuditLog).order_by(AuditLog.id).first()
        original, row.action = row.action, "NOTHING_HAPPENED"
        db.commit()
        result = client.get("/api/v1/audit/verify", headers=headers).json()
        assert not result["valid"] and result["first_bad_id"] == row.id
        row.action = original
        db.commit()
    finally:
        db.close()


def test_schedule_times_honour_timezone_weekday_and_cron() -> None:
    now = datetime(2026, 6, 15, 10, 0, tzinfo=timezone.utc)  # a Monday
    weekly = ReportSchedule(frequency=ScheduleFrequency.WEEKLY, day_of_week="FRIDAY", execution_time="08:00",
                            timezone="Asia/Kolkata")
    assert _compute_next_run(weekly, now) == datetime(2026, 6, 19, 2, 30, tzinfo=timezone.utc)
    cron = ReportSchedule(frequency=ScheduleFrequency.CRON, cron_expression="15 6 * * 0", timezone="UTC")
    assert _compute_next_run(cron, now) == datetime(2026, 6, 21, 6, 15, tzinfo=timezone.utc)
    with pytest.raises(ValueError):
        _compute_next_run(ReportSchedule(frequency=ScheduleFrequency.CRON, cron_expression="bad"), now)


def test_production_refuses_published_secrets() -> None:
    assert Settings(APP_ENV="production").production_config_errors()


def test_failed_validation_keeps_its_evidence(client: TestClient, monkeypatch, storage) -> None:
    report = make_report(
        client, admin(client), monkeypatch, sql="SELECT 5 AS amount",
        validation_rules=[{"type": "RECONCILIATION", "left_column": "amount", "expected_total": "7"}],
    )
    ex = run_sync(client, admin(client), report["id"])
    assert (ex["status"], ex["failure_code"], ex["row_count"]) == ("FAILED", "VALIDATION", 1)
    assert ex["validation_results"]["checks"][0]["difference"] == "2"
    assert ex["file_name"] is None
