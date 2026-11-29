from collections.abc import Generator
from datetime import date, time
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import get_db
from app.core.security import hash_password
from app.main import create_app
from app.models import (
    Base,
    Period,
    ScheduleSession,
    SchoolClass,
    SchoolWeek,
    Subject,
    SystemSetting,
    Teacher,
    TimetableEntry,
    User,
)


@pytest.fixture()
def stats_env(tmp_path: Path) -> Generator[dict[str, object], None, None]:
    db_file = tmp_path / "test_stats.db"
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
        t1 = Teacher(code="GV01", full_name="GV 1", max_periods_per_week=20, max_periods_per_day=5)
        t2 = Teacher(code="GV02", full_name="GV 2", max_periods_per_week=20, max_periods_per_day=5)
        db.add_all([t1, t2])
        db.flush()

        admin = User(username="admin_st", password_hash=hash_password("AdminPass123!"), role="admin", is_active=True)
        u1 = User(username="gv1_st", password_hash=hash_password("TeacherPass123!"), role="teacher", teacher_id=t1.id, is_active=True)
        db.add_all([admin, u1])

        s1 = Subject(code="TOAN", name="Toán")
        c1 = SchoolClass(name="6A1", grade="6")
        db.add_all([s1, c1])
        db.flush()

        morning = ScheduleSession(name="Sáng", order_index=1)
        db.add(morning)
        db.flush()
        p1 = Period(session_id=morning.id, index_in_session=1, start_time=time(7, 0), end_time=time(7, 45))
        p2 = Period(session_id=morning.id, index_in_session=2, start_time=time(7, 50), end_time=time(8, 35))
        db.add_all([p1, p2])
        db.flush()

        w_curr = SchoolWeek(year=2026, week_number=48, start_date=date(2026, 11, 23), end_date=date(2026, 11, 29))
        db.add(w_curr)
        db.flush()

        # Thứ 2 (23/11) 2 tiết, Thứ 6 (27/11) 1 tiết
        db.add_all([
            TimetableEntry(school_week_id=w_curr.id, weekday=2, period_id=p1.id, class_id=c1.id, subject_id=s1.id, teacher_id=t1.id),
            TimetableEntry(school_week_id=w_curr.id, weekday=2, period_id=p2.id, class_id=c1.id, subject_id=s1.id, teacher_id=t1.id),
            TimetableEntry(school_week_id=w_curr.id, weekday=6, period_id=p1.id, class_id=c1.id, subject_id=s1.id, teacher_id=t1.id),
            SystemSetting(key="require_unavailability_approval", value=True),
        ])
        db.commit()
        ids = {"t1_id": t1.id, "t2_id": t2.id, "p1_id": p1.id}

    with TestClient(test_app) as client:
        admin_token = client.post("/api/v1/auth/login", json={"username": "admin_st", "password": "AdminPass123!"}).json()["access_token"]
        t1_token = client.post("/api/v1/auth/login", json={"username": "gv1_st", "password": "TeacherPass123!"}).json()["access_token"]
        yield {"client": client, "admin_token": admin_token, "t1_token": t1_token, **ids}

    test_app.dependency_overrides.clear()
    engine.dispose()


def test_teacher_stats_and_unavailability_workflow(stats_env: dict[str, object]) -> None:
    client: TestClient = stats_env["client"]  # type: ignore[assignment]
    admin_headers = {"Authorization": f"Bearer {stats_env['admin_token']}"}
    t1_headers = {"Authorization": f"Bearer {stats_env['t1_token']}"}
    t2_id = stats_env["t2_id"]
    t1_id = stats_env["t1_id"]
    p1_id = stats_env["p1_id"]

    # GV1 xem thống kê tính đến 2026-11-25 (Thứ 4): 1 buổi, 2 tiết đã dạy, 1 tiết còn lại trong tuần
    me_stats = client.get("/api/v1/stats/teachers/me?as_of=2026-11-25", headers=t1_headers)
    assert me_stats.status_code == 200
    assert me_stats.json()["taught_sessions_to_date"] == 1
    assert me_stats.json()["taught_periods_to_date"] == 2
    assert me_stats.json()["remaining_periods_current_week"] == 1

    # GV1 xem thống kê GV2 -> 403
    assert client.get(f"/api/v1/stats/teachers/{t2_id}", headers=t1_headers).status_code == 403

    # GV1 khai báo lịch bận -> pending vì require_unavailability_approval=True
    unavail = client.post(
        f"/api/v1/teachers/{t1_id}/unavailability",
        json={"weekday": 4, "period_id": p1_id, "reason": "Họp tổ"},
        headers=t1_headers,
    )
    assert unavail.status_code == 201
    assert unavail.json()["status"] == "pending"
    unavail_id = unavail.json()["id"]

    # Admin duyệt lịch bận
    approved = client.patch(
        f"/api/v1/teachers/{t1_id}/unavailability/{unavail_id}",
        json={"status": "approved"},
        headers=admin_headers,
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

