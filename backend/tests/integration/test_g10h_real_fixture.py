from collections.abc import Generator
from datetime import date
from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
import openpyxl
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
    SchoolSessionWeekday,
    SchoolWeek,
    Subject,
    Teacher,
    TeacherAlias,
    TeacherSubject,
    User,
)


@pytest.fixture()
def g10h_env(tmp_path: Path) -> Generator[dict[str, object], None, None]:
    db_file = tmp_path / "test_g10h.db"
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
            username="admin_h",
            password_hash=hash_password("AdminPass123!"),
            role="admin",
            is_active=True,
        )
        t1 = Teacher(
            code="GV01",
            full_name="Giáo viên 01",
            max_periods_per_week=30,
            max_periods_per_day=6,
            is_active=True,
        )
        db.add_all([admin, t1])
        db.flush()
        teacher_user = User(
            username="gv01",
            password_hash=hash_password("TeacherPass123!"),
            role="teacher",
            teacher_id=t1.id,
            is_active=True,
        )
        db.add(teacher_user)
        db.commit()

    with TestClient(app) as client:
        adm_tok = client.post(
            "/api/v1/auth/login",
            json={"username": "admin_h", "password": "AdminPass123!"},
        ).json()["access_token"]
        tch_tok = client.post(
            "/api/v1/auth/login",
            json={"username": "gv01", "password": "TeacherPass123!"},
        ).json()["access_token"]
        yield {
            "client": client,
            "session_local": session_local,
            "admin_headers": {"Authorization": f"Bearer {adm_tok}"},
            "teacher_headers": {"Authorization": f"Bearer {tch_tok}"},
        }

    app.dependency_overrides.clear()
    engine.dispose()


