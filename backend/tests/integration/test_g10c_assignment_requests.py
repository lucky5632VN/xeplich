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
    Period,
    ScheduleSession,
    SchoolClass,
    SchoolWeek,
    Subject,
    Teacher,
    TeacherSubject,
    TimetableChangeLog,
    User,
)


@pytest.fixture()
def g10c_env(tmp_path: Path) -> Generator[dict[str, object], None, None]:
    db_file = tmp_path / "test_g10c.db"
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
        t1 = Teacher(code="GV01", full_name="GV Cũ", max_periods_per_week=20, max_periods_per_day=5)
        t2 = Teacher(code="GV02", full_name="GV Mới", max_periods_per_week=20, max_periods_per_day=5)
        db.add_all([t1, t2])
        db.flush()

        admin = User(username="admin_c", password_hash=hash_password("AdminPass123!"), role="admin", is_active=True)
        u_t1 = User(username="gv1_c", password_hash=hash_password("TeacherPass123!"), role="teacher", teacher_id=t1.id, is_active=True)
        db.add_all([admin, u_t1])

        s1 = Subject(code="TOAN", name="Toán")
        c1 = SchoolClass(name="10A1", grade="10")
        sess = ScheduleSession(name="Sáng", order_index=1)
        w1 = SchoolWeek(year=2026, week_number=1, start_date=date(2026, 11, 23), end_date=date(2026, 11, 29))
        w2 = SchoolWeek(year=2026, week_number=2, start_date=date(2026, 11, 30), end_date=date(2026, 12, 6))
        db.add_all([s1, c1, sess, w1, w2])
        db.flush()

        p1 = Period(session_id=sess.id, index_in_session=1)
        db.add(p1)
        db.add_all([
            TeacherSubject(teacher_id=t1.id, subject_id=s1.id),
            TeacherSubject(teacher_id=t2.id, subject_id=s1.id),
            Assignment(class_id=c1.id, subject_id=s1.id, teacher_id=t1.id),
        ])
        db.commit()
        ids = {
            "t1_id": t1.id, "t2_id": t2.id, "s1_id": s1.id, "c1_id": c1.id,
            "w1_id": w1.id, "w2_id": w2.id, "p1_id": p1.id,
        }

    with TestClient(test_app) as client:
        admin_tok = client.post("/api/v1/auth/login", json={"username": "admin_c", "password": "AdminPass123!"}).json()["access_token"]
        t1_tok = client.post("/api/v1/auth/login", json={"username": "gv1_c", "password": "TeacherPass123!"}).json()["access_token"]
        yield {"client": client, "admin_tok": admin_tok, "t1_tok": t1_tok, "sf": TestingSessionLocal, **ids}

    test_app.dependency_overrides.clear()
    engine.dispose()


def test_assignment_request_pending_approved_and_effective_week(g10c_env: dict[str, object]) -> None:
    client: TestClient = g10c_env["client"]  # type: ignore[assignment]
    sf: sessionmaker[Session] = g10c_env["sf"]  # type: ignore[assignment]
    admin_h = {"Authorization": f"Bearer {g10c_env['admin_tok']}"}
    t1_h = {"Authorization": f"Bearer {g10c_env['t1_tok']}"}

    # 1. GV gửi yêu cầu đổi từ GV1 -> GV2 có hiệu lực từ tuần 2
    req_resp = client.post(
        "/api/v1/assignment-requests",
        json={
            "class_id": g10c_env["c1_id"],
            "subject_id": g10c_env["s1_id"],
            "to_teacher_id": g10c_env["t2_id"],
            "effective_week_id": g10c_env["w2_id"],
            "reason": "Điều chỉnh chuyên môn",
        },
        headers=t1_h,
    )
    assert req_resp.status_code == 201
    req_id = req_resp.json()["id"]
    assert req_resp.json()["status"] == "pending"

    # Khi chưa duyệt: assignments vẫn là GV1
    assigns = client.get("/api/v1/assignments", headers=admin_h).json()
    assert assigns[0]["teacher_id"] == g10c_env["t1_id"]

    # 2. Admin duyệt yêu cầu
    decided = client.patch(
        f"/api/v1/assignment-requests/{req_id}",
        json={"status": "approved"},
        headers=admin_h,
    )
    assert decided.status_code == 200
    assert decided.json()["status"] == "approved"
    assert decided.json()["decided_by"] is not None

    # Phân công chính thức cập nhật sang GV2 & có log lịch sử
    assigns_after = client.get("/api/v1/assignments", headers=admin_h).json()
    assert assigns_after[0]["teacher_id"] == g10c_env["t2_id"]
    with sf() as db:
        assert db.query(TimetableChangeLog).filter(TimetableChangeLog.action == "assignment_change_approved").count() == 1

    # Tuần 1 (trước tuần hiệu lực) vẫn xếp cho GV1 được, tuần 2 xếp cho GV2
    r_w1 = client.post(
        f"/api/v1/school-weeks/{g10c_env['w1_id']}/timetable/entries",
        json={"weekday": 2, "period_id": g10c_env["p1_id"], "class_id": g10c_env["c1_id"], "subject_id": g10c_env["s1_id"], "teacher_id": g10c_env["t1_id"]},
        headers=admin_h,
    )
    assert r_w1.status_code == 201
    r_w2 = client.post(
        f"/api/v1/school-weeks/{g10c_env['w2_id']}/timetable/entries",
        json={"weekday": 2, "period_id": g10c_env["p1_id"], "class_id": g10c_env["c1_id"], "subject_id": g10c_env["s1_id"], "teacher_id": g10c_env["t2_id"]},
        headers=admin_h,
    )
    assert r_w2.status_code == 201

