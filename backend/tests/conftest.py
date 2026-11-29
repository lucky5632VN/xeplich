from collections.abc import Generator
from datetime import datetime, timezone
import os

# Thiết lập JWT_SECRET tối thiểu 32 ký tự cho môi trường test trước khi import app
os.environ.setdefault("JWT_SECRET", "test-secret-key-for-pytest-minimum-32-bytes")

import pytest
from fastapi.testclient import TestClient

from app.core.rate_limit import login_rate_limiter
from app.main import app


@pytest.fixture(autouse=True)
def reset_rate_limiter() -> Generator[None, None, None]:
    """Reset bộ đếm và clock của rate-limiter trước mỗi test."""
    login_rate_limiter.reset()
    login_rate_limiter.set_clock(lambda: datetime.now(timezone.utc))
    yield
    login_rate_limiter.reset()
    login_rate_limiter.set_clock(lambda: datetime.now(timezone.utc))


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)
