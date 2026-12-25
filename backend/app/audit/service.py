"""Audit trail with hash chaining.

Each entry's hash covers its content and the previous entry's hash, so editing or
removing a row in the middle breaks verification. It does not detect removal of the
newest rows, and without AUDIT_HMAC_KEY a database administrator can rebuild the chain.
"""
import hashlib
import hmac
import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.audit import AuditLog
from app.models.user import User

_CHAIN_LOCK_ID = 98421002


def _digest(entry: AuditLog, algorithm: str) -> str:
    created = entry.created_at
    if created.tzinfo:
        created = created.astimezone(timezone.utc).replace(tzinfo=None)
    payload = json.dumps(
        [
            entry.prev_hash, created.isoformat(), entry.user_id, entry.username, entry.action,
            entry.resource_type, entry.resource_id, entry.details, entry.ip_address,
        ],
        sort_keys=True,
        default=str,
    ).encode("utf-8")
    if algorithm == "h":
        key = get_settings().AUDIT_HMAC_KEY.encode("utf-8")
        return "h:" + hmac.new(key, payload, hashlib.sha256).hexdigest()
    return "s:" + hashlib.sha256(payload).hexdigest()


def record_audit_log(
    db: Session,
    *,
    action: str,
    resource_type: str,
    resource_id: str | int | None = None,
    user: User | None = None,
    username: str | None = None,
    details: dict[str, Any] | None = None,
    ip_address: str | None = None,
    commit: bool = True,
) -> AuditLog:
    # user_id is a foreign key with ON DELETE SET NULL; username keeps the actor on record.
    entry = AuditLog(
        user_id=user.id if user else None,
        username=user.username if user else username,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        details=details,
        ip_address=ip_address,
        created_at=datetime.now(timezone.utc),
    )
    if db.bind and db.bind.dialect.name == "postgresql":
        # Held to the end of the transaction so two writers cannot fork the chain.
        db.execute(text(f"SELECT pg_advisory_xact_lock({_CHAIN_LOCK_ID})"))
    db.flush()
    last = db.query(AuditLog.entry_hash).order_by(AuditLog.id.desc()).limit(1).scalar()
    entry.prev_hash = last
    entry.entry_hash = _digest(entry, "h" if get_settings().AUDIT_HMAC_KEY else "s")
    db.add(entry)
    if commit:
        db.commit()
        db.refresh(entry)
    else:
        db.flush()
    return entry


def verify_audit_chain(db: Session) -> dict[str, Any]:
    checked = unchained = 0
    previous: str | None = None
    keyed_seen = False
    for entry in db.query(AuditLog).order_by(AuditLog.id.asc()).yield_per(500):
        if entry.entry_hash is None:
            if checked:
                return _broken(entry.id, "Entry without a hash after the chain started", checked, unchained)
            unchained += 1  # written before chaining existed
            continue
        algorithm = entry.entry_hash[:1]
        if algorithm == "h" and not get_settings().AUDIT_HMAC_KEY:
            return _broken(entry.id, "Keyed entry but AUDIT_HMAC_KEY is not configured", checked, unchained)
        if keyed_seen and algorithm != "h":
            return _broken(entry.id, "Unkeyed entry after keyed entries", checked, unchained)
        keyed_seen = keyed_seen or algorithm == "h"
        if entry.prev_hash != previous:
            return _broken(entry.id, "Link to previous entry does not match", checked, unchained)
        if not hmac.compare_digest(_digest(entry, algorithm), entry.entry_hash):
            return _broken(entry.id, "Entry content does not match its hash", checked, unchained)
        previous = entry.entry_hash
        checked += 1
    return {"valid": True, "checked": checked, "unchained_legacy": unchained, "first_bad_id": None, "reason": None}


def _broken(entry_id: int, reason: str, checked: int, unchained: int) -> dict[str, Any]:
    return {"valid": False, "checked": checked, "unchained_legacy": unchained, "first_bad_id": entry_id, "reason": reason}
