from collections.abc import Generator
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import get_db
from app.main import create_app
from app.models import Base, SchoolClass, Subject, Teacher, User
from app.seeds.seed_data import seed_all


@pytest.fixture()
def seed_env(tmp_path: Path) -> Generator[tuple[TestClient, int, sessionmaker[Session]], None, None]:
    db_file = tmp_path / "test_seed.db"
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
        res1 = seed_all(db, reset=False, admin_password="AdminSeedTestPassword!123")
        # Chạy lần 2 phải idempotent
        res2 = seed_all(db, reset=False, admin_password="AdminSeedTestPassword!123")
        assert res1["curr_week_id"] == res2["curr_week_id"]
        assert res2["created_teacher_passwords"] == {}

        assert db.query(Teacher).count() == 10
        assert db.query(SchoolClass).count() == 8
        assert db.query(Subject).count() == 6
        assert db.query(User).count() == 11
        curr_week_id = int(res1["curr_week_id"])  # type: ignore[arg-type]

    with TestClient(test_app) as client:
        yield client, curr_week_id, TestingSessionLocal

    test_app.dependency_overrides.clear()
    engine.dispose()


def test_seed_data_and_cpsat_auto_schedule_under_30s(
    seed_env: tuple[TestClient, int, sessionmaker[Session]],
) -> None:
    client, curr_week_id, _ = seed_env
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "AdminSeedTestPassword!123"},
    )
    assert login_resp.status_code == 200
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    auto_resp = client.post(
        f"/api/v1/school-weeks/{curr_week_id}/timetable/auto",
        json={"scope": "both", "timeout_seconds": 30},
        headers=headers,
    )
    assert auto_resp.status_code == 200
    data = auto_resp.json()
    assert data["status"] in ("OPTIMAL", "FEASIBLE")
    assert data["created_count"] == 160
    assert data["solve_time_seconds"] < 30.0
    assert data["conflicts"] == []

