import logging
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, update
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.database.session import get_db
from app.models.report import ApprovalRequest, ExecutionStatus, OutputFormat, ReportDefinition, ReportExecution
from app.models.user import User, UserRole
from app.reporting.service import safe_resolve_report_path
from app.security.access import EXECUTE, accessible_report_ids, has_report_access, require_report
from app.security.rbac import get_current_user, require_roles
from app.services.execution_service import artifact_is_intact, run_execution_pipeline
from app.workers.celery_app import execute_report_task

logger = logging.getLogger("bankflow.api")
router = APIRouter(prefix="/executions", tags=["Executions"])


class ExecutionCreateRequest(BaseModel):
    report_id: int
    output_format: OutputFormat | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)
    run_async: bool = True
    idempotency_key: str | None = None


class ExecutionResponse(BaseModel):
    id: int
    report_id: int
    report_name: str | None = None
    schedule_id: int | None
    triggered_by_id: int | None
    status: ExecutionStatus
    output_format: OutputFormat
    parameters: dict[str, Any] | None
    row_count: int | None
    file_name: str | None
    file_size_bytes: int | None
    duration_seconds: float | None
    retry_count: int
    failure_reason: str | None
    failure_code: str | None = None
    report_version: int | None = None
    file_sha256: str | None = None
    validation_results: dict[str, Any] | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


def _is_checker(user: User) -> bool:
    return user.role in (UserRole.ADMIN, UserRole.REPORT_REVIEWER)


def _respond(execution: ReportExecution, report_name: str | None) -> ExecutionResponse:
    res = ExecutionResponse.model_validate(execution)
    res.report_name = report_name
    return res


def _dispatch(db: Session, execution: ReportExecution) -> None:
    try:
        execution.celery_task_id = execute_report_task.delay(execution.id).id
        db.commit()
    except Exception:
        # Stays QUEUED with no task id; the scheduler queues it once the broker is back.
        logger.exception("Could not queue execution %s", execution.id)
        db.rollback()
    db.refresh(execution)


@router.get("", response_model=list[ExecutionResponse])
def list_executions(
    limit: int = Query(default=50, ge=1, le=200),
    report_id: int | None = None,
    status_filter: ExecutionStatus | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ExecutionResponse]:
    query = db.query(ReportExecution, ReportDefinition.name).join(
        ReportDefinition, ReportExecution.report_id == ReportDefinition.id
    )
    ids = accessible_report_ids(db, current_user)
    if ids is not None:
        visible = ReportExecution.report_id.in_(ids)
        if _is_checker(current_user):
            visible = or_(visible, ReportExecution.id.in_(db.query(ApprovalRequest.execution_id)))
        query = query.filter(visible)
    if report_id is not None:
        query = query.filter(ReportExecution.report_id == report_id)
    if status_filter is not None:
        query = query.filter(ReportExecution.status == status_filter)
    rows = query.order_by(ReportExecution.created_at.desc()).limit(limit).all()
    return [_respond(ex, name) for ex, name in rows]


@router.post("", response_model=ExecutionResponse, status_code=status.HTTP_201_CREATED)
def trigger_execution(
    payload: ExecutionCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_CREATOR, UserRole.REPORT_EXECUTOR)),
) -> ExecutionResponse:
    report = require_report(db, current_user, payload.report_id, EXECUTE)
    if not report.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Report is inactive")

    if payload.idempotency_key:
        existing = db.query(ReportExecution).filter(
            ReportExecution.idempotency_key == payload.idempotency_key
        ).first()
        if existing:
            if existing.report_id != report.id or existing.triggered_by_id != current_user.id:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Idempotency key already used")
            return _respond(existing, report.name)

    execution = ReportExecution(
        report_id=report.id,
        report_version=report.current_version,
        triggered_by_id=current_user.id,
        idempotency_key=payload.idempotency_key,
        status=ExecutionStatus.QUEUED if payload.run_async else ExecutionStatus.PENDING,
        output_format=payload.output_format or report.default_format,
        parameters=payload.parameters,
    )
    db.add(execution)
    db.commit()
    db.refresh(execution)

    record_audit_log(
        db,
        action="REPORT_EXECUTION_TRIGGERED",
        resource_type="report_execution",
        resource_id=execution.id,
        user=current_user,
        details={"report_id": report.id, "format": execution.output_format.value, "async": payload.run_async},
        ip_address=request.client.host if request.client else None,
    )

    if payload.run_async:
        _dispatch(db, execution)
    else:
        execution = run_execution_pipeline(db, execution.id)
    return _respond(execution, report.name)


@router.post("/{execution_id}/retry", response_model=ExecutionResponse)
def retry_execution(
    execution_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_EXECUTOR)),
) -> ExecutionResponse:
    execution = db.query(ReportExecution).filter(ReportExecution.id == execution_id).first()
    if not execution:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Execution not found")
    report = require_report(db, current_user, execution.report_id, EXECUTE)
    if execution.failure_code == "REJECTED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A rejected execution cannot be retried. Run the report again.",
        )
    # Conditional update: two simultaneous retries must not queue the job twice.
    claimed = db.execute(
        update(ReportExecution)
        .where(ReportExecution.id == execution_id, ReportExecution.status == ExecutionStatus.FAILED)
        .values(
            status=ExecutionStatus.QUEUED, retry_count=ReportExecution.retry_count + 1,
            failure_reason=None, failure_code=None, celery_task_id=None,
        )
        .execution_options(synchronize_session=False)
    )
    db.commit()
    if claimed.rowcount != 1:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only FAILED executions can be retried")
    db.refresh(execution)
    record_audit_log(
        db,
        action="REPORT_EXECUTION_RETRIED",
        resource_type="report_execution",
        resource_id=execution.id,
        user=current_user,
        ip_address=request.client.host if request.client else None,
    )
    _dispatch(db, execution)
    return _respond(execution, report.name)


@router.get("/{execution_id}/download")
def download_execution_report(
    execution_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FileResponse:
    execution = db.query(ReportExecution).filter(ReportExecution.id == execution_id).first()
    reviewed = bool(execution) and db.query(ApprovalRequest.id).filter(
        ApprovalRequest.execution_id == execution_id, ApprovalRequest.reviewed_by_id == current_user.id
    ).first() is not None
    allowed = bool(execution) and (
        reviewed
        or has_report_access(db, current_user, execution.report_id)
        or (execution.status == ExecutionStatus.AWAITING_APPROVAL and _is_checker(current_user))
    )
    if not execution or not allowed or not execution.file_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report file not available")

    if execution.status == ExecutionStatus.AWAITING_APPROVAL:
        if not _is_checker(current_user):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This report is awaiting approval")
    elif execution.status != ExecutionStatus.COMPLETED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot download report in status {execution.status.value}",
        )

    try:
        resolved = safe_resolve_report_path(execution.file_path)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid report file path") from exc
    if not resolved.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Generated file missing on storage")
    if not artifact_is_intact(execution):
        record_audit_log(
            db, action="REPORT_INTEGRITY_FAILED", resource_type="report_execution",
            resource_id=execution.id, user=current_user,
        )
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="File does not match its recorded checksum")

    record_audit_log(
        db,
        action="REPORT_DOWNLOADED",
        resource_type="report_execution",
        resource_id=execution.id,
        user=current_user,
        details={"file_name": execution.file_name},
        ip_address=request.client.host if request.client else None,
    )
    return FileResponse(
        path=str(resolved),
        filename=execution.file_name or resolved.name,
        media_type="application/octet-stream",
    )
