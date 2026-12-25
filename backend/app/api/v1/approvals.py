from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.database.session import get_db
from app.models.report import (
    ApprovalRequest,
    ApprovalStatus,
    ExecutionStatus,
    ReportDefinition,
    ReportExecution,
    ReportTemplateVersion,
)
from app.models.user import User, UserRole
from app.security.rbac import get_current_user, require_roles
from app.services.execution_service import artifact_is_intact, deliver_safely

router = APIRouter(prefix="/approvals", tags=["Approvals"])


class ApprovalDecisionRequest(BaseModel):
    comments: str | None = None


class ApprovalResponse(BaseModel):
    id: int
    execution_id: int
    report_id: int
    report_name: str | None = None
    requested_by_id: int | None
    reviewed_by_id: int | None
    status: ApprovalStatus
    comments: str | None
    reviewed_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


@router.get("", response_model=list[ApprovalResponse])
def list_approvals(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ApprovalResponse]:
    query = db.query(ApprovalRequest, ReportDefinition.name).join(
        ReportDefinition, ApprovalRequest.report_id == ReportDefinition.id
    )
    if current_user.role not in (UserRole.ADMIN, UserRole.REPORT_REVIEWER):
        query = query.filter(ApprovalRequest.requested_by_id == current_user.id)
    out: list[ApprovalResponse] = []
    for req, r_name in query.order_by(ApprovalRequest.created_at.desc()).all():
        item = ApprovalResponse.model_validate(req)
        item.report_name = r_name
        out.append(item)
    return out


def _decide(
    db: Session, approval_id: int, decision: ApprovalStatus, comments: str | None, user: User, request: Request
) -> ApprovalResponse:
    req = db.query(ApprovalRequest).filter(ApprovalRequest.id == approval_id).first()
    if not req:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Approval request not found")
    if req.status != ApprovalStatus.PENDING:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Approval request already resolved")

    execution = db.query(ReportExecution).filter(ReportExecution.id == req.execution_id).first()
    report = db.query(ReportDefinition).filter(ReportDefinition.id == req.report_id).first()
    if not execution or execution.status != ExecutionStatus.AWAITING_APPROVAL:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Execution is not awaiting approval")

    # Maker-Checker: the requester, the report owner and the author of this version are all makers.
    version = db.query(ReportTemplateVersion).filter_by(
        report_id=req.report_id, version=execution.report_version
    ).first()
    makers = {req.requested_by_id, report.created_by_id if report else None, version.created_by_id if version else None}
    if user.id in makers:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Maker-Checker violation: you created, changed or requested this report",
        )
    if decision == ApprovalStatus.APPROVED and not artifact_is_intact(execution):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="File does not match its recorded checksum")

    claimed = db.execute(
        update(ApprovalRequest)
        .where(ApprovalRequest.id == approval_id, ApprovalRequest.status == ApprovalStatus.PENDING)
        .values(status=decision, reviewed_by_id=user.id, comments=comments, reviewed_at=datetime.now(timezone.utc))
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Another reviewer just resolved this request")

    if decision == ApprovalStatus.APPROVED:
        execution.status = ExecutionStatus.COMPLETED
    else:
        execution.status = ExecutionStatus.FAILED
        execution.failure_code = "REJECTED"
        execution.failure_reason = f"Rejected by reviewer: {comments}"

    # The decision and its audit entry commit together.
    record_audit_log(
        db,
        action=f"APPROVAL_{decision.value}",
        resource_type="approval_request",
        resource_id=req.id,
        user=user,
        details={
            "execution_id": req.execution_id, "report_version": execution.report_version,
            "sha256": execution.file_sha256, "comments": comments,
        },
        ip_address=request.client.host if request.client else None,
    )
    if decision == ApprovalStatus.APPROVED:
        deliver_safely(db, execution)
    db.refresh(req)
    return ApprovalResponse.model_validate(req)


@router.post("/{approval_id}/approve", response_model=ApprovalResponse)
def approve_report(
    approval_id: int,
    payload: ApprovalDecisionRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_REVIEWER)),
) -> ApprovalResponse:
    return _decide(db, approval_id, ApprovalStatus.APPROVED, payload.comments, current_user, request)


@router.post("/{approval_id}/reject", response_model=ApprovalResponse)
def reject_report(
    approval_id: int,
    payload: ApprovalDecisionRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_REVIEWER)),
) -> ApprovalResponse:
    reason = (payload.comments or "").strip()
    if not reason:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A rejection reason is required")
    return _decide(db, approval_id, ApprovalStatus.REJECTED, reason, current_user, request)