def test_real_like_fixture_import_cpsat_and_versions(g10h_env: dict[str, object]):
    client: TestClient = g10h_env["client"]  # type: ignore[assignment]
    session_local = g10h_env["session_local"]  # type: ignore[assignment]
    admin_headers: dict[str, str] = g10h_env["admin_headers"]  # type: ignore[assignment]
    teacher_headers: dict[str, str] = g10h_env["teacher_headers"]  # type: ignore[assignment]

    with session_local() as db:
        week = SchoolWeek(
            year=2026,
            week_number=13,
            start_date=date(2026, 11, 30),
            end_date=date(2026, 12, 6),
        )
        s_morning = ScheduleSession(name="Sáng", order_index=1)
        s_afternoon = ScheduleSession(name="Chiều", order_index=2)
        db.add_all([week, s_morning, s_afternoon])
        db.flush()

        # Morning: 5 periods/day x 6 days = 30 slots
        for idx in range(1, 6):
            db.add(Period(session_id=s_morning.id, index_in_session=idx, block_size=1))
        for wd in [2, 3, 4, 5, 6, 7]:
            db.add(SchoolSessionWeekday(session_id=s_morning.id, weekday=wd))

        # Afternoon: 2 blocks/day x 3 days (2, 4, 6)
        for idx in range(1, 3):
            db.add(Period(session_id=s_afternoon.id, index_in_session=idx, block_size=2))
        for wd in [2, 4, 6]:
            db.add(SchoolSessionWeekday(session_id=s_afternoon.id, weekday=wd))

        # 4 classes of grade 12
        classes = [SchoolClass(name=n, grade="12", is_active=True) for n in ["12A1", "12A2", "12A3", "12B1"]]
        db.add_all(classes)

        # Subjects (6 subjects x 5 periods = 30 periods per class for morning full-grid)
        s_toan = Subject(code="TOAN", name="Toán", is_heavy=True, is_active=True)
        s_van = Subject(code="VAN", name="Văn", is_heavy=True, is_active=True)
        s_anh = Subject(code="ANH", name="Anh", is_heavy=False, is_active=True)
        s_ly = Subject(code="LY", name="Lý", is_heavy=True, is_active=True)
        s_hoa = Subject(code="HOA", name="Hóa", is_heavy=True, is_active=True)
        s_sinh = Subject(code="SINH", name="Sinh", is_heavy=False, is_active=True)
        subjects = [s_toan, s_van, s_anh, s_ly, s_hoa, s_sinh]
        db.add_all(subjects)
        db.flush()

        # GV01 already exists; create GV02..GV06
        gv01 = db.query(Teacher).filter_by(code="GV01").one()
        teachers = [gv01]
        for i in range(2, 7):
            t = Teacher(
                code=f"GV0{i}",
                full_name=f"Giáo viên 0{i}",
                max_periods_per_week=30,
                max_periods_per_day=6,
                is_active=True,
            )
            db.add(t)
            teachers.append(t)
        db.flush()

        # Alias for GV01
        db.add(TeacherAlias(alias="GV01_ALIAS", teacher_id=gv01.id))

        # Assign 1 teacher per subject across the 4 classes (each teacher = 4 classes * 5 = 20 periods <= 30)
        for idx, subj in enumerate(subjects):
            t = teachers[idx]
            db.add(TeacherSubject(teacher_id=t.id, subject_id=subj.id))
            for cls in classes:
                db.add(Assignment(class_id=cls.id, subject_id=subj.id, teacher_id=t.id))
                db.add(ClassSubjectRequirement(class_id=cls.id, subject_id=subj.id, periods_per_week=5))

        db.commit()
        week_id = week.id

    # 1. Import anonymized afternoon grid (Sinh(A1,2,3), Anh(tất cả 12), x, Họp CB, Đia)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Thứ", "Ca", "12A1", "12A2", "12A3", "12B1"])
    ws.append(["Thứ 2", "1", "Sinh(A1,2,3)-GV01_ALIAS", "Sinh(A1,2,3)-GV01_ALIAS", "x", ""])
    ws.append(["", "2", "Toán-GV01", "Đia-GV02", "Họp CB, cơ quan", ""])
    ws.append(["Thứ 4", "1", "Toán-GV02", "", "", ""])  # multi-teacher conflict for 12A1 Toán
    ws.append(["", "2", "", "", "", "Anh(tất cả 12)-GV03"])
    ws.merge_cells("A2:A3")
    ws.merge_cells("A4:A5")
    buf = BytesIO()
    wb.save(buf)

    imp_res = client.post(
        "/api/v1/excel/import-grid",
        data={"school_week_id": str(week_id), "session_code": "afternoon"},
        files={
            "file": (
                "tkb_chieu_tuan13.xlsx",
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        headers=admin_headers,
    )
    assert imp_res.status_code == 200, imp_res.text
    imp_data = imp_res.json()
    assert imp_data["lesson_groups_created"] == 2  # Sinh(A1,2,3) + Anh(tất cả 12)
    assert imp_data["blocked_slots_created"] == 1
    assert imp_data["events_created"] == 1
    assert len(imp_data["multi_teacher_conflicts"]) == 1
    assert any(p["subject_raw"] == "Đia" and p["issue_type"] == "unmatched_subject" for p in imp_data["pending_items"])

    # 2. Solve morning full-grid (4 classes x 30 slots = 120 entries)
    auto_res = client.post(
        f"/api/v1/school-weeks/{week_id}/timetable/auto",
        json={"scope": "morning", "timeout_seconds": 30, "require_morning_full_grid": True},
        headers=admin_headers,
    )
    assert auto_res.status_code == 200, auto_res.text
    auto_data = auto_res.json()
    assert auto_data["status"] in ("OPTIMAL", "FEASIBLE")
    assert auto_data["kept_locked_count"] == 9
    assert auto_data["created_count"] == 111
    assert len(auto_data["entries"]) == 120
    assert auto_data["conflicts"] == []
    assert auto_data["solve_time_seconds"] < 30.0

    # 3. Repair mode on morning produces 0 diff when already optimal/feasible
    repair_res = client.post(
        f"/api/v1/school-weeks/{week_id}/timetable/auto",
        json={"scope": "morning", "timeout_seconds": 30, "mode": "repair"},
        headers=admin_headers,
    )
    assert repair_res.status_code == 200, repair_res.text
    assert repair_res.json()["status"] in ("OPTIMAL", "FEASIBLE")
    assert repair_res.json()["diff"] == []

    # 4. Version workflow: draft -> teacher sees [], publish v1 -> teacher sees entries, publish v2 -> v1 becomes draft
    v1_res = client.post(f"/api/v1/school-weeks/{week_id}/versions", headers=admin_headers)
    assert v1_res.status_code == 201
    v1_id = v1_res.json()["id"]
    assert v1_res.json()["status"] == "draft"

    t_draft = client.get(f"/api/v1/school-weeks/{week_id}/timetable", headers=teacher_headers)
    assert t_draft.status_code == 200
    assert t_draft.json() == []

    pub1 = client.post(f"/api/v1/timetable-versions/{v1_id}/publish", headers=admin_headers)
    assert pub1.status_code == 200
    assert pub1.json()["status"] == "published"

    t_pub = client.get(f"/api/v1/school-weeks/{week_id}/timetable", headers=teacher_headers)
    assert t_pub.status_code == 200
    assert len(t_pub.json()) > 0

    v2_res = client.post(f"/api/v1/school-weeks/{week_id}/versions", headers=admin_headers)
    assert v2_res.status_code == 201
    v2_id = v2_res.json()["id"]
    pub2 = client.post(f"/api/v1/timetable-versions/{v2_id}/publish", headers=admin_headers)
    assert pub2.status_code == 200

    versions = client.get(f"/api/v1/school-weeks/{week_id}/versions", headers=admin_headers).json()
    published_versions = [v for v in versions if v["status"] == "published"]
    assert len(published_versions) == 1
    assert published_versions[0]["id"] == v2_id
