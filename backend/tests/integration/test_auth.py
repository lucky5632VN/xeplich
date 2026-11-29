from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Depends
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import require_admin
from app.core.database import get_db
from app.core.rate_limit import LoginRateLimiter, login_rate_limiter
from app.core.security import create_access_token, hash_password
from app.main import create_app
from app.models import Base, Teacher, User


@pytest.fixture()
def auth_env(tmp_path: Path) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    """Khởi tạo app và SQLite DB tạm cho test Auth & phân quyền."""
    db_file = tmp_path / "test_auth.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_connection: object, _connection_record: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    test_app = create_app()

    @test_app.get("/api/v1/_test-admin-only")
    def _admin_only_probe(current_user: User = Depends(require_admin)) -> dict[str, str]:
        return {"ok": current_user.username}

    def _override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    test_app.dependency_overrides[get_db] = _override_get_db

    with TestingSessionLocal() as db:
        teacher = Teacher(
            code="GV01",
            full_name="Nguyễn Văn Giáo Viên",
            max_periods_per_week=20,
            max_periods_per_day=5,
        )
        db.add(teacher)
        db.flush()

        admin_user = User(
            username="admin_test",
            password_hash=hash_password("AdminPass123!"),
            role="admin",
            teacher_id=None,
            is_active=True,
        )
        teacher_user = User(
            username="teacher_test",
            password_hash=hash_password("TeacherPass123!"),
            role="teacher",
            teacher_id=teacher.id,
            is_active=True,
        )
        inactive_user = User(
            username="inactive_test",
            password_hash=hash_password("InactivePass123!"),
            role="teacher",
            teacher_id=None,
            is_active=False,
        )
        db.add_all([admin_user, teacher_user, inactive_user])
        db.commit()

    with TestClient(test_app) as test_client:
        yield test_client, TestingSessionLocal

    test_app.dependency_overrides.clear()
    engine.dispose()


def test_login_success_and_me_does_not_return_password_hash(
    auth_env: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = auth_env
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"username": "teacher_test", "password": "TeacherPass123!"},
    )
    assert login_resp.status_code == 200
    login_data = login_resp.json()
    assert login_data["token_type"] == "bearer"
    assert "access_token" in login_data
    assert "password_hash" not in login_data

    me_resp = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {login_data['access_token']}"},
    )
    assert me_resp.status_code == 200
    me_data = me_resp.json()
    assert me_data["username"] == "teacher_test"
    assert me_data["role"] == "teacher"
    assert me_data["is_active"] is True
    assert "password_hash" not in me_data


