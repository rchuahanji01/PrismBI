from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.models.report import (
    ApprovalRequest,
    ApprovalStatus,
    ExecutionStatus,
    OutputFormat,
    ReportDefinition,
    ReportExecution,
    ReportSchedule,
    ScheduleFrequency,
)
from app.scheduling.runner import _compute_next_run
from tests.conftest import TestingSessionLocal, get_auth_headers


def test_compute_next_run_daily_and_monthly() -> None:
    now = datetime(2026, 6, 15, 10, 0, tzinfo=timezone.utc)
    sched_daily = ReportSchedule(
        report_id=1,
        name="Daily",
        frequency=ScheduleFrequency.DAILY,
        execution_time="08:00",
    )
    next_daily = _compute_next_run(sched_daily, now)
    assert next_daily == datetime(2026, 6, 16, 8, 0, tzinfo=timezone.utc)

    sched_monthly = ReportSchedule(
        report_id=1,
        name="Monthly",
        frequency=ScheduleFrequency.MONTHLY,
        execution_time="08:00",
        day_of_month=10,
    )
    next_monthly = _compute_next_run(sched_monthly, now)
    assert next_monthly.month == 7
    assert next_monthly.day == 10


def test_maker_checker_approval_workflow(client: TestClient) -> None:
    admin_headers = get_auth_headers(client, "admin", "Admin@BankFlow2026")

    # Create a connection, a creator, and a reviewer
    conn_res = client.post(
        "/api/v1/connections",
        headers=admin_headers,
        json={
            "name": "Approval Test PG",
            "db_type": "POSTGRESQL",
            "host": "localhost",
            "port": 5432,
            "database_name": "bankflow",
            "username": "ro_user",
            "password": "secret",
        },
    )
    assert conn_res.status_code == 201
    conn_id = conn_res.json()["id"]

    client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "username": "creator1",
            "email": "creator1@bankflow.local",
            "full_name": "Creator One",
            "password": "Creator@Password1",
            "role": "REPORT_CREATOR",
        },
    )
    client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "username": "reviewer1",
            "email": "reviewer1@bankflow.local",
            "full_name": "Reviewer One",
            "password": "Reviewer@Password1",
            "role": "REPORT_REVIEWER",
        },
    )

    creator_headers = get_auth_headers(client, "creator1", "Creator@Password1")
    reviewer_headers = get_auth_headers(client, "reviewer1", "Reviewer@Password1")

    # Creator creates a report requiring approval
    rep_res = client.post(
        "/api/v1/reports",
        headers=creator_headers,
        json={
            "name": "Maker Checker Balance Report",
            "connection_id": conn_id,
            "sql_query": "SELECT 1 AS val",
            "default_format": "EXCEL",
            "requires_approval": True,
        },
    )
    assert rep_res.status_code == 201
    report_id = rep_res.json()["id"]

    # Simulate an execution awaiting approval requested by creator
    db = TestingSessionLocal()
    try:
        report_obj = db.query(ReportDefinition).filter(ReportDefinition.id == report_id).first()
        ex = ReportExecution(
            report_id=report_id,
            triggered_by_id=report_obj.created_by_id,
            status=ExecutionStatus.AWAITING_APPROVAL,
            output_format=OutputFormat.EXCEL,
        )
        db.add(ex)
        db.commit()
        db.refresh(ex)

        req = ApprovalRequest(
            execution_id=ex.id,
            report_id=report_id,
            requested_by_id=report_obj.created_by_id,
            status=ApprovalStatus.PENDING,
        )
        db.add(req)
        db.commit()
        db.refresh(req)
        approval_id = req.id
    finally:
        db.close()

    # Creator cannot approve own report (even if they try)
    self_approve = client.post(
        f"/api/v1/approvals/{approval_id}/approve",
        headers=creator_headers,
        json={"comments": "Self approve"},
    )
    assert self_approve.status_code == 403

    # Reviewer approves successfully
    rev_approve = client.post(
        f"/api/v1/approvals/{approval_id}/approve",
        headers=reviewer_headers,
        json={"comments": "Verified balances"},
    )
    assert rev_approve.status_code == 200
    assert rev_approve.json()["status"] == "APPROVED"
