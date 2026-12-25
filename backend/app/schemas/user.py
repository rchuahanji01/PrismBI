from datetime import datetime

from pydantic import BaseModel, Field

from app.models.user import UserRole

EMAIL_REGEX = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    email: str = Field(..., max_length=255, pattern=EMAIL_REGEX)
    full_name: str = Field(..., min_length=2, max_length=128)
    password: str = Field(..., min_length=8, max_length=128)
    role: UserRole = UserRole.REPORT_VIEWER
    is_active: bool = True


class UserUpdate(BaseModel):
    email: str | None = Field(default=None, max_length=255, pattern=EMAIL_REGEX)
    full_name: str | None = Field(default=None, min_length=2, max_length=128)
    password: str | None = Field(default=None, min_length=8, max_length=128)
    role: UserRole | None = None
    is_active: bool | None = None
    unlock: bool = False
    reset_mfa: bool = False


class UserResponse(BaseModel):
    id: int
    username: str
    email: str
    full_name: str
    role: UserRole
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
