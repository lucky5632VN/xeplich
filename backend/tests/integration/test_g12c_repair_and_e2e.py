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
def g12c_env(tmp_path: Path) -> Generator[dict[str, object], None, None]:
    db_file = tmp_path / "test_g12c.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _set_fk(dbapi_connection, _):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    session_local = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    app = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        db = session_local()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with session_local() as db:
        admin = User(
            username="admin_12c",
            password_hash=hash_password("AdminPass123!"),
            role="admin",
            is_active=True,
        )
        db.add(admin)
        db.commit()

    with TestClient(app) as client:
        tok = client.post(
            "/api/v1/auth/login",
            json={"username": "admin_12c", "password": "AdminPass123!"},
        ).json()["access_token"]
        yield {
            "client": client,
            "session_local": session_local,
            "headers": {"Authorization": f"Bearer {tok}"},
        }

    app.dependency_overrides.clear()
    engine.dispose()


def test_g12c_e2e_weekly_requirements_manual_lock_auto_event_and_repair(
    g12c_env: dict[str, object],
):
    client: TestClient = g12c_env["client"]  # type: ignore[assignment]
    session_local = g12c_env["session_local"]  # type: ignore[assignment]
    headers: dict[str, str] = g12c_env["headers"]  # type: ignore[assignment]

    with session_local() as db:
        week = SchoolWeek(year=2026, week_number=14, start_date=date(2026, 12, 7), end_date=date(2026, 12, 13))
        sess = ScheduleSession(name="Sáng", order_index=1)
        c1 = SchoolClass(name="10A1", grade="10", is_active=True)
        s_toan = Subject(code="TOAN", name="Toán", is_heavy=True, auto_schedule=True, is_active=True)
        s_gdtc = Subject(code="GDTC", name="GDTC", is_heavy=False, auto_schedule=False, is_active=True)
        t1 = Teacher(code="GV01", full_name="Giáo viên 01", max_periods_per_week=20, max_periods_per_day=5, is_active=True)
        t2 = Teacher(code="GV02", full_name="Giáo viên 02", max_periods_per_week=20, max_periods_per_day=5, is_active=True)
        db.add_all([week, sess, c1, s_toan, s_gdtc, t1, t2])
        db.flush()
        p1 = Period(session_id=sess.id, index_in_session=1, block_size=1)
        p2 = Period(session_id=sess.id, index_in_session=2, block_size=1)
        db.add_all([p1, p2])
        db.flush()
        db.add_all([
            TeacherSubject(teacher_id=t1.id, subject_id=s_toan.id),
            TeacherSubject(teacher_id=t2.id, subject_id=s_gdtc.id),
        ])
        db.commit()
        ids = {
            "w": week.id, "c1": c1.id, "s_toan": s_toan.id, "s_gdtc": s_gdtc.id,
            "t1": t1.id, "t2": t2.id, "p1": p1.id, "p2": p2.id,
        }

    # 1. Nhập yêu cầu tuần (Toán 2 tiết, GDTC 1 tiết; sức chứa 2 ngày x 2 tiết = 4 -> còn 1 ô trống)
    req_res = client.put(
        f"/api/v1/school-weeks/{ids['w']}/class-requirements",
        json=[
            {"class_id": ids["c1"], "subject_id": ids["s_toan"], "periods": 2, "block_size": 1, "session": "morning", "kind": "normal"},
            {"class_id": ids["c1"], "subject_id": ids["s_gdtc"], "periods": 1, "block_size": 1, "session": "morning", "kind": "normal"},
        ],
        headers=headers,
    )
    assert req_res.status_code == 200

    # 2. Nhập phân công tuần
    asg_res = client.put(
        f"/api/v1/school-weeks/{ids['w']}/assignments",
        json=[
            {"class_id": ids["c1"], "subject_id": ids["s_toan"], "teacher_id": ids["t1"]},
            {"class_id": ids["c1"], "subject_id": ids["s_gdtc"], "teacher_id": ids["t2"]},
        ],
        headers=headers,
    )
    assert asg_res.status_code == 200

    # 3. Xếp tay và khoá môn phụ GDTC vào Thứ 2 Tiết 1
    lock_res = client.post(
        f"/api/v1/school-weeks/{ids['w']}/timetable/entries",
        json={
            "weekday": 2, "period_id": ids["p1"],
            "class_id": ids["c1"], "subject_id": ids["s_gdtc"], "teacher_id": ids["t2"],
            "is_locked": True,
        },
        headers=headers,
    )
    assert lock_res.status_code == 201

    # 4. Xếp tự động buổi sáng (lưới 4 ô, tổng 3 tiết -> 1 ô trống hợp lệ)
    auto_res = client.post(
        f"/api/v1/school-weeks/{ids['w']}/timetable/auto",
        json={"scope": "morning", "timeout_seconds": 15, "require_morning_full_grid": False},
        headers=headers,
    )
    assert auto_res.status_code == 200, auto_res.text
    auto_data = auto_res.json()
    assert auto_data["status"] in ("OPTIMAL", "FEASIBLE")
    assert auto_data["created_count"] == 2
    assert auto_data["kept_locked_count"] == 1

    # 5. Thêm sự kiện chặn toàn trường vào một ô Toán vừa được xếp
    toan_entry = next(e for e in auto_data["entries"] if e["subject_id"] == ids["s_toan"])
    ev_res = client.post(
        "/api/v1/school-events",
        json={
            "school_week_id": ids["w"],
            "weekday": toan_entry["weekday"],
            "period_id": toan_entry["period_id"],
            "scope": "school",
            "title": "Hoạt động ngoài trời",
            "is_blocking": True,
        },
        headers=headers,
    )
    assert ev_res.status_code in (200, 201), ev_res.text

    # 6. Chạy repair -> chỉ ô bị chặn đổi sang ô trống, ô Toán còn lại giữ nguyên
    rep_res = client.post(
        f"/api/v1/school-weeks/{ids['w']}/timetable/auto",
        json={"scope": "morning", "timeout_seconds": 15, "mode": "repair"},
        headers=headers,
    )
    assert rep_res.status_code == 200, rep_res.text
    rep_data = rep_res.json()
    assert rep_data["status"] in ("OPTIMAL", "FEASIBLE")
    assert len(rep_data["diff"]) == 2  # 1 removed (blocked slot) + 1 added (empty slot)
    assert not any(
        e["weekday"] == toan_entry["weekday"] and e["period_id"] == toan_entry["period_id"]
        for e in rep_data["entries"]
    )

    with session_local() as db:
        logs = db.query(TimetableChangeLog).filter_by(school_week_id=ids["w"]).all()
        assert any(lg.action == "repair" for lg in logs)
