from collections.abc import Generator
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import get_db
from app.core.security import hash_password
from app.main import create_app
from app.models import (
    AfternoonRequest,
    Base,
    Period,
    ScheduleSession,
    SchoolClass,
    SchoolWeek,
    SchoolWeekAssignment,
    SchoolWeekClassRequirement,
    Subject,
    Teacher,
    TimetableEntry,
    User,
)


@pytest.fixture()
def g12a_env(tmp_path: Path) -> Generator[dict[str, object], None, None]:
    db_file = tmp_path / "test_g12a.db"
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
            username="admin_12a",
            password_hash=hash_password("AdminPass123!"),
            role="admin",
            is_active=True,
        )
        db.add(admin)
        db.commit()

    with TestClient(app) as client:
        tok = client.post(
            "/api/v1/auth/login",
            json={"username": "admin_12a", "password": "AdminPass123!"},
        ).json()["access_token"]
        yield {
            "client": client,
            "session_local": session_local,
            "headers": {"Authorization": f"Bearer {tok}"},
        }

    app.dependency_overrides.clear()
    engine.dispose()


def test_g12a_db_constraints_and_weekly_config_apis(g12a_env: dict[str, object]):
    client: TestClient = g12a_env["client"]  # type: ignore[assignment]
    session_local = g12a_env["session_local"]  # type: ignore[assignment]
    headers: dict[str, str] = g12a_env["headers"]  # type: ignore[assignment]

    with session_local() as db:
        w1 = SchoolWeek(year=2026, week_number=14, start_date=date(2026, 12, 7), end_date=date(2026, 12, 13))
        w2 = SchoolWeek(year=2026, week_number=15, start_date=date(2026, 12, 14), end_date=date(2026, 12, 20))
        sess = ScheduleSession(name="Sáng", order_index=1)
        c1 = SchoolClass(name="10A1", grade="10", is_active=True)
        c2 = SchoolClass(name="10A2", grade="10", is_active=True)
        s_tnhn = Subject(code="TNHN", name="TN-HN", allow_multi_class_same_slot=True, is_active=True)
        s_toan = Subject(code="TOAN", name="Toán", auto_schedule=True, is_active=True)
        t1 = Teacher(code="GV01", full_name="Giáo viên 01", max_periods_per_week=20, max_periods_per_day=5, is_active=True)
        t2 = Teacher(code="GV02", full_name="Giáo viên 02", max_periods_per_week=20, max_periods_per_day=5, is_active=True)
        db.add_all([w1, w2, sess, c1, c2, s_tnhn, s_toan, t1, t2])
        db.flush()
        p1 = Period(session_id=sess.id, index_in_session=1, block_size=1)
        db.add(p1)
        db.commit()
        ids = {
            "w1": w1.id, "w2": w2.id, "c1": c1.id, "c2": c2.id,
            "s_tnhn": s_tnhn.id, "s_toan": s_toan.id, "t1": t1.id, "t2": t2.id, "p1": p1.id,
        }

    # 1. DB constraint: TimetableEntry allow_multi_class_slot=True allows same teacher at (2,1) for 2 classes
    with session_local() as db:
        db.add(TimetableEntry(
            school_week_id=ids["w1"], weekday=2, period_id=ids["p1"],
            class_id=ids["c1"], subject_id=ids["s_tnhn"], teacher_id=ids["t1"],
            allow_multi_class_slot=True,
        ))
        db.add(TimetableEntry(
            school_week_id=ids["w1"], weekday=2, period_id=ids["p1"],
            class_id=ids["c2"], subject_id=ids["s_tnhn"], teacher_id=ids["t1"],
            allow_multi_class_slot=True,
        ))
        db.commit()

    # Negative periods in SchoolWeekClassRequirement -> IntegrityError
    with session_local() as db:
        db.add(SchoolWeekClassRequirement(
            school_week_id=ids["w1"], class_id=ids["c1"], subject_id=ids["s_toan"],
            periods=-1, block_size=1, session="morning", kind="normal",
        ))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

    # 2. API: class-requirements + copy-from-week
    r1 = client.put(
        f"/api/v1/school-weeks/{ids['w1']}/class-requirements",
        json=[{"class_id": ids["c1"], "subject_id": ids["s_toan"], "periods": 4, "block_size": 1, "session": "morning", "kind": "normal"}],
        headers=headers,
    )
    assert r1.status_code == 200
    assert r1.json()[0]["periods"] == 4

    rcopy = client.post(
        f"/api/v1/school-weeks/{ids['w2']}/class-requirements/copy-from/{ids['w1']}",
        headers=headers,
    )
    assert rcopy.status_code == 200
    assert rcopy.json()[0]["school_week_id"] == ids["w2"]
    assert rcopy.json()[0]["periods"] == 4

    # 3. API: multi-teacher weekly assignments & different teachers across w1 vs w2
    ra1 = client.put(
        f"/api/v1/school-weeks/{ids['w1']}/assignments",
        json=[
            {"class_id": ids["c1"], "subject_id": ids["s_toan"], "teacher_id": ids["t1"], "periods_quota": 2},
            {"class_id": ids["c1"], "subject_id": ids["s_toan"], "teacher_id": ids["t2"], "periods_quota": None},
        ],
        headers=headers,
    )
    assert ra1.status_code == 200
    assert len(ra1.json()) == 2

    ra2 = client.put(
        f"/api/v1/school-weeks/{ids['w2']}/assignments",
        json=[{"class_id": ids["c1"], "subject_id": ids["s_toan"], "teacher_id": ids["t2"], "periods_quota": 4}],
        headers=headers,
    )
    assert ra2.status_code == 200
    assert len(client.get(f"/api/v1/school-weeks/{ids['w1']}/assignments", headers=headers).json()) == 2

    # 4. API: teacher-rules, school-week-rules, afternoon-requests
    tr = client.put(
        f"/api/v1/school-weeks/{ids['w1']}/teacher-rules",
        json=[{"teacher_id": ids["t1"], "max_per_day": 4, "max_per_week": 18, "max_consecutive": None}],
        headers=headers,
    )
    assert tr.status_code == 200

    sr = client.put(
        f"/api/v1/school-weeks/{ids['w1']}/rules",
        json=[{"rule_key": "max_consecutive_default", "value": 3, "scope_type": "school"}],
        headers=headers,
    )
    assert sr.status_code == 200

    ar = client.post(
        f"/api/v1/school-weeks/{ids['w1']}/afternoon-requests",
        json={"class_id": ids["c1"], "subject_id": ids["s_toan"], "periods": 2, "block_size": 2, "kind": "makeup", "note": "Bù 2"},
        headers=headers,
    )
    assert ar.status_code == 201
    assert ar.json()["kind"] == "makeup"