def test_wrong_username_and_wrong_password_return_identical_401_response(
    auth_env: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = auth_env
    wrong_user_resp = client.post(
        "/api/v1/auth/login",
        json={"username": "nonexistent_user", "password": "AnyPassword123!"},
    )
    wrong_pass_resp = client.post(
        "/api/v1/auth/login",
        json={"username": "admin_test", "password": "WrongPassword123!"},
    )
    assert wrong_user_resp.status_code == 401
    assert wrong_pass_resp.status_code == 401
    assert wrong_user_resp.json() == wrong_pass_resp.json()


def test_expired_token_rejected_with_401(
    auth_env: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = auth_env
    with session_factory() as db:
        user = db.query(User).filter(User.username == "admin_test").one()
        user_id = user.id

    expired_token = create_access_token(
        subject=str(user_id),
        role="admin",
        now=datetime.now(timezone.utc) - timedelta(minutes=20),
        expires_delta=timedelta(minutes=5),
    )
    resp = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert resp.status_code == 401


def test_teacher_calling_admin_endpoint_returns_403_and_admin_succeeds(
    auth_env: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = auth_env
    teacher_login = client.post(
        "/api/v1/auth/login",
        json={"username": "teacher_test", "password": "TeacherPass123!"},
    )
    teacher_token = teacher_login.json()["access_token"]

    forbidden_resp = client.get(
        "/api/v1/_test-admin-only",
        headers={"Authorization": f"Bearer {teacher_token}"},
    )
    assert forbidden_resp.status_code == 403

    admin_login = client.post(
        "/api/v1/auth/login",
        json={"username": "admin_test", "password": "AdminPass123!"},
    )
    admin_token = admin_login.json()["access_token"]

    ok_resp = client.get(
        "/api/v1/_test-admin-only",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json() == {"ok": "admin_test"}


def test_require_admin_trusts_db_role_not_token_claim(
    auth_env: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = auth_env
    with session_factory() as db:
        teacher_user = db.query(User).filter(User.username == "teacher_test").one()
        teacher_user_id = teacher_user.id

    # Giả lập token có claim role="admin" nhưng trong DB user vẫn là "teacher"
    forged_role_token = create_access_token(subject=str(teacher_user_id), role="admin")
    resp = client.get(
        "/api/v1/_test-admin-only",
        headers={"Authorization": f"Bearer {forged_role_token}"},
    )
    assert resp.status_code == 403


def test_inactive_user_with_correct_password_returns_401_and_disabled_message(
    auth_env: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = auth_env
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": "inactive_test", "password": "InactivePass123!"},
    )
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Tài khoản đã bị vô hiệu hoá."


def test_inactive_user_rejected_with_401_on_me_after_disable(
    auth_env: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = auth_env

    login_ok = client.post(
        "/api/v1/auth/login",
        json={"username": "teacher_test", "password": "TeacherPass123!"},
    )
    assert login_ok.status_code == 200
    token = login_ok.json()["access_token"]

    with session_factory() as db:
        user = db.query(User).filter(User.username == "teacher_test").one()
        user.is_active = False
        db.commit()

    me_after_disable = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_after_disable.status_code == 401


def test_rate_limit_pair_5_failures_then_429_with_retry_after_and_resets_after_15_minutes(
    auth_env: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = auth_env
    current_time = datetime(2026, 11, 29, 10, 0, 0, tzinfo=timezone.utc)
    login_rate_limiter.set_clock(lambda: current_time)

    # 4 lần sai + 1 lần đăng nhập đúng (không reset bộ đếm) + 1 lần sai nữa = 5 lần sai
    for _ in range(4):
        r = client.post(
            "/api/v1/auth/login",
            json={"username": "admin_test", "password": "WrongPassword"},
        )
        assert r.status_code == 401

    ok = client.post(
        "/api/v1/auth/login",
        json={"username": "admin_test", "password": "AdminPass123!"},
    )
    assert ok.status_code == 200

    fifth_fail = client.post(
        "/api/v1/auth/login",
        json={"username": "admin_test", "password": "WrongPassword"},
    )
    assert fifth_fail.status_code == 401

    # Lần thứ 6 trong cửa sổ 15 phút -> 429 kèm header Retry-After
    blocked = client.post(
        "/api/v1/auth/login",
        json={"username": "admin_test", "password": "AdminPass123!"},
    )
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers
    retry_after = int(blocked.headers["Retry-After"])
    assert 1 <= retry_after <= 900

    # Tua đồng hồ qua 15 phút (không dùng sleep) -> được phép đăng nhập lại
    current_time = current_time + timedelta(minutes=15, seconds=1)
    unblocked = client.post(
        "/api/v1/auth/login",
        json={"username": "admin_test", "password": "AdminPass123!"},
    )
    assert unblocked.status_code == 200


def test_rate_limit_ip_100_failures_then_429(
    auth_env: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = auth_env
    current_time = datetime(2026, 11, 29, 12, 0, 0, tzinfo=timezone.utc)
    login_rate_limiter.set_clock(lambda: current_time)

    # 100 lần sai với 100 username khác nhau từ cùng 1 IP -> mỗi cặp chỉ sai 1 lần nhưng tổng IP đạt 100
    for idx in range(100):
        r = client.post(
            "/api/v1/auth/login",
            json={"username": f"unknown_user_{idx}", "password": "WrongPassword"},
        )
        assert r.status_code == 401

    # Lần thứ 101 từ cùng IP -> bị chặn 429 kèm Retry-After
    blocked = client.post(
        "/api/v1/auth/login",
        json={"username": "admin_test", "password": "AdminPass123!"},
    )
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1


def test_rate_limit_memory_cleanup_removes_expired_keys() -> None:
    limiter = LoginRateLimiter()
    t0 = datetime(2026, 11, 29, 8, 0, 0, tzinfo=timezone.utc)

    for idx in range(25):
        limiter.record_failure("10.0.0.1", f"rand_user_{idx}", now=t0)

    assert limiter.pair_key_count == 25
    assert limiter.ip_key_count == 1

    # Sau khi hết cửa sổ 15 phút, ghi một lần mới cho IP khác -> toàn bộ key cũ hết hạn bị xoá
    t_after = t0 + timedelta(minutes=15, seconds=1)
    limiter.record_failure("10.0.0.2", "fresh_user", now=t_after)
    assert limiter.pair_key_count == 1
    assert limiter.ip_key_count == 1

    # Và khi hết cửa sổ của cả key mới, gọi _cleanup_expired_keys -> số key giảm về 0
    t_final = t_after + timedelta(minutes=15, seconds=1)
    limiter._cleanup_expired_keys(t_final)
    assert limiter.pair_key_count == 0
    assert limiter.ip_key_count == 0
