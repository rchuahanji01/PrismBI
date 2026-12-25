from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.database.session import get_db
from app.models.user import User, UserRole
from app.schemas.user import UserCreate, UserResponse, UserUpdate
from app.security.password import hash_password, password_policy_error
from app.security.rbac import require_roles

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("", response_model=list[UserResponse])
def list_users(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.ADMIN)),
) -> list[User]:
    return db.query(User).order_by(User.id.asc()).all()


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
) -> User:
    if db.query(User).filter((User.username == payload.username) | (User.email == payload.email)).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username or email already exists")
    if error := password_policy_error(payload.password, payload.username):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=error)

    user = User(
        username=payload.username,
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role=payload.role,
        is_active=payload.is_active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    record_audit_log(
        db,
        action="USER_CREATED",
        resource_type="user",
        resource_id=user.id,
        user=current_user,
        details={"created_username": user.username, "role": user.role.value},
        ip_address=request.client.host if request.client else None,
    )
    return user


@router.patch("/{user_id}", response_model=UserResponse)
def update_user(
    user_id: int,
    payload: UserUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
) -> User:
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if payload.email is not None:
        user.email = payload.email
    if payload.full_name is not None:
        user.full_name = payload.full_name
    revoke = False
    if payload.password is not None:
        if error := password_policy_error(payload.password, user.username):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=error)
        user.hashed_password = hash_password(payload.password)
        user.locked_until, user.failed_login_count, revoke = None, 0, True
    if payload.role is not None and payload.role != user.role:
        if user.id == current_user.id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot change your own role")
        user.role = payload.role
        revoke = True
    if payload.unlock:
        user.locked_until, user.failed_login_count = None, 0
    if payload.reset_mfa:
        user.mfa_enabled, user.mfa_secret, user.mfa_last_step, revoke = False, None, None, True
    if payload.is_active is not None:
        if user.id == current_user.id and not payload.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot deactivate your own account")
        revoke = revoke or not payload.is_active
        user.is_active = payload.is_active
    if revoke:
        user.token_version += 1

    db.commit()
    db.refresh(user)

    record_audit_log(
        db,
        action="USER_UPDATED",
        resource_type="user",
        resource_id=user.id,
        user=current_user,
        details={
            "updated_username": user.username, "role": user.role.value, "is_active": user.is_active,
            "password_reset": payload.password is not None, "unlock": payload.unlock, "mfa_reset": payload.reset_mfa,
        },
        ip_address=request.client.host if request.client else None,
    )
    return user
