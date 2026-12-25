from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.report import (
    ApprovalRequest,
    ApprovalStatus,
    ExecutionStatus,
    ReportDefinition,
    ReportExecution,
    ReportSchedule,
)
from app.models.user import User
from app.schemas.dashboard import (
    DailyTrendItem,
    DashboardSummaryResponse,
    RecentExecutionItem,
    StatusCountItem,
)
from app.security.access import accessible_report_ids
from app.security.rbac import get_current_user

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/summary", response_model=DashboardSummaryResponse)
def get_dashboard_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DashboardSummaryResponse:
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    ids = accessible_report_ids(db, current_user)

    def scoped(query, column):
        return query if ids is None else query.filter(column.in_(ids))

    total_reports = scoped(db.query(func.count(ReportDefinition.id)), ReportDefinition.id).filter(ReportDefinition.is_active.is_(True)).scalar() or 0
    executed_today = (
        scoped(db.query(func.count(ReportExecution.id)), ReportExecution.report_id).filter(ReportExecution.created_at >= today_start).scalar() or 0
    )
    successful_executions = (
        scoped(db.query(func.count(ReportExecution.id)), ReportExecution.report_id)
        .filter(ReportExecution.status == ExecutionStatus.COMPLETED)
        .scalar()
        or 0
    )
    failed_executions = (
        scoped(db.query(func.count(ReportExecution.id)), ReportExecution.report_id).filter(ReportExecution.status == ExecutionStatus.FAILED).scalar() or 0
    )
    pending_approvals = (
        scoped(db.query(func.count(ApprovalRequest.id)), ApprovalRequest.report_id).filter(ApprovalRequest.status == ApprovalStatus.PENDING).scalar() or 0
    )
    scheduled_reports = (
        scoped(db.query(func.count(ReportSchedule.id)), ReportSchedule.report_id).filter(ReportSchedule.is_enabled.is_(True)).scalar() or 0
    )

    status_rows = (
        scoped(db.query(ReportExecution.status, func.count(ReportExecution.id)), ReportExecution.report_id)
        .group_by(ReportExecution.status)
        .all()
    )
    status_breakdown = [
        StatusCountItem(status=row[0].value if hasattr(row[0], "value") else str(row[0]), count=row[1])
        for row in status_rows
    ]

    # Last 7 days trend
    seven_days_ago = today_start - timedelta(days=6)
    recent_window_execs = (
        scoped(db.query(ReportExecution.created_at, ReportExecution.status), ReportExecution.report_id)
        .filter(ReportExecution.created_at >= seven_days_ago)
        .all()
    )
    trend_map: dict[str, dict[str, int]] = {}
    for offset in range(7):
        day_str = (seven_days_ago + timedelta(days=offset)).strftime("%Y-%m-%d")
        trend_map[day_str] = {"completed": 0, "failed": 0}

    for created_at, exec_status in recent_window_execs:
        day_str = created_at.strftime("%Y-%m-%d")
        if day_str in trend_map:
            if exec_status == ExecutionStatus.COMPLETED:
                trend_map[day_str]["completed"] += 1
            elif exec_status == ExecutionStatus.FAILED:
                trend_map[day_str]["failed"] += 1

    daily_trend = [
        DailyTrendItem(date=day, completed=counts["completed"], failed=counts["failed"])
        for day, counts in trend_map.items()
    ]

    recent_rows = (
        scoped(db.query(ReportExecution, ReportDefinition.name), ReportExecution.report_id)
        .join(ReportDefinition, ReportExecution.report_id == ReportDefinition.id)
        .order_by(ReportExecution.created_at.desc())
        .limit(10)
        .all()
    )
    recent_executions = [
        RecentExecutionItem(
            id=ex.id,
            report_id=ex.report_id,
            report_name=r_name,
            status=ex.status.value,
            output_format=ex.output_format.value,
            row_count=ex.row_count,
            duration_seconds=ex.duration_seconds,
            created_at=ex.created_at,
        )
        for ex, r_name in recent_rows
    ]

    return DashboardSummaryResponse(
        total_reports=total_reports,
        executed_today=executed_today,
        successful_executions=successful_executions,
        failed_executions=failed_executions,
        pending_approvals=pending_approvals,
        scheduled_reports=scheduled_reports,
        status_breakdown=status_breakdown,
        daily_trend=daily_trend,
        recent_executions=recent_executions,
    )
