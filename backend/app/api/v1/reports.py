from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.connectors.manager import execute_read_only_query
from app.database.session import get_db
from app.models.connection import DatabaseConnection
from app.models.report import (
    ApprovalRequest,
    ApprovalStatus,
    ExecutionStatus,
    ReportDefinition,
    ReportExecution,
    ReportTemplateVersion,
)
from app.models.user import User, UserRole
from app.schemas.report import (
    NumericColumnStats,
    QueryPreviewRequest,
    QueryPreviewResponse,
    ReportDefinitionCreate,
    ReportDefinitionResponse,
    ReportDefinitionUpdate,
    ReportRunViewRequest,
    ReportRunViewResponse,
    ReportVersionResponse,
)
from app.security.access import EDIT, accessible_report_ids, require_report
from app.security.rbac import get_current_user, require_roles
from app.security.sql_policy import SQLPolicyViolation, extract_sql_parameters, validate_read_only_sql
from app.services.versioning import snapshot_of

router = APIRouter(prefix="/reports", tags=["Reports"])


def _supersede_pending_approvals(db: Session, report: ReportDefinition) -> int:
    """A change to the report invalidates approvals still waiting on an earlier version."""
    pending = db.query(ApprovalRequest).filter(
        ApprovalRequest.report_id == report.id, ApprovalRequest.status == ApprovalStatus.PENDING
    ).all()
    reason = f"Superseded: report changed to version {report.current_version} before approval"
    for request in pending:
        request.status = ApprovalStatus.REJECTED
        request.comments = reason
        request.reviewed_at = datetime.now(timezone.utc)
        execution = db.query(ReportExecution).filter(ReportExecution.id == request.execution_id).first()
        if execution:
            execution.status = ExecutionStatus.FAILED
            execution.failure_code = "REJECTED"
            execution.failure_reason = reason
    return len(pending)


@router.post("/preview", response_model=QueryPreviewResponse)
def preview_sql_query(
    payload: QueryPreviewRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_CREATOR)),
) -> QueryPreviewResponse:
    conn = db.query(DatabaseConnection).filter(DatabaseConnection.id == payload.connection_id).first()
    if not conn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Database connection not found")

    try:
        clean_sql = validate_read_only_sql(payload.sql_query, conn.db_type)
        detected_params = extract_sql_parameters(clean_sql)
    except SQLPolicyViolation as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    try:
        result = execute_read_only_query(
            conn,
            clean_sql,
            parameters=payload.parameters,
            max_rows=payload.limit,
        )
    except SQLPolicyViolation as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Query execution error: {str(exc)[:300]}",
        ) from exc

    record_audit_log(
        db,
        action="SQL_PREVIEW_EXECUTED",
        resource_type="database_connection",
        resource_id=conn.id,
        user=current_user,
        details={"row_count": result.row_count, "execution_ms": result.execution_ms},
        ip_address=request.client.host if request.client else None,
    )

    return QueryPreviewResponse(
        columns=result.columns,
        rows=result.rows,
        row_count=result.row_count,
        truncated=result.truncated,
        execution_ms=result.execution_ms,
        detected_parameters=detected_params,
    )


@router.get("", response_model=list[ReportDefinitionResponse])
def list_reports(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ReportDefinition]:
    query = db.query(ReportDefinition)
    ids = accessible_report_ids(db, current_user)
    if ids is not None:
        query = query.filter(ReportDefinition.id.in_(ids))
    return query.order_by(ReportDefinition.id.desc()).all()


@router.get("/{report_id}", response_model=ReportDefinitionResponse)
def get_report(
    report_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ReportDefinition:
    return require_report(db, current_user, report_id)


@router.get("/{report_id}/versions", response_model=list[ReportVersionResponse])
def list_report_versions(
    report_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ReportTemplateVersion]:
    require_report(db, current_user, report_id)
    return (
        db.query(ReportTemplateVersion)
        .filter(ReportTemplateVersion.report_id == report_id)
        .order_by(ReportTemplateVersion.version.desc())
        .all()
    )


@router.post("", response_model=ReportDefinitionResponse, status_code=status.HTTP_201_CREATED)
def create_report(
    payload: ReportDefinitionCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_CREATOR)),
) -> ReportDefinition:
    if db.query(ReportDefinition).filter(ReportDefinition.name == payload.name).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Report name already exists")
    conn = db.query(DatabaseConnection).filter(DatabaseConnection.id == payload.connection_id).first()
    if not conn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Database connection not found")

    try:
        clean_sql = validate_read_only_sql(payload.sql_query, conn.db_type)
    except SQLPolicyViolation as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    report = ReportDefinition(
        name=payload.name,
        description=payload.description,
        connection_id=payload.connection_id,
        sql_query=clean_sql,
        parameters_schema=payload.parameters_schema,
        default_format=payload.default_format,
        template_config=payload.template_config,
        validation_rules=payload.validation_rules,
        requires_approval=payload.requires_approval,
        current_version=1,
        created_by_id=current_user.id,
    )
    db.add(report)
    db.flush()

    db.add(snapshot_of(report, current_user.id))
    db.commit()
    db.refresh(report)

    record_audit_log(
        db,
        action="REPORT_CREATED",
        resource_type="report_definition",
        resource_id=report.id,
        user=current_user,
        details={"name": report.name, "version": 1},
        ip_address=request.client.host if request.client else None,
    )
    return report


