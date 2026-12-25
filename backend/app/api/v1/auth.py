from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.core.config import get_settings
from app.database.session import get_db
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    MfaCodeRequest,
    MfaDisableRequest,
    MfaSetupResponse,
    TokenResponse,
    UserSummary,
)
from app.security import totp
from app.security.encryption import decrypt_secret, encrypt_secret
from app.security.jwt import create_access_token
from app.security.password import hash_password, password_policy_error, verify_password
from app.security.rbac import get_current_user

router = APIRouter(prefix="/auth", tags=["Authentication"])

INVALID = "Invalid username or password"


def _ip(request: Request) -> str | None:
    return request.headers.get("x-real-ip") or (request.client.host if request.client else None)


def _register_failure(db: Session, user: User, request: Request, reason: str) -> None:
    settings = get_settings()
    user.failed_login_count += 1
    if user.failed_login_count >= settings.LOGIN_MAX_FAILURES:
        user.locked_until = datetime.now(timezone.utc) + timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)
        user.failed_login_count = 0
        reason = f"{reason}; account locked"
    record_audit_log(
        db, action="AUTH_LOGIN_FAILED", resource_type="user", resource_id=user.id,
        username=user.username, details={"reason": reason}, ip_address=_ip(request),
    )


def _token_response(user: User) -> TokenResponse:
    token = create_access_token(subject=user.username, role=user.role.value, token_version=user.token_version)
    return TokenResponse(access_token=token, user=UserSummary.model_validate(user))


def _consume_totp(user: User, code: str) -> bool:
    step = totp.matching_step(decrypt_secret(user.mfa_secret or ""), code, user.mfa_last_step)
    if step is None:
        return False
    user.mfa_last_step = step
    return True


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.query(User).filter(User.username == payload.username).with_for_update().first()
    if not user:
        record_audit_log(
            db, action="AUTH_LOGIN_FAILED", resource_type="user", username=payload.username[:64],
            details={"reason": "invalid_credentials"}, ip_address=_ip(request),
        )
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, INVALID)

    locked = user.locked_until
    if locked and (locked if locked.tzinfo else locked.replace(tzinfo=timezone.utc)) > datetime.now(timezone.utc):
        record_audit_log(
            db, action="AUTH_LOGIN_FAILED", resource_type="user", resource_id=user.id,
            username=user.username, details={"reason": "account_locked"}, ip_address=_ip(request),
        )
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, INVALID)

    if not verify_password(payload.password, user.hashed_password):
        _register_failure(db, user, request, "invalid_credentials")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, INVALID)
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "User account is disabled")

    if user.mfa_enabled:
        if not payload.otp:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "MFA_REQUIRED")
        if not _consume_totp(user, payload.otp):
            _register_failure(db, user, request, "invalid_mfa_code")
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid authentication code")

    user.failed_login_count = 0
    user.locked_until = None
    record_audit_log(
        db, action="AUTH_LOGIN_SUCCESS", resource_type="user", resource_id=user.id,
        user=user, ip_address=_ip(request),
    )
    return _token_response(user)


@router.get("/me", response_model=UserSummary)
def get_me(current_user: User = Depends(get_current_user)) -> UserSummary:
    return UserSummary.model_validate(current_user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> None:
    """Revoke every token issued to this user (all sessions)."""
    current_user.token_version += 1
    record_audit_log(
        db, action="AUTH_LOGOUT", resource_type="user", resource_id=current_user.id,
        user=current_user, ip_address=_ip(request),
    )


@router.post("/change-password", response_model=TokenResponse)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TokenResponse:
    if not verify_password(payload.current_password, current_user.hashed_password):
        _register_failure(db, current_user, request, "password_change_wrong_current")
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect")
    if error := password_policy_error(payload.new_password, current_user.username):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, error)
    if payload.new_password == payload.current_password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "New password must differ from the current one")
    current_user.hashed_password = hash_password(payload.new_password)
    current_user.token_version += 1
    record_audit_log(
        db, action="AUTH_PASSWORD_CHANGED", resource_type="user", resource_id=current_user.id,
        user=current_user, ip_address=_ip(request),
    )
    return _token_response(current_user)


@router.post("/mfa/setup", response_model=MfaSetupResponse)
def mfa_setup(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> MfaSetupResponse:
    if current_user.mfa_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "MFA is already enabled")
    secret = totp.new_secret()
    current_user.mfa_secret = encrypt_secret(secret)
    current_user.mfa_last_step = None
    db.commit()
    return MfaSetupResponse(secret=secret, otpauth_uri=totp.provisioning_uri(secret, current_user.username))


@router.post("/mfa/enable", response_model=UserSummary)
def mfa_enable(
    payload: MfaCodeRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> UserSummary:
    if not current_user.mfa_secret or not _consume_totp(current_user, payload.code):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid authentication code")
    current_user.mfa_enabled = True
    record_audit_log(
        db, action="AUTH_MFA_ENABLED", resource_type="user", resource_id=current_user.id,
        user=current_user, ip_address=_ip(request),
    )
    return UserSummary.model_validate(current_user)


@router.post("/mfa/disable", response_model=UserSummary)
def mfa_disable(
    payload: MfaDisableRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> UserSummary:
    if not (
        current_user.mfa_enabled
        and verify_password(payload.password, current_user.hashed_password)
        and _consume_totp(current_user, payload.code)
    ):
        _register_failure(db, current_user, request, "mfa_disable_failed")
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Password or authentication code is incorrect")
    current_user.mfa_enabled = False
    current_user.mfa_secret = None
    record_audit_log(
        db, action="AUTH_MFA_DISABLED", resource_type="user", resource_id=current_user.id,
        user=current_user, ip_address=_ip(request),
    )
    return UserSummary.model_validate(current_user)
