from datetime import datetime, timedelta, timezone
import logging
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import settings

logger = logging.getLogger(__name__)

# Tham số Argon2 mặc định của PasswordHasher được dùng thống nhất cho cả hash thật và DUMMY_PASSWORD_HASH.
_password_hasher = PasswordHasher()

# Hash giả tạo từ cùng _password_hasher để chạy verify khi username không tồn tại,
# giúp giảm chênh lệch thời gian phản hồi (timing attack mitigation).
DUMMY_PASSWORD_HASH: str = _password_hasher.hash("__dummy_password_for_timing_protection__")


def hash_password(plain_password: str) -> str:
    """Băm mật khẩu bằng thuật toán Argon2."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Kiểm tra mật khẩu thuần với chuỗi hash Argon2."""
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except VerifyMismatchError:
        return False
    except (VerificationError, InvalidHashError) as exc:
        logger.warning("Lỗi xác thực Argon2 bất thường: %s", exc.__class__.__name__)
        return False


def create_access_token(
    subject: str,
    role: str,
    *,
    expires_delta: timedelta | None = None,
    now: datetime | None = None,
) -> str:
    """Tạo JWT access token với subject (user_id), role và thời điểm hết hạn."""
    issued_at = now or datetime.now(timezone.utc)
    expire_delta = expires_delta or timedelta(minutes=settings.jwt_expire_minutes)
    expire_at = issued_at + expire_delta

    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "iat": issued_at,
        "exp": expire_at,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    """Giải mã và xác thực JWT access token; bắt buộc có các claim exp, sub, iat."""
    return jwt.decode(
        token,
        settings.jwt_secret,
        algorithms=[settings.jwt_algorithm],
        options={"require": ["exp", "sub", "iat"]},
    )
