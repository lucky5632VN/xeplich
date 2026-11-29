from pydantic import BaseModel, ConfigDict


class LoginRequest(BaseModel):
    """Dữ liệu đầu vào khi đăng nhập."""

    username: str
    password: str


class TokenResponse(BaseModel):
    """Phản hồi chứa JWT access token."""

    access_token: str
    token_type: str = "bearer"


class UserMeResponse(BaseModel):
    """Thông tin tài khoản hiện tại (không bao gồm password_hash)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: str
    teacher_id: int | None = None
    is_active: bool

