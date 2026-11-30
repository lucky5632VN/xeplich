from collections.abc import Generator
from datetime import date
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
    SchoolClass,
    SchoolWeek,
    Subject,
    Teacher,
    TeacherSubject,
    User,
)


@pytest.fixture()
def g10d_env(tmp_path: Path) -> Generator[dict[str, object], None, None]:
    db_file = tmp_path / "test_g10d.db"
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
        admin = User(username="admin_d", password_hash=hash_password("AdminPass123!"), role="admin", is_active=True)
        t1 = Teacher(code="GV01", full_name="GV 1", max_periods_per_week=20, max_periods_per_day=5)
        s1 = Subject(code="TOAN", name="Toán")
        c1 = SchoolClass(name="12A1", grade="12")
        w1 = SchoolWeek(year=2026, week_number=13, start_date=date(2026, 11, 23), end_date=date(2026, 11, 29))
        db.add_all([admin, t1, s1, c1, w1])
        db.flush()
        db.add(TeacherSubject(teacher_id=t1.id, subject_id=s1.id))
        db.add(Assignment(class_id=c1.id, subject_id=s1.id, teacher_id=t1.id))
        db.commit()
        ids = {"t1_id": t1.id, "s1_id": s1.id, "c1_id": c1.id, "w1_id": w1.id}

    with TestClient(test_app) as client:
        tok = client.post("/api/v1/auth/login", json={"username": "admin_d", "password": "AdminPass123!"}).json()["access_token"]
        yield {"client": client, "tok": tok, **ids}

    test_app.dependency_overrides.clear()
    engine.dispose()


def test_blocks_session_weekdays_events_and_blocked_slots(g10d_env: dict[str, object]) -> None:
    client: TestClient = g10d_env["client"]  # type: ignore[assignment]
    h = {"Authorization": f"Bearer {g10d_env['tok']}"}
    w1_id = g10d_env["w1_id"]
    c1_id = g10d_env["c1_id"]
    s1_id = g10d_env["s1_id"]
    t1_id = g10d_env["t1_id"]

    # Tạo buổi chiều với 2 khối 2 tiết
    afternoon_id = client.post("/api/v1/sessions", json={"name": "Chiều", "order_index": 2}, headers=h).json()["id"]
    b1_resp = client.post(
        "/api/v1/periods",
        json={"session_id": afternoon_id, "index_in_session": 1, "block_size": 2},
        headers=h,
    )
    assert b1_resp.status_code == 201
    assert b1_resp.json()["block_size"] == 2
    b1_id = b1_resp.json()["id"]

    # Bật buổi chiều chỉ học Thứ 2, 4, 6 (tắt Thứ 5)
    for wd, active in [(2, True), (4, True), (5, False), (6, True)]:
        assert client.post(
            "/api/v1/session-weekdays",
            json={"session_id": afternoon_id, "weekday": wd, "is_active": active},
            headers=h,
        ).status_code == 200

    # Xếp vào Thứ 5 chiều -> bị chặn SESSION_WEEKDAY_DISABLED
    r_thu5 = client.post(
        f"/api/v1/school-weeks/{w1_id}/timetable/entries",
        json={"weekday": 5, "period_id": b1_id, "class_id": c1_id, "subject_id": s1_id, "teacher_id": t1_id},
        headers=h,
    )
    assert r_thu5.status_code == 409
    assert any(e["code"] == "SESSION_WEEKDAY_DISABLED" for e in r_thu5.json()["detail"]["hard_errors"])

    # Tạo sự kiện toàn trường "Họp CB" vào Thứ 2 chiều -> bị chặn BLOCKED_BY_EVENT
    ev_resp = client.post(
        "/api/v1/school-events",
        json={"school_week_id": w1_id, "weekday": 2, "period_id": b1_id, "scope": "school", "title": "Họp CB", "is_blocking": True},
        headers=h,
    )
    assert ev_resp.status_code == 201
    r_ev = client.post(
        f"/api/v1/school-weeks/{w1_id}/timetable/entries",
        json={"weekday": 2, "period_id": b1_id, "class_id": c1_id, "subject_id": s1_id, "teacher_id": t1_id},
        headers=h,
    )
    assert r_ev.status_code == 409
    assert any(e["code"] == "BLOCKED_BY_EVENT" for e in r_ev.json()["detail"]["hard_errors"])

    # Tạo ô chặn 'x' cho lớp 12A1 vào Thứ 4 chiều -> bị chặn CLASS_SLOT_BLOCKED
    blk_resp = client.post(
        "/api/v1/class-blocked-slots",
        json={"school_week_id": w1_id, "class_id": c1_id, "weekday": 4, "period_id": b1_id, "reason": "x"},
        headers=h,
    )
    assert blk_resp.status_code == 201
    r_blk = client.post(
        f"/api/v1/school-weeks/{w1_id}/timetable/entries",
        json={"weekday": 4, "period_id": b1_id, "class_id": c1_id, "subject_id": s1_id, "teacher_id": t1_id},
        headers=h,
    )
    assert r_blk.status_code == 409
    assert any(e["code"] == "CLASS_SLOT_BLOCKED" for e in r_blk.json()["detail"]["hard_errors"])

    # Thứ 6 chiều hợp lệ -> 201
    r_ok = client.post(
        f"/api/v1/school-weeks/{w1_id}/timetable/entries",
        json={"weekday": 6, "period_id": b1_id, "class_id": c1_id, "subject_id": s1_id, "teacher_id": t1_id},
        headers=h,
    )
    assert r_ok.status_code == 201

