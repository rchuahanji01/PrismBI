from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.database.session import get_db
from app.models.report import (
    DeliveryConfig,
    DeliveryLog,
    DeliveryStatus,
    DeliveryType,
    ExecutionStatus,
    ReportExecution,
)
from app.models.user import User, UserRole
from app.security.access import EDIT, accessible_report_ids, require_report
from app.security.encryption import encrypt_secret
from app.security.rbac import get_current_user, require_roles
from app.services.delivery_service import deliver_one, validate_destination

router = APIRouter(prefix="/deliveries", tags=["Deliveries"])


class DeliveryConfigCreate(BaseModel):
    report_id: int
    name: str = Field(..., min_length=2, max_length=128)
    delivery_type: DeliveryType
    destination: str = Field(..., min_length=1, max_length=512)
    config_json: dict[str, Any] | None = None
    secret: str | None = None
    filename_pattern: str = "{report_name}_{timestamp}.{ext}"
    is_enabled: bool = True


class DeliveryConfigResponse(BaseModel):
    id: int
    report_id: int
    name: str
    delivery_type: DeliveryType
    destination: str
    config_json: dict[str, Any] | None
    filename_pattern: str
    is_enabled: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class DeliveryLogResponse(BaseModel):
    id: int
    execution_id: int
    config_id: int | None
    delivery_type: DeliveryType
    destination: str
    status: DeliveryStatus
    attempt_count: int
    error_message: str | None
    delivered_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


@router.get("/configs", response_model=list[DeliveryConfigResponse])
def list_delivery_configs(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[DeliveryConfig]:
    query = db.query(DeliveryConfig)
    ids = accessible_report_ids(db, current_user, EDIT)
    if ids is not None:
        query = query.filter(DeliveryConfig.report_id.in_(ids))
    return query.order_by(DeliveryConfig.id.desc()).all()


@router.post("/configs", response_model=DeliveryConfigResponse, status_code=status.HTTP_201_CREATED)
def create_delivery_config(
    payload: DeliveryConfigCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_CREATOR)),
) -> DeliveryConfig:
    require_report(db, current_user, payload.report_id, EDIT)
    try:
        validate_destination(payload.delivery_type, payload.destination, payload.config_json)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if any(k.lower() in ("password", "secret", "private_key") for k in payload.config_json or {}):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Put credentials in 'secret', not in config_json"
        )

    cfg = DeliveryConfig(
        report_id=payload.report_id,
        name=payload.name,
        delivery_type=payload.delivery_type,
        destination=payload.destination,
        config_json=payload.config_json,
        encrypted_secret=encrypt_secret(payload.secret) if payload.secret else None,
        filename_pattern=payload.filename_pattern,
        is_enabled=payload.is_enabled,
        created_by_id=current_user.id,
    )
    db.add(cfg)
    db.commit()
    db.refresh(cfg)

    record_audit_log(
        db,
        action="DELIVERY_CONFIG_CREATED",
        resource_type="delivery_config",
        resource_id=cfg.id,
        user=current_user,
        details={"delivery_type": cfg.delivery_type.value, "destination": cfg.destination},
        ip_address=request.client.host if request.client else None,
    )
    return cfg


@router.get("/logs", response_model=list[DeliveryLogResponse])
def list_delivery_logs(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[DeliveryLog]:
    query = db.query(DeliveryLog)
    ids = accessible_report_ids(db, current_user, EDIT)
    if ids is not None:
        query = query.join(ReportExecution, ReportExecution.id == DeliveryLog.execution_id).filter(
            ReportExecution.report_id.in_(ids)
        )
    return query.order_by(DeliveryLog.created_at.desc()).limit(200).all()


@router.post("/logs/{log_id}/retry", response_model=DeliveryLogResponse)
def retry_delivery(
    log_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_CREATOR)),
) -> DeliveryLog:
    log = db.query(DeliveryLog).filter(DeliveryLog.id == log_id).first()
    execution = log and db.query(ReportExecution).filter(ReportExecution.id == log.execution_id).first()
    if not execution:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Delivery not found")
    require_report(db, current_user, execution.report_id, EDIT)
    cfg = db.query(DeliveryConfig).filter(DeliveryConfig.id == log.config_id).first()
    if log.status != DeliveryStatus.FAILED or not cfg or not cfg.is_enabled:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only failed, enabled deliveries can be retried")
    if execution.status != ExecutionStatus.COMPLETED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Execution is not complete")
    return deliver_one(db, execution, cfg)
