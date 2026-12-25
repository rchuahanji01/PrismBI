"""Object-level authorization. Every route that touches report data goes through here.

Deny by default: a user sees a report only as administrator, as its owner, or through
an unexpired share addressed to them or their role.
"""
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.report import ReportDefinition, ReportShare, SharePermission
from app.models.user import User, UserRole

VIEW, EXECUTE, EDIT = 1, 2, 3
_LEVELS = {SharePermission.VIEW: VIEW, SharePermission.EXECUTE: EXECUTE, SharePermission.EDIT: EDIT}
_ROLE_CEILING = {
    UserRole.ADMIN: EDIT,
    UserRole.REPORT_CREATOR: EDIT,
    UserRole.REPORT_EXECUTOR: EXECUTE,
    UserRole.REPORT_REVIEWER: VIEW,
    UserRole.REPORT_VIEWER: VIEW,
}


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def report_levels(db: Session, user: User) -> dict[int, int]:
    """Map of report id to access level for a non-admin user."""
    ceiling = _ROLE_CEILING[user.role]
    levels = {
        rid: ceiling
        for (rid,) in db.query(ReportDefinition.id).filter(ReportDefinition.created_by_id == user.id)
    }
    shares = db.query(ReportShare).filter(
        # Link shares carry no addressee and grant access only through the token route.
        or_(ReportShare.shared_with_user_id == user.id, ReportShare.shared_with_role == user.role.value)
    )
    now = datetime.now(timezone.utc)
    for share in shares:
        if share.expires_at and _aware(share.expires_at) <= now:
            continue
        level = min(_LEVELS[share.permission], ceiling)
        levels[share.report_id] = max(level, levels.get(share.report_id, 0))
    return levels


def accessible_report_ids(db: Session, user: User, level: int = VIEW) -> set[int] | None:
    """Ids the user may access at `level`; None means unrestricted."""
    if user.role == UserRole.ADMIN:
        return None
    return {rid for rid, have in report_levels(db, user).items() if have >= level}


def has_report_access(db: Session, user: User, report_id: int, level: int = VIEW) -> bool:
    ids = accessible_report_ids(db, user, level)
    return ids is None or report_id in ids


def require_report(db: Session, user: User, report_id: int, level: int = VIEW) -> ReportDefinition:
    report = db.query(ReportDefinition).filter(ReportDefinition.id == report_id).first()
    if not report or not has_report_access(db, user, report_id, VIEW):
        # Same answer for "missing" and "not yours" so ids cannot be probed.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")
    if not has_report_access(db, user, report_id, level):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permission on this report")
    return report


def require_owner(user: User, owner_id: int | None) -> None:
    if user.role != UserRole.ADMIN and owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the owner or an administrator may do this")
