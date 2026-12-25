import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.connectors.manager import execute_read_only_query
from app.database.session import get_db
from app.models.connection import DatabaseConnection
from app.models.report import ReportDefinition, ReportShare, SharePermission
from app.models.user import User, UserRole
from app.schemas.report import (
    NumericColumnStats,
    ReportDefinitionResponse,
    ReportRunViewRequest,
    ReportRunViewResponse,
    ReportShareCreate,
    ReportShareResponse,
)
from app.security.access import EDIT, require_report
from app.security.rbac import get_current_user, require_roles

router = APIRouter(prefix="/reports", tags=["Report Sharing"])


@router.get("/shared-with-me", response_model=list[ReportDefinitionResponse])
def list_shared_with_me(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ReportDefinition]:
    now = datetime.now(timezone.utc)
    shares = (
        db.query(ReportShare)
        .filter(
            or_(
                ReportShare.shared_with_user_id == current_user.id,
                ReportShare.shared_with_role == current_user.role.value,
            )
        )
        .all()
    )
    valid_report_ids = {
        s.report_id
        for s in shares
        if s.expires_at is None or s.expires_at.replace(tzinfo=timezone.utc) > now
    }
    if not valid_report_ids:
        return []
    return db.query(ReportDefinition).filter(ReportDefinition.id.in_(valid_report_ids)).all()


@router.get("/{report_id}/shares", response_model=list[ReportShareResponse])
def list_report_shares(
    report_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ReportShareResponse]:
    require_report(db, current_user, report_id, EDIT)
    shares = db.query(ReportShare).filter(ReportShare.report_id == report_id).order_by(ReportShare.id.desc()).all()
    user_ids = [s.shared_with_user_id for s in shares if s.shared_with_user_id]
    users_map = (
        {u.id: u.username for u in db.query(User).filter(User.id.in_(user_ids)).all()} if user_ids else {}
    )
    out: list[ReportShareResponse] = []
    for s in shares:
        item = ReportShareResponse.model_validate(s)
        item.shared_with_username = users_map.get(s.shared_with_user_id) if s.shared_with_user_id else None
        out.append(item)
    return out


@router.post("/{report_id}/shares", response_model=ReportShareResponse, status_code=status.HTTP_201_CREATED)
def create_report_share(
    report_id: int,
    payload: ReportShareCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_CREATOR, UserRole.REPORT_REVIEWER)),
) -> ReportShareResponse:
    require_report(db, current_user, report_id, EDIT)

    if payload.permission not in {p.value for p in SharePermission}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown permission")
    if payload.shared_with_role and payload.shared_with_role not in {r.value for r in UserRole}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown role")
    if payload.generate_link and (payload.permission != "VIEW" or not payload.expires_hours):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Share links are view-only and must have an expiry"
        )

    if not payload.shared_with_user_id and not payload.shared_with_role and not payload.generate_link:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Specify a user, a role, or generate_link=true",
        )

    perm = SharePermission(payload.permission)
    token = secrets.token_urlsafe(24) if payload.generate_link else None
    expires_at = (
        datetime.now(timezone.utc) + timedelta(hours=payload.expires_hours) if payload.expires_hours else None
    )

    share = ReportShare(
        report_id=report_id,
        shared_with_user_id=payload.shared_with_user_id,
        shared_with_role=payload.shared_with_role,
        permission=perm,
        share_token=token,
        expires_at=expires_at,
        created_by_id=current_user.id,
    )
    db.add(share)
    db.commit()
    db.refresh(share)

    record_audit_log(
        db,
        action="REPORT_SHARED",
        resource_type="report_definition",
        resource_id=report_id,
        user=current_user,
        details={
            "shared_with_user_id": payload.shared_with_user_id,
            "shared_with_role": payload.shared_with_role,
            "has_link": bool(token),
            "permission": perm.value,
        },
        ip_address=request.client.host if request.client else None,
    )
    return ReportShareResponse.model_validate(share)


@router.delete("/{report_id}/shares/{share_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_report_share(
    report_id: int,
    share_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_CREATOR)),
) -> None:
    require_report(db, current_user, report_id, EDIT)
    share = (
        db.query(ReportShare).filter(ReportShare.id == share_id, ReportShare.report_id == report_id).first()
    )
    if not share:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Share not found")
    db.delete(share)
    db.commit()
    record_audit_log(
        db,
        action="REPORT_SHARE_REVOKED",
        resource_type="report_definition",
        resource_id=report_id,
        user=current_user,
        details={"share_id": share_id},
        ip_address=request.client.host if request.client else None,
    )


@router.post("/shared/{share_token}/run-view", response_model=ReportRunViewResponse)
def run_shared_token_view(
    share_token: str,
    payload: ReportRunViewRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ReportRunViewResponse:
    share = db.query(ReportShare).filter(ReportShare.share_token == share_token).first()
    if not share:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invalid or revoked share link")
    if share.expires_at and share.expires_at.replace(tzinfo=timezone.utc) <= datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Share link has expired")

    report = db.query(ReportDefinition).filter(ReportDefinition.id == share.report_id).first()
    if not report:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")
    conn = db.query(DatabaseConnection).filter(DatabaseConnection.id == report.connection_id).first()
    if not conn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Database connection not found")

    record_audit_log(
        db, action="SHARE_LINK_VIEWED", resource_type="report_definition", resource_id=report.id,
        user=current_user, details={"share_id": share.id},
    )

    effective_params = {}
    for p in report.parameters_schema or []:
        if p.get("name") and p.get("default") is not None:
            effective_params[p["name"]] = p["default"]
    effective_params.update(payload.parameters or {})

    result = execute_read_only_query(conn, report.sql_query, parameters=effective_params, max_rows=payload.limit)
    numeric_summary = {}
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

    return ReportRunViewResponse(
        report=ReportDefinitionResponse.model_validate(report),
        columns=result.columns,
        rows=result.rows,
        row_count=result.row_count,
        truncated=result.truncated,
        execution_ms=result.execution_ms,
        numeric_summary=numeric_summary,
    )
