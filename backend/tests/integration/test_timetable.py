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
    Assignment,
    Base,
    Period,
    ScheduleSession,
    SchoolClass,
    SchoolWeek,
    Subject,
    Teacher,
    TeacherSubject,
    User,
)


@pytest.fixture()
def timetable_env(tmp_path: Path) -> Generator[dict[str, object], None, None]:
    db_file = tmp_path / "test_timetable.db"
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
        t1 = Teacher(code="GV01", full_name="GV 1", max_periods_per_week=10, max_periods_per_day=2)
        t2 = Teacher(code="GV02", full_name="GV 2", max_periods_per_week=10, max_periods_per_day=2)
        db.add_all([t1, t2])
        db.flush()

        admin = User(username="admin_tt", password_hash=hash_password("AdminPass123!"), role="admin", is_active=True)
        u_t1 = User(username="gv1_tt", password_hash=hash_password("TeacherPass123!"), role="teacher", teacher_id=t1.id, is_active=True)
        db.add_all([admin, u_t1])

        s1 = Subject(code="TOAN", name="Toán")
        c1 = SchoolClass(name="6A1", grade="6")
        c2 = SchoolClass(name="6A2", grade="6")
        db.add_all([s1, c1, c2])
        db.flush()

        db.add(TeacherSubject(teacher_id=t1.id, subject_id=s1.id))
        db.add(Assignment(class_id=c1.id, subject_id=s1.id, teacher_id=t1.id))
        db.add(Assignment(class_id=c2.id, subject_id=s1.id, teacher_id=t1.id))

        morning = ScheduleSession(name="Sáng", order_index=1)
        db.add(morning)
        db.flush()
        p1 = Period(session_id=morning.id, index_in_session=1, start_time=time(7, 0), end_time=time(7, 45))
        p2 = Period(session_id=morning.id, index_in_session=2, start_time=time(7, 50), end_time=time(8, 35))
        p3 = Period(session_id=morning.id, index_in_session=3, start_time=time(8, 45), end_time=time(9, 30))
        db.add_all([p1, p2, p3])

        w1 = SchoolWeek(year=2026, week_number=1, start_date=date(2026, 11, 23), end_date=date(2026, 11, 29))
        w2 = SchoolWeek(year=2026, week_number=2, start_date=date(2026, 11, 30), end_date=date(2026, 12, 6))
        db.add_all([w1, w2])
        db.commit()

        ids = {
            "t1_id": t1.id,
            "t2_id": t2.id,
            "s1_id": s1.id,
            "c1_id": c1.id,
            "c2_id": c2.id,
            "p1_id": p1.id,
            "p2_id": p2.id,
            "p3_id": p3.id,
            "w1_id": w1.id,
            "w2_id": w2.id,
        }

    with TestClient(test_app) as client:
        admin_token = client.post("/api/v1/auth/login", json={"username": "admin_tt", "password": "AdminPass123!"}).json()["access_token"]
        t1_token = client.post("/api/v1/auth/login", json={"username": "gv1_tt", "password": "TeacherPass123!"}).json()["access_token"]
        yield {"client": client, "admin_token": admin_token, "t1_token": t1_token, **ids}

    test_app.dependency_overrides.clear()
    engine.dispose()


def test_manual_scheduling_conflicts_lock_history_copy_and_teacher_rbac(
    timetable_env: dict[str, object],
) -> None:
    client: TestClient = timetable_env["client"]  # type: ignore[assignment]
    admin_headers = {"Authorization": f"Bearer {timetable_env['admin_token']}"}
    t1_headers = {"Authorization": f"Bearer {timetable_env['t1_token']}"}
    w1_id = timetable_env["w1_id"]
    w2_id = timetable_env["w2_id"]
    c1_id = timetable_env["c1_id"]
    c2_id = timetable_env["c2_id"]
    s1_id = timetable_env["s1_id"]
    t1_id = timetable_env["t1_id"]
    t2_id = timetable_env["t2_id"]
    p1_id = timetable_env["p1_id"]
    p2_id = timetable_env["p2_id"]
    p3_id = timetable_env["p3_id"]

    # 1. Xếp hợp lệ tiết 1 thứ 2 cho lớp 6A1
    ok1 = client.post(
        f"/api/v1/school-weeks/{w1_id}/timetable/entries",
        json={"weekday": 2, "period_id": p1_id, "class_id": c1_id, "subject_id": s1_id, "teacher_id": t1_id},
        headers=admin_headers,
    )
    assert ok1.status_code == 201
    entry_id = ok1.json()["entry"]["id"]

    # 2. Xếp trùng GV1 vào cùng tiết 1 thứ 2 cho lớp 6A2 -> 409 (lỗi cứng)
    conflict = client.post(
        f"/api/v1/school-weeks/{w1_id}/timetable/entries",
        json={"weekday": 2, "period_id": p1_id, "class_id": c2_id, "subject_id": s1_id, "teacher_id": t1_id},
        headers=admin_headers,
    )
    assert conflict.status_code == 409
    assert any(e["code"] == "TEACHER_CONFLICT" for e in conflict.json()["detail"]["hard_errors"])

    # 3. Xếp tiết 2 và tiết 3 thứ 2 cho GV1 -> vượt max_periods_per_day=2 -> cho lưu nhưng có cảnh báo mềm
    ok2 = client.post(
        f"/api/v1/school-weeks/{w1_id}/timetable/entries",
        json={"weekday": 2, "period_id": p2_id, "class_id": c1_id, "subject_id": s1_id, "teacher_id": t1_id},
        headers=admin_headers,
    )
    assert ok2.status_code == 201
    ok3 = client.post(
        f"/api/v1/school-weeks/{w1_id}/timetable/entries",
        json={"weekday": 2, "period_id": p3_id, "class_id": c2_id, "subject_id": s1_id, "teacher_id": t1_id},
        headers=admin_headers,
    )
    assert ok3.status_code == 201
    assert any(w["code"] == "EXCEEDS_MAX_PERIODS_PER_DAY" for w in ok3.json()["soft_warnings"])

    # 4. Khoá ô
    locked = client.patch(
        f"/api/v1/timetable/entries/{entry_id}",
        json={"is_locked": True},
        headers=admin_headers,
    )
    assert locked.status_code == 200
    assert locked.json()["entry"]["is_locked"] is True

    # 5. Sao chép từ tuần 1 sang tuần 2
    copied = client.post(
        f"/api/v1/school-weeks/{w2_id}/timetable/copy-from/{w1_id}",
        headers=admin_headers,
    )
    assert copied.status_code == 200
    assert copied.json()["copied_count"] == 3

    # 6. Xem lịch sử thay đổi
    hist = client.get(f"/api/v1/school-weeks/{w1_id}/timetable/history", headers=admin_headers)
    assert hist.status_code == 200
    assert len(hist.json()) >= 4

    # 7. GV1 xem lịch của mình OK, xem lịch GV2 bị 403
    assert client.get(f"/api/v1/school-weeks/{w1_id}/timetable", headers=t1_headers).status_code == 200
    assert (
        client.get(f"/api/v1/school-weeks/{w1_id}/timetable?teacher_id={t2_id}", headers=t1_headers).status_code
        == 403
    )

