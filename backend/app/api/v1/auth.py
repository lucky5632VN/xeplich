from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.rate_limit import login_rate_limiter
from app.core.security import DUMMY_PASSWORD_HASH, create_access_token, hash_password, verify_password
from app.models.user import User
from app.schemas.auth import LoginRequest, TokenResponse, UserMeResponse

router = APIRouter(prefix="/auth", tags=["auth"])

_INVALID_CREDENTIALS_DETAIL = "Tên đăng nhập hoặc mật khẩu không đúng."


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Đăng nhập bằng username/password và cấp JWT access token."""
    client_ip = request.client.host if request.client else "unknown"

    if (retry_after := login_rate_limiter.get_retry_after_seconds(client_ip, payload.username)) is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Bạn đã đăng nhập sai quá nhiều lần. Vui lòng thử lại sau 15 phút.",
            headers={"Retry-After": str(retry_after)},
        )

    user = db.execute(
        select(User).where(User.username == payload.username)
    ).scalar_one_or_none()

    if user is None:
        # Chạy verify với hash giả để giảm chênh lệch thời gian phản hồi
        verify_password(payload.password, DUMMY_PASSWORD_HASH)
        login_rate_limiter.record_failure(client_ip, payload.username)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=_INVALID_CREDENTIALS_DETAIL,
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not verify_password(payload.password, user.password_hash):
        login_rate_limiter.record_failure(client_ip, payload.username)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=_INVALID_CREDENTIALS_DETAIL,
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Tài khoản đã bị vô hiệu hoá.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Đăng nhập thành công không reset bộ đếm rate-limit
    access_token = create_access_token(subject=str(user.id), role=user.role)
    return TokenResponse(access_token=access_token)


@router.get("/me", response_model=UserMeResponse)
def read_current_user(current_user: User = Depends(get_current_user)) -> UserMeResponse:
    """Trả về thông tin tài khoản đang đăng nhập."""
    return UserMeResponse.model_validate(current_user)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=4, max_length=128)


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Đổi mật khẩu cho tài khoản đang đăng nhập."""
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mật khẩu hiện tại không đúng.",
        )
    current_user.password_hash = hash_password(payload.new_password)
    db.commit()
    return {"status": "ok", "message": "Đã đổi mật khẩu thành công."}

