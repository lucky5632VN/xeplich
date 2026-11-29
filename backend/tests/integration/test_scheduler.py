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
    ClassSubjectRequirement,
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
def scheduler_env(tmp_path: Path) -> Generator[tuple[TestClient, str, int, sessionmaker[Session]], None, None]:
    db_file = tmp_path / "test_scheduler.db"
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
        admin = User(username="admin_sc", password_hash=hash_password("AdminPass123!"), role="admin", is_active=True)
        db.add(admin)

        morning = ScheduleSession(name="Sáng", order_index=1)
        afternoon = ScheduleSession(name="Chiều", order_index=2)
        db.add_all([morning, afternoon])
        db.flush()

        for idx in range(1, 5):
            db.add(Period(session_id=morning.id, index_in_session=idx, start_time=time(7 + idx - 1, 0), end_time=time(7 + idx - 1, 45)))
            db.add(Period(session_id=afternoon.id, index_in_session=idx, start_time=time(13 + idx - 1, 0), end_time=time(13 + idx - 1, 45)))

        t1 = Teacher(code="GV01", full_name="GV Toán", max_periods_per_week=20, max_periods_per_day=5)
        t2 = Teacher(code="GV02", full_name="GV Văn", max_periods_per_week=20, max_periods_per_day=5)
        s1 = Subject(code="TOAN", name="Toán", is_heavy=True)
        s2 = Subject(code="VAN", name="Ngữ văn")
        c1 = SchoolClass(name="6A1", grade="6")
        c2 = SchoolClass(name="6A2", grade="6")
        w1 = SchoolWeek(year=2026, week_number=1, start_date=date(2026, 11, 23), end_date=date(2026, 11, 29))
        db.add_all([t1, t2, s1, s2, c1, c2, w1])
        db.flush()

        db.add_all([
            TeacherSubject(teacher_id=t1.id, subject_id=s1.id),
            TeacherSubject(teacher_id=t2.id, subject_id=s2.id),
            ClassSubjectRequirement(class_id=c1.id, subject_id=s1.id, periods_per_week=4),
            ClassSubjectRequirement(class_id=c1.id, subject_id=s2.id, periods_per_week=4),
            ClassSubjectRequirement(class_id=c2.id, subject_id=s1.id, periods_per_week=4),
            ClassSubjectRequirement(class_id=c2.id, subject_id=s2.id, periods_per_week=4),
            Assignment(class_id=c1.id, subject_id=s1.id, teacher_id=t1.id),
            Assignment(class_id=c1.id, subject_id=s2.id, teacher_id=t2.id),
            Assignment(class_id=c2.id, subject_id=s1.id, teacher_id=t1.id),
            Assignment(class_id=c2.id, subject_id=s2.id, teacher_id=t2.id),
        ])
        db.commit()
        w1_id = w1.id

    with TestClient(test_app) as client:
        token = client.post("/api/v1/auth/login", json={"username": "admin_sc", "password": "AdminPass123!"}).json()["access_token"]
        yield client, token, w1_id, TestingSessionLocal

    test_app.dependency_overrides.clear()
    engine.dispose()


def test_auto_schedule_endpoint_generates_valid_timetable_and_logs_history(
    scheduler_env: tuple[TestClient, str, int, sessionmaker[Session]],
) -> None:
    client, token, w1_id, session_factory = scheduler_env
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.post(
        f"/api/v1/school-weeks/{w1_id}/timetable/auto",
        json={"scope": "both", "timeout_seconds": 15},
        headers=headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] in ("OPTIMAL", "FEASIBLE")
    assert data["created_count"] == 16
    assert data["solve_time_seconds"] < 15.0
    assert data["conflicts"] == []

    with session_factory() as db:
        logs = db.query(TimetableChangeLog).filter(TimetableChangeLog.action == "auto_generate").all()
        assert len(logs) == 1


def test_auto_schedule_calls_conflict_checker_before_saving(
    scheduler_env: tuple[TestClient, str, int, sessionmaker[Session]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, token, w1_id, _ = scheduler_env
    headers = {"Authorization": f"Bearer {token}"}

    call_count = 0
    from app.api.v1 import scheduler as scheduler_module

    original_validate = scheduler_module.validate_candidate

    def _spy_validate(ctx, candidate):  # type: ignore[no-untyped-def]
        nonlocal call_count
        call_count += 1
        return original_validate(ctx, candidate)

    monkeypatch.setattr(scheduler_module, "validate_candidate", _spy_validate)

    resp = client.post(
        f"/api/v1/school-weeks/{w1_id}/timetable/auto",
        json={"scope": "both", "timeout_seconds": 15},
        headers=headers,
    )
    assert resp.status_code == 200
    assert call_count == resp.json()["created_count"] == 16

