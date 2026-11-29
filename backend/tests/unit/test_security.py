from datetime import datetime, timedelta, timezone
import logging

import jwt
import pytest
from pydantic import ValidationError

from app.core.config import Settings, settings
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_argon2_hash_and_verify() -> None:
    hashed = hash_password("MatKhauAnToan123!")
    assert hashed.startswith("$argon2id$")
    assert verify_password("MatKhauAnToan123!", hashed) is True
    assert verify_password("SaiMatKhau", hashed) is False


def test_verify_password_handles_corrupted_hash_and_logs_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING, logger="app.core.security"):
        assert verify_password("AnyPassword", "not-a-valid-argon2-hash") is False
    assert any("Argon2" in record.message for record in caplog.records)


def test_dummy_password_hash_uses_same_argon2_params() -> None:
    real_hash = hash_password("AnyPassword")
    # Cùng prefix cấu hình Argon2 ($argon2id$v=19$m=...,t=...,p=...)
    assert DUMMY_PASSWORD_HASH.split("$")[:4] == real_hash.split("$")[:4]
    assert verify_password("random-input", DUMMY_PASSWORD_HASH) is False


def test_create_and_decode_access_token() -> None:
    token = create_access_token(subject="42", role="teacher")
    payload = decode_access_token(token)
    assert payload["sub"] == "42"
    assert payload["role"] == "teacher"
    assert "exp" in payload
    assert "iat" in payload


def test_decode_token_rejects_invalid_signature() -> None:
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": "1",
            "role": "admin",
            "iat": now,
            "exp": now + timedelta(minutes=15),
        },
        "wrong-secret-key-that-does-not-match-32-bytes",
        algorithm=settings.jwt_algorithm,
    )
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(token)


def test_decode_token_rejects_alg_none() -> None:
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": "1",
            "role": "admin",
            "iat": now,
            "exp": now + timedelta(minutes=15),
        },
        "",
        algorithm="none",
    )
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(token)


@pytest.mark.parametrize("missing_claim", ["exp", "sub", "iat"])
def test_decode_token_rejects_missing_required_claim(missing_claim: str) -> None:
    now = datetime.now(timezone.utc)
    claims: dict[str, object] = {
        "sub": "1",
        "role": "admin",
        "iat": now,
        "exp": now + timedelta(minutes=15),
    }
    claims.pop(missing_claim)
    token = jwt.encode(
        claims,
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    with pytest.raises(jwt.MissingRequiredClaimError):
        decode_access_token(token)


def test_decode_token_rejects_expired_token() -> None:
    past = datetime.now(timezone.utc) - timedelta(minutes=20)
    expired_token = create_access_token(
        subject="1",
        role="admin",
        now=past,
        expires_delta=timedelta(minutes=5),
    )
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(expired_token)


def test_settings_raises_when_jwt_secret_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_settings_raises_when_jwt_secret_too_short(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET", "short-secret-under-32")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
