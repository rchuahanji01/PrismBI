"""Report execution: PENDING/QUEUED -> RUNNING -> VALIDATING -> GENERATING -> AWAITING_APPROVAL | COMPLETED | FAILED."""
import hashlib
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.connectors.manager import execute_read_only_query
from app.core.config import get_settings
from app.models.connection import DatabaseConnection
from app.models.report import (
    ApprovalRequest,
    ApprovalStatus,
    ExecutionStatus,
    ReportDefinition,
    ReportExecution,
    ReportTemplateVersion,
)
from app.reporting.service import generate_report_file
from app.services.delivery_service import deliver_execution_reports
from app.validation.engine import run_validation_rules

logger = logging.getLogger("bankflow.execution")

CLAIMABLE = (ExecutionStatus.PENDING, ExecutionStatus.QUEUED)


class ExecutionFailure(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def file_checksum(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def artifact_is_intact(execution: ReportExecution) -> bool:
    """True if the stored file still matches what was generated (legacy rows have no checksum)."""
    if not execution.file_sha256:
        return True
    try:
        return file_checksum(execution.file_path) == execution.file_sha256
    except OSError:
        return False


def _claim(db: Session, execution_id: int) -> bool:
    """Atomically take ownership, so a redelivered queue message cannot run a job twice."""
    result = db.execute(
        update(ReportExecution)
        .where(ReportExecution.id == execution_id, ReportExecution.status.in_(CLAIMABLE))
        .values(
            status=ExecutionStatus.RUNNING,
            started_at=datetime.now(timezone.utc),
            failure_reason=None,
            failure_code=None,
        )
        .execution_options(synchronize_session=False)
    )
    db.commit()
    db.expire_all()
    return result.rowcount == 1


def run_execution_pipeline(db: Session, execution_id: int) -> ReportExecution:
    """Execute a queued ReportExecution. A job that is not claimable is returned unchanged."""
    execution = db.query(ReportExecution).filter(ReportExecution.id == execution_id).first()
    if not execution:
        raise ValueError(f"Execution {execution_id} not found")
    if not _claim(db, execution_id):
        return execution

    start_ts = time.perf_counter()
    try:
        _produce(db, execution)
    except Exception as exc:
        db.rollback()
        execution.status = ExecutionStatus.FAILED
        execution.failure_reason = str(exc)[:1000]
        execution.failure_code = (
            exc.code if isinstance(exc, ExecutionFailure)
            else "CONNECTION" if isinstance(exc, OperationalError)
            else "ERROR"
        )
    execution.completed_at = datetime.now(timezone.utc)
    execution.duration_seconds = round(time.perf_counter() - start_ts, 3)
    db.commit()

    record_audit_log(
        db,
        action="REPORT_EXECUTION_FAILED" if execution.status == ExecutionStatus.FAILED else "REPORT_EXECUTION_FINISHED",
        resource_type="report_execution",
        resource_id=execution.id,
        details={
            "status": execution.status.value,
            "row_count": execution.row_count,
            "report_version": execution.report_version,
            "failure_code": execution.failure_code,
            "sha256": execution.file_sha256,
        },
    )
    if execution.status == ExecutionStatus.COMPLETED:
        deliver_safely(db, execution)
    db.refresh(execution)
    return execution


def deliver_safely(db: Session, execution: ReportExecution) -> None:
    """Delivery problems are recorded on the delivery log; they never undo a finished report."""
    try:
        deliver_execution_reports(db, execution)
    except Exception:
        db.rollback()
        logger.exception("Delivery failed for execution %s", execution.id)


def _produce(db: Session, execution: ReportExecution) -> None:
    settings = get_settings()
    report = db.query(ReportDefinition).filter(ReportDefinition.id == execution.report_id).first()
    if not report:
        raise ExecutionFailure("NOT_FOUND", "Report definition not found")

    execution.report_version = execution.report_version or report.current_version
    version = (
        db.query(ReportTemplateVersion)
        .filter_by(report_id=report.id, version=execution.report_version)
        .first()
    )
    if not version:
        raise ExecutionFailure("NOT_FOUND", f"Report version {execution.report_version} has no stored snapshot")

    conn = db.query(DatabaseConnection).filter(
        DatabaseConnection.id == (version.connection_id or report.connection_id)
    ).first()
    if not conn:
        raise ExecutionFailure("NOT_FOUND", "Database connection not found")

    parameters = {
        p["name"]: p["default"]
        for p in version.parameters_schema or []
        if p.get("name") and p.get("default") is not None
    }
    parameters.update(execution.parameters or {})

    result = execute_read_only_query(
        conn,
        version.sql_query,
        parameters=parameters,
        max_rows=settings.MAX_EXPORT_ROWS,
        preserve_decimals=True,
    )
    execution.row_count = result.row_count
    db.commit()  # evidence must survive the rollback that follows a failure
    if result.truncated:
        raise ExecutionFailure(
            "TRUNCATED",
            f"Query returned more than {settings.MAX_EXPORT_ROWS} rows. No file was produced, "
            "because a partial report would look complete.",
        )

    execution.status = ExecutionStatus.VALIDATING
    db.commit()
    summary = run_validation_rules(version.validation_rules, result.columns, result.rows)
    execution.validation_results = summary
    db.commit()
    if not summary["passed"]:
        messages = [c["message"] for c in summary["checks"] if not c["passed"]]
        raise ExecutionFailure("VALIDATION", f"Validation failed: {'; '.join(messages)}")

    execution.status = ExecutionStatus.GENERATING
    db.commit()
    path, file_name, size = generate_report_file(
        execution_id=execution.id,
        report_name=report.name,
        output_format=execution.output_format,
        columns=result.columns,
        rows=result.rows,
        template_config=version.template_config,
        parameters=parameters,
    )
    execution.file_path = str(path)
    execution.file_name = file_name
    execution.file_size_bytes = size
    execution.file_sha256 = file_checksum(path)

    if report.requires_approval:
        execution.status = ExecutionStatus.AWAITING_APPROVAL
        if not db.query(ApprovalRequest).filter(ApprovalRequest.execution_id == execution.id).first():
            db.add(
                ApprovalRequest(
                    execution_id=execution.id,
                    report_id=report.id,
                    requested_by_id=execution.triggered_by_id or report.created_by_id,
                    status=ApprovalStatus.PENDING,
                )
            )
    else:
        execution.status = ExecutionStatus.COMPLETED
