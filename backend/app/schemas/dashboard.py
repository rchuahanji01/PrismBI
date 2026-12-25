from datetime import datetime

from pydantic import BaseModel


class RecentExecutionItem(BaseModel):
    id: int
    report_id: int
    report_name: str
    status: str
    output_format: str
    row_count: int | None
    duration_seconds: float | None
    created_at: datetime


class StatusCountItem(BaseModel):
    status: str
    count: int


class DailyTrendItem(BaseModel):
    date: str
    completed: int
    failed: int


class DashboardSummaryResponse(BaseModel):
    total_reports: int
    executed_today: int
    successful_executions: int
    failed_executions: int
    pending_approvals: int
    scheduled_reports: int
    status_breakdown: list[StatusCountItem]
    daily_trend: list[DailyTrendItem]
    recent_executions: list[RecentExecutionItem]
