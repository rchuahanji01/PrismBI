import base64
import hashlib
import shutil
import smtplib
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

import paramiko
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.core.config import get_settings
from app.models.report import (
    DeliveryConfig,
    DeliveryLog,
    DeliveryStatus,
    DeliveryType,
    ReportExecution,
)
from app.reporting.service import safe_resolve_report_path, sanitize_filename
from app.security.encryption import decrypt_secret


def _allowed(raw: str) -> set[str]:
    return {item.strip().lower() for item in raw.split(",") if item.strip()}


def _check_allowlist(value: str, raw: str, label: str) -> None:
    allowed = _allowed(raw)
    if allowed and value.lower() not in allowed:
        raise ValueError(f"{label} '{value}' is not on the approved destination list")
    if not allowed and get_settings().APP_ENV.lower() == "production":
        raise ValueError(f"No approved {label.lower()} list is configured")


def validate_destination(delivery_type: DeliveryType, destination: str, config: dict | None) -> None:
    """Checked when a destination is saved and again each time a file is sent."""
    settings = get_settings()
    if delivery_type == DeliveryType.EMAIL:
        recipients = [r.strip() for r in destination.split(",")]
        for recipient in recipients:
            local, _, domain = recipient.partition("@")
            if not local or not domain or any(ch.isspace() for ch in recipient):
                raise ValueError(f"Invalid email address: {recipient!r}")
            _check_allowlist(domain, settings.DELIVERY_ALLOWED_EMAIL_DOMAINS, "Email domain")
    elif delivery_type == DeliveryType.SFTP:
        extra = config or {}
        _check_allowlist(extra.get("host") or destination, settings.DELIVERY_ALLOWED_SFTP_HOSTS, "SFTP host")
        if not str(extra.get("host_key_sha256", "")).startswith("SHA256:"):
            raise ValueError("SFTP delivery requires config_json.host_key_sha256 (from ssh-keygen -lf)")


def deliver_execution_reports(db: Session, execution: ReportExecution) -> list[DeliveryLog]:
    """Deliver a completed/approved execution to all enabled delivery configs, once each."""
    if not execution.file_path:
        return []
    configs = (
        db.query(DeliveryConfig)
        .filter(DeliveryConfig.report_id == execution.report_id, DeliveryConfig.is_enabled.is_(True))
        .all()
    )
    return [deliver_one(db, execution, cfg) for cfg in configs]


def deliver_one(db: Session, execution: ReportExecution, cfg: DeliveryConfig) -> DeliveryLog:
    """One log row per (execution, destination). DELIVERED and in-flight rows are never resent."""
    log = (
        db.query(DeliveryLog)
        .filter(DeliveryLog.execution_id == execution.id, DeliveryLog.config_id == cfg.id)
        .order_by((DeliveryLog.status == DeliveryStatus.DELIVERED).desc(), DeliveryLog.id.desc())
        .first()
    )
    if log and log.status != DeliveryStatus.FAILED:
        return log
    if log:
        claimed = db.execute(
            update(DeliveryLog)
            .where(DeliveryLog.id == log.id, DeliveryLog.status == DeliveryStatus.FAILED)
            .values(status=DeliveryStatus.PENDING, attempt_count=DeliveryLog.attempt_count + 1, error_message=None)
            .execution_options(synchronize_session=False)
        )
        db.commit()
        db.refresh(log)
        if claimed.rowcount != 1:
            return log
    else:
        log = DeliveryLog(
            execution_id=execution.id,
            config_id=cfg.id,
            delivery_type=cfg.delivery_type,
            destination=cfg.destination,
            status=DeliveryStatus.PENDING,
            attempt_count=1,
        )
        db.add(log)
        db.commit()

    try:
        _send(execution, cfg)
        log.status = DeliveryStatus.DELIVERED
        log.delivered_at = datetime.now(timezone.utc)
    except Exception as exc:
        log.status = DeliveryStatus.FAILED
        log.error_message = str(exc)[:500]

    record_audit_log(
        db,
        action="REPORT_DELIVERED" if log.status == DeliveryStatus.DELIVERED else "REPORT_DELIVERY_FAILED",
        resource_type="report_execution",
        resource_id=execution.id,
        details={"config_id": cfg.id, "type": cfg.delivery_type.value, "attempt": log.attempt_count},
    )
    db.refresh(log)
    return log