@router.patch("/{report_id}", response_model=ReportDefinitionResponse)
def update_report(
    report_id: int,
    payload: ReportDefinitionUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_CREATOR)),
) -> ReportDefinition:
    report = require_report(db, current_user, report_id, EDIT)

    if payload.requires_approval is False and report.requires_approval and current_user.role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Only an administrator may remove the approval requirement"
        )
    conn = db.query(DatabaseConnection).filter(
        DatabaseConnection.id == (payload.connection_id or report.connection_id)
    ).first()
    if not conn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Database connection not found")

    if payload.sql_query is not None or payload.connection_id is not None:
        try:
            report.sql_query = validate_read_only_sql(payload.sql_query or report.sql_query, conn.db_type)
        except SQLPolicyViolation as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if payload.name is not None:
        report.name = payload.name
    if payload.description is not None:
        report.description = payload.description
    if payload.connection_id is not None:
        report.connection_id = payload.connection_id
    if payload.parameters_schema is not None:
        report.parameters_schema = payload.parameters_schema
    if payload.default_format is not None:
        report.default_format = payload.default_format
    if payload.template_config is not None:
        report.template_config = payload.template_config
    if payload.validation_rules is not None:
        report.validation_rules = payload.validation_rules
    if payload.requires_approval is not None:
        report.requires_approval = payload.requires_approval
    if payload.is_active is not None:
        report.is_active = payload.is_active

    report.current_version += 1
    db.add(snapshot_of(report, current_user.id))
    superseded = _supersede_pending_approvals(db, report)
    db.commit()
    db.refresh(report)

    record_audit_log(
        db,
        action="REPORT_UPDATED",
        resource_type="report_definition",
        resource_id=report.id,
        user=current_user,
        details={"name": report.name, "version": report.current_version, "approvals_superseded": superseded},
        ip_address=request.client.host if request.client else None,
    )
    return report


@router.post("/{report_id}/run-view", response_model=ReportRunViewResponse)
def run_report_dashboard_view(
    report_id: int,
    payload: ReportRunViewRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ReportRunViewResponse:
    """Execute a saved report dynamically with parameters and return data + numeric KPIs for its dashboard view."""
    report = require_report(db, current_user, report_id)

    conn = db.query(DatabaseConnection).filter(DatabaseConnection.id == report.connection_id).first()
    if not conn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Database connection not found")

    # Merge schema defaults with provided parameters
    effective_params: dict = {}
    for p in report.parameters_schema or []:
        if p.get("name") and p.get("default") is not None:
            effective_params[p["name"]] = p["default"]
    effective_params.update(payload.parameters or {})

    try:
        result = execute_read_only_query(
            conn,
            report.sql_query,
            parameters=effective_params,
            max_rows=payload.limit,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Report view execution error: {str(exc)[:300]}",
        ) from exc

    numeric_summary: dict[str, NumericColumnStats] = {}
    for col in result.columns:
        cname = col["name"]
        vals = [float(r[cname]) for r in result.rows if isinstance(r.get(cname), (int, float))]
        if vals:
            numeric_summary[cname] = NumericColumnStats(
                sum=round(sum(vals), 2),
                avg=round(sum(vals) / len(vals), 2),
                min=round(min(vals), 2),
                max=round(max(vals), 2),
            )

    record_audit_log(
        db,
        action="REPORT_VIEW_EXECUTED",
        resource_type="report_definition",
        resource_id=report.id,
        user=current_user,
        details={"row_count": result.row_count, "execution_ms": result.execution_ms},
        ip_address=request.client.host if request.client else None,
    )

    return ReportRunViewResponse(
        report=ReportDefinitionResponse.model_validate(report),
        columns=result.columns,
        rows=result.rows,
        row_count=result.row_count,
        truncated=result.truncated,
        execution_ms=result.execution_ms,
        numeric_summary=numeric_summary,
    )
