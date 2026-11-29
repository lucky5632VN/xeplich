from collections.abc import Generator
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import get_db
from app.core.security import hash_password
from app.main import create_app
from app.models import Base, User


@pytest.fixture()
def config_env(tmp_path: Path) -> Generator[tuple[TestClient, str], None, None]:
    db_file = tmp_path / "test_crud_config.db"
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

    def _override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    test_app.dependency_overrides[get_db] = _override_get_db

    with TestingSessionLocal() as db:
        db.add(
            User(
                username="admin_cfg",
                password_hash=hash_password("AdminPass123!"),
                role="admin",
                is_active=True,
            )
        )
        db.commit()

    with TestClient(test_app) as client:
        token = client.post(
            "/api/v1/auth/login",
            json={"username": "admin_cfg", "password": "AdminPass123!"},
        ).json()["access_token"]
        yield client, token

    test_app.dependency_overrides.clear()
    engine.dispose()


def test_sessions_periods_weeks_rooms_and_settings_crud(
    config_env: tuple[TestClient, str],
) -> None:
    client, token = config_env
    headers = {"Authorization": f"Bearer {token}"}

    # Sessions & Periods
    s_resp = client.post(
        "/api/v1/sessions",
        json={"name": "Sáng", "order_index": 1},
        headers=headers,
    )
    assert s_resp.status_code == 201
    s_id = s_resp.json()["id"]

    p_resp = client.post(
        "/api/v1/periods",
        json={
            "session_id": s_id,
            "index_in_session": 1,
            "start_time": "07:00:00",
            "end_time": "07:45:00",
        },
        headers=headers,
    )
    assert p_resp.status_code == 201

    # Xoá buổi đang có tiết -> 409
    del_s = client.delete(f"/api/v1/sessions/{s_id}", headers=headers)
    assert del_s.status_code == 409

    # School weeks: start_date không phải Thứ 2 -> 400
    bad_week = client.post(
        "/api/v1/school-weeks",
        json={
            "year": 2026,
            "week_number": 1,
            "start_date": "2026-11-24",  # Thứ 3
            "end_date": "2026-11-29",
        },
        headers=headers,
    )
    assert bad_week.status_code == 400

    ok_week = client.post(
        "/api/v1/school-weeks",
        json={
            "year": 2026,
            "week_number": 1,
            "start_date": "2026-11-23",  # Thứ 2
            "end_date": "2026-11-29",
        },
        headers=headers,
    )
    assert ok_week.status_code == 201

    # Rooms
    room_resp = client.post(
        "/api/v1/rooms",
        json={"name": "Phòng Tin 1", "capacity": 40, "room_type": "lab"},
        headers=headers,
    )
    assert room_resp.status_code == 201

    # Settings
    default_settings = client.get("/api/v1/settings", headers=headers).json()
    assert default_settings["active_weekdays"] == [2, 3, 4, 5, 6, 7]
    assert default_settings["enable_rooms"] is False
    assert default_settings["solver_timeout_seconds"] == 30

    updated = client.patch(
        "/api/v1/settings",
        json={"active_weekdays": [2, 3, 4, 5, 6, 7, 8], "enable_rooms": True},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["active_weekdays"] == [2, 3, 4, 5, 6, 7, 8]
    assert updated.json()["enable_rooms"] is True

