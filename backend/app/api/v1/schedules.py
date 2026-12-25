from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.database.session import get_db
from app.models.report import OutputFormat, ReportDefinition, ReportSchedule, ScheduleFrequency
from app.models.user import User, UserRole
from app.scheduling.runner import _compute_next_run
from app.security.access import EXECUTE, accessible_report_ids, require_owner, require_report
from app.security.rbac import get_current_user, require_roles

router = APIRouter(prefix="/schedules", tags=["Schedules"])


class ScheduleCreate(BaseModel):
    report_id: int
    name: str = Field(..., min_length=2, max_length=160)
    frequency: ScheduleFrequency
    cron_expression: str | None = None
    execution_time: str = Field(default="08:00", pattern=r"^\d{2}:\d{2}$")
    day_of_week: str | None = None
    day_of_month: int | None = Field(default=None, ge=1, le=28)
    timezone: str = "UTC"
    start_date: datetime | None = None
    end_date: datetime | None = None
    output_format: OutputFormat = OutputFormat.EXCEL
    parameters: dict[str, Any] = Field(default_factory=dict)
    is_enabled: bool = True


class ScheduleToggle(BaseModel):
    is_enabled: bool


class ScheduleResponse(BaseModel):
    id: int
    report_id: int
    report_name: str | None = None
    name: str
    frequency: ScheduleFrequency
    cron_expression: str | None
    execution_time: str
    day_of_week: str | None
    day_of_month: int | None
    timezone: str
    start_date: datetime | None
    end_date: datetime | None
    output_format: OutputFormat
    parameters: dict[str, Any] | None
    is_enabled: bool
    last_run_at: datetime | None
    next_run_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


@router.get("", response_model=list[ScheduleResponse])
def list_schedules(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ScheduleResponse]:
    query = db.query(ReportSchedule, ReportDefinition.name).join(
        ReportDefinition, ReportSchedule.report_id == ReportDefinition.id
    )
    ids = accessible_report_ids(db, current_user)
    if ids is not None:
        query = query.filter(ReportSchedule.report_id.in_(ids))
    rows = query.order_by(ReportSchedule.id.desc()).all()
    out: list[ScheduleResponse] = []
    for sched, r_name in rows:
        item = ScheduleResponse.model_validate(sched)
        item.report_name = r_name
        out.append(item)
    return out


@router.post("", response_model=ScheduleResponse, status_code=status.HTTP_201_CREATED)
def create_schedule(
    payload: ScheduleCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_CREATOR)),
) -> ScheduleResponse:
    report = require_report(db, current_user, payload.report_id, EXECUTE)

    sched = ReportSchedule(
        report_id=payload.report_id,
        name=payload.name,
        frequency=payload.frequency,
        cron_expression=payload.cron_expression,
        execution_time=payload.execution_time,
        day_of_week=payload.day_of_week,
        day_of_month=payload.day_of_month,
        timezone=payload.timezone,
        start_date=payload.start_date,
        end_date=payload.end_date,
        output_format=payload.output_format,
        parameters=payload.parameters,
        is_enabled=payload.is_enabled,
        created_by_id=current_user.id,
    )
    try:
        sched.next_run_at = _compute_next_run(sched, datetime.now(timezone.utc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    db.add(sched)
    db.commit()
    db.refresh(sched)

    record_audit_log(
        db,
        action="SCHEDULE_CREATED",
        resource_type="report_schedule",
        resource_id=sched.id,
        user=current_user,
        details={"name": sched.name, "frequency": sched.frequency.value},
        ip_address=request.client.host if request.client else None,
    )

    res = ScheduleResponse.model_validate(sched)
    res.report_name = report.name
    return res


@router.patch("/{schedule_id}/toggle", response_model=ScheduleResponse)
def toggle_schedule(
    schedule_id: int,
    payload: ScheduleToggle,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_CREATOR)),
) -> ScheduleResponse:
    sched = db.query(ReportSchedule).filter(ReportSchedule.id == schedule_id).first()
    if not sched:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found")
    require_owner(current_user, sched.created_by_id)
    if payload.is_enabled and not sched.is_enabled:
        # Resuming must not immediately fire the run that was missed while paused.
        sched.next_run_at = _compute_next_run(sched, datetime.now(timezone.utc))
    sched.is_enabled = payload.is_enabled
    db.commit()
    db.refresh(sched)

    record_audit_log(
        db,
        action="SCHEDULE_TOGGLED",
        resource_type="report_schedule",
        resource_id=sched.id,
        user=current_user,
        details={"is_enabled": sched.is_enabled},
        ip_address=request.client.host if request.client else None,
    )
    return ScheduleResponse.model_validate(sched)


@router.delete("/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_schedule(
    schedule_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_CREATOR)),
) -> None:
    sched = db.query(ReportSchedule).filter(ReportSchedule.id == schedule_id).first()
    if not sched:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found")
    require_owner(current_user, sched.created_by_id)
    db.delete(sched)
    db.commit()

    record_audit_log(
        db,
        action="SCHEDULE_DELETED",
        resource_type="report_schedule",
        resource_id=schedule_id,
        user=current_user,
        ip_address=request.client.host if request.client else None,
    )