def _send(execution: ReportExecution, cfg: DeliveryConfig) -> None:
    from app.services.execution_service import artifact_is_intact  # avoid an import cycle

    source = safe_resolve_report_path(execution.file_path)
    if not source.exists():
        raise FileNotFoundError("Generated report file not found on storage")
    if not artifact_is_intact(execution):
        raise ValueError("Report file does not match its recorded checksum; not sent")
    validate_destination(cfg.delivery_type, cfg.destination, cfg.config_json)

    if cfg.delivery_type == DeliveryType.LOCAL:
        _deliver_local(source, cfg)
    elif cfg.delivery_type == DeliveryType.EMAIL:
        _deliver_email(source, execution, cfg)
    elif cfg.delivery_type == DeliveryType.SFTP:
        _deliver_sftp(source, cfg)


def _deliver_local(source_path: Path, cfg: DeliveryConfig) -> None:
    storage_root = Path(get_settings().REPORT_STORAGE_DIR).resolve()
    delivered_root = (storage_root / "delivered").resolve()
    sub = sanitize_filename(cfg.destination)
    target_dir = (delivered_root / sub).resolve()
    if delivered_root not in target_dir.parents and target_dir != delivered_root:
        raise ValueError("Invalid local delivery destination")
    target_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source_path, target_dir / source_path.name)


def _deliver_email(source_path: Path, execution: ReportExecution, cfg: DeliveryConfig) -> None:
    settings = get_settings()
    msg = EmailMessage()
    msg["Subject"] = f"PrismBI Report Delivery: Execution #{execution.id}"
    msg["From"] = settings.SMTP_FROM_EMAIL
    msg["To"] = cfg.destination
    msg.set_content(f"Attached is your scheduled PrismBI report ({source_path.name}).")

    data = source_path.read_bytes()
    msg.add_attachment(data, maintype="application", subtype="octet-stream", filename=source_path.name)

    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
        if settings.SMTP_USE_TLS:
            server.starttls()
        if settings.SMTP_USERNAME:
            server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
        server.send_message(msg)


class _PinnedHostKey(paramiko.MissingHostKeyPolicy):
    def __init__(self, expected: str):
        self.expected = expected.rstrip("=")

    def missing_host_key(self, client, hostname, key) -> None:
        actual = "SHA256:" + base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode("ascii").rstrip("=")
        if actual != self.expected:
            raise paramiko.SSHException(f"Host key mismatch for {hostname}: got {actual}")


def _deliver_sftp(source_path: Path, cfg: DeliveryConfig) -> None:
    extra = cfg.config_json or {}
    host = extra.get("host") or cfg.destination
    port = int(extra.get("port", 22))
    username = extra.get("username", "")
    remote_dir = extra.get("remote_dir", "/upload")
    password = decrypt_secret(cfg.encrypted_secret) if cfg.encrypted_secret else ""

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(_PinnedHostKey(extra["host_key_sha256"]))
    try:
        client.connect(
            hostname=host, port=port, username=username, password=password, timeout=15,
            allow_agent=False, look_for_keys=False,
        )
        sftp = client.open_sftp()
        try:
            # Upload under a temporary name so the receiver never picks up a partial file.
            final = f"{remote_dir.rstrip('/')}/{source_path.name}"
            sftp.put(str(source_path), f"{final}.part")
            sftp.posix_rename(f"{final}.part", final)
        finally:
            sftp.close()
    finally:
        client.close()
