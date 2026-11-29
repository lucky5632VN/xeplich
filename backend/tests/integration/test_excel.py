from collections.abc import Generator
from datetime import date
from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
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
    TimetableEntry,
    User,
)


@pytest.fixture()
def excel_env(tmp_path: Path) -> Generator[tuple[TestClient, str, sessionmaker[Session]], None, None]:
    db_file = tmp_path / "test_excel.db"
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
        db.add(
            User(
                username="admin_xl",
                password_hash=hash_password("AdminPass123!"),
                role="admin",
                is_active=True,
            )
        )
        db.commit()

    with TestClient(test_app) as client:
        token = client.post(
            "/api/v1/auth/login",
            json={"username": "admin_xl", "password": "AdminPass123!"},
        ).json()["access_token"]
        yield client, token, TestingSessionLocal

    test_app.dependency_overrides.clear()
    engine.dispose()


def _wb_to_bytes(wb: Workbook) -> bytes:
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_excel_template_dry_run_import_errors_and_export(
    excel_env: tuple[TestClient, str, sessionmaker[Session]],
) -> None:
    client, token, session_factory = excel_env
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Tải template
    tpl = client.get("/api/v1/excel/template/teachers", headers=headers)
    assert tpl.status_code == 200
    wb_tpl = load_workbook(BytesIO(tpl.content))
    assert wb_tpl.active is not None

    # 2. Import file có lỗi -> báo đúng dòng và không import một phần
    wb_err = Workbook()
    ws_err = wb_err.active
    assert ws_err is not None
    ws_err.append(["Mã GV", "Họ tên", "Định mức tuần", "Tối đa tiết/ngày"])
    ws_err.append(["GV01", "Nguyễn Văn Hợp Lệ", 20, 5])
    ws_err.append(["GV02", "", 20, 5])  # Lỗi dòng 3: thiếu họ tên

    err_resp = client.post(
        "/api/v1/excel/import/teachers",
        files={"file": ("teachers_err.xlsx", _wb_to_bytes(wb_err), "application/octet-stream")},
        headers=headers,
    )
    assert err_resp.status_code == 200
    err_data = err_resp.json()
    assert err_data["error_count"] == 1
    assert err_data["imported_count"] == 0
    assert err_data["errors"][0]["row_number"] == 3

    # 3. Import hợp lệ với dry_run=true -> chưa ghi DB, rồi dry_run=false -> ghi DB
    wb_ok = Workbook()
    ws_ok = wb_ok.active
    assert ws_ok is not None
    ws_ok.append(["Mã GV", "Họ tên", "Định mức tuần", "Tối đa tiết/ngày"])
    ws_ok.append(["GV01", "Nguyễn Văn A", 20, 5])
    ok_bytes = _wb_to_bytes(wb_ok)

    dry_resp = client.post(
        "/api/v1/excel/import/teachers?dry_run=true",
        files={"file": ("teachers.xlsx", ok_bytes, "application/octet-stream")},
        headers=headers,
    )
    assert dry_resp.status_code == 200
    assert dry_resp.json()["valid_count"] == 1
    assert dry_resp.json()["imported_count"] == 0

    real_resp = client.post(
        "/api/v1/excel/import/teachers?dry_run=false",
        files={"file": ("teachers.xlsx", ok_bytes, "application/octet-stream")},
        headers=headers,
    )
    assert real_resp.status_code == 200
    assert real_resp.json()["imported_count"] == 1

    # 4. Export TKB ra Excel
    with session_factory() as db:
        t1 = db.query(Teacher).filter(Teacher.code == "GV01").one()
        s1 = Subject(code="TOAN", name="Toán")
        c1 = SchoolClass(name="6A1", grade="6")
        morning = ScheduleSession(name="Sáng", order_index=1)
        w1 = SchoolWeek(year=2026, week_number=1, start_date=date(2026, 11, 23), end_date=date(2026, 11, 29))
        db.add_all([s1, c1, morning, w1])
        db.flush()
        p1 = Period(session_id=morning.id, index_in_session=1)
        db.add(p1)
        db.flush()
        db.add(
            TimetableEntry(
                school_week_id=w1.id,
                weekday=2,
                period_id=p1.id,
                class_id=c1.id,
                subject_id=s1.id,
                teacher_id=t1.id,
            )
        )
        db.commit()
        w1_id = w1.id

    exp_class = client.get(f"/api/v1/excel/export/school-weeks/{w1_id}/timetable?by=class", headers=headers)
    assert exp_class.status_code == 200
    wb_out = load_workbook(BytesIO(exp_class.content))
    assert "6A1" in wb_out.sheetnames

    exp_teacher = client.get(f"/api/v1/excel/export/school-weeks/{w1_id}/timetable?by=teacher", headers=headers)
    assert exp_teacher.status_code == 200
    wb_out_t = load_workbook(BytesIO(exp_teacher.content))
    assert len(wb_out_t.sheetnames) == 1

