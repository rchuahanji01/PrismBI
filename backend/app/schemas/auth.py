from pydantic import BaseModel

from app.models.user import UserRole


class LoginRequest(BaseModel):
    username: str
    password: str
    otp: str | None = None


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


class MfaCodeRequest(BaseModel):
    code: str


class MfaDisableRequest(BaseModel):
    password: str
    code: str


class MfaSetupResponse(BaseModel):
    secret: str
    otpauth_uri: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "UserSummary"


class UserSummary(BaseModel):
    id: int
    username: str
    email: str
    full_name: str
    role: UserRole
    is_active: bool
    mfa_enabled: bool = False

    model_config = {"from_attributes": True}
