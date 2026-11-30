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
    User,
)


@pytest.fixture()
def g10e_env(tmp_path: Path) -> Generator[dict[str, object], None, None]:
    db_file = tmp_path / "test_g10e.db"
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
        admin = User(username="admin_e", password_hash=hash_password("AdminPass123!"), role="admin", is_active=True)
        t1 = Teacher(code="GV01", full_name="GV Sinh", max_periods_per_week=20, max_periods_per_day=5)
        t2 = Teacher(code="GV02", full_name="GV Toán", max_periods_per_week=20, max_periods_per_day=5)
        s_sinh = Subject(code="SINH", name="Sinh học")
        s_toan = Subject(code="TOAN", name="Toán")
        c1 = SchoolClass(name="12A1", grade="12")
        c2 = SchoolClass(name="12A2", grade="12")
        c3 = SchoolClass(name="12A3", grade="12")
        sess = ScheduleSession(name="Chiều", order_index=2)
        w1 = SchoolWeek(year=2026, week_number=13, start_date=date(2026, 11, 23), end_date=date(2026, 11, 29))
        db.add_all([admin, t1, t2, s_sinh, s_toan, c1, c2, c3, sess, w1])
        db.flush()
        p1 = Period(session_id=sess.id, index_in_session=1, block_size=2)
        db.add(p1)
        db.add(TeacherSubject(teacher_id=t2.id, subject_id=s_toan.id))
        db.add(Assignment(class_id=c1.id, subject_id=s_toan.id, teacher_id=t2.id))
        db.commit()
        ids = {
            "t1_id": t1.id, "t2_id": t2.id, "s_sinh_id": s_sinh.id, "s_toan_id": s_toan.id,
            "c1_id": c1.id, "c2_id": c2.id, "c3_id": c3.id, "p1_id": p1.id, "w1_id": w1.id,
        }

    with TestClient(test_app) as client:
        tok = client.post("/api/v1/auth/login", json={"username": "admin_e", "password": "AdminPass123!"}).json()["access_token"]
        yield {"client": client, "tok": tok, **ids}

    test_app.dependency_overrides.clear()
    engine.dispose()


def test_lesson_group_occupies_teacher_and_all_classes_and_counts_once_in_stats(
    g10e_env: dict[str, object],
) -> None:
    client: TestClient = g10e_env["client"]  # type: ignore[assignment]
    h = {"Authorization": f"Bearer {g10e_env['tok']}"}
    w1_id = g10e_env["w1_id"]
    p1_id = g10e_env["p1_id"]
    t1_id = g10e_env["t1_id"]
    t2_id = g10e_env["t2_id"]
    c1_id = g10e_env["c1_id"]
    c2_id = g10e_env["c2_id"]
    c3_id = g10e_env["c3_id"]

    # Tạo buổi nhóm Sinh(12A1, 12A2, 12A3) cho GV1 vào Thứ 2 chiều khối 1 (2 tiết)
    grp_resp = client.post(
        "/api/v1/lesson-groups",
        json={
            "school_week_id": w1_id,
            "weekday": 2,
            "period_id": p1_id,
            "teacher_id": t1_id,
            "subject_id": g10e_env["s_sinh_id"],
            "kind": "exam_prep",
            "class_ids": [c1_id, c2_id, c3_id],
        },
        headers=h,
    )
    assert grp_resp.status_code == 201
    assert len(grp_resp.json()["class_ids"]) == 3

    # Thử xếp Toán cho 12A1 (GV2) cùng tiết đó -> bị chặn CLASS_CONFLICT vì 12A1 đã nằm trong nhóm
    conflict = client.post(
        f"/api/v1/school-weeks/{w1_id}/timetable/entries",
        json={
            "weekday": 2,
            "period_id": p1_id,
            "class_id": c1_id,
            "subject_id": g10e_env["s_toan_id"],
            "teacher_id": t2_id,
        },
        headers=h,
    )
    assert conflict.status_code == 409
    assert any(e["code"] == "CLASS_CONFLICT" for e in conflict.json()["detail"]["hard_errors"])

    # Thống kê GV1 tính đến cuối tuần: buổi nhóm 3 lớp × khối 2 tiết = 1 buổi, 2 tiết
    stats = client.get(f"/api/v1/stats/teachers/{t1_id}?as_of=2026-11-29", headers=h).json()
    assert stats["taught_sessions_to_date"] == 1
    assert stats["taught_periods_to_date"] == 2

