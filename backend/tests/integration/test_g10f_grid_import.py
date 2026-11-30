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
    Base,
    Period,
    ScheduleSession,
    SchoolClass,
    SchoolWeek,
    Subject,
    Teacher,
    User,
)


@pytest.fixture()
def g10f_env(tmp_path: Path) -> Generator[dict[str, object], None, None]:
    db_file = tmp_path / "test_g10f.db"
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
            username="admin",
            password_hash=hash_password("admin123"),
            role="admin",
            is_active=True,
        )
        db.add(admin)
        db.commit()

    with TestClient(app) as client:
        login = client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "admin123"},
        )
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        yield {"client": client, "session_local": session_local, "headers": headers}

    engine.dispose()


def test_import_grid_endpoint_handles_groups_blocked_events_and_pending_queue(
    g10f_env: dict[str, object],
):
    client: TestClient = g10f_env["client"]  # type: ignore[assignment]
    session_local = g10f_env["session_local"]  # type: ignore[assignment]
    headers: dict[str, str] = g10f_env["headers"]  # type: ignore[assignment]

    with session_local() as db:
        week = SchoolWeek(
            year=2026,
            week_number=13,
            start_date=date(2026, 11, 30),
            end_date=date(2026, 12, 6),
        )
        session = ScheduleSession(name="Chiều", order_index=2)
        db.add_all([week, session])
        db.flush()

        p1 = Period(session_id=session.id, index_in_session=1, block_size=2)
        p2 = Period(session_id=session.id, index_in_session=2, block_size=2)
        db.add_all([p1, p2])

        c1 = SchoolClass(name="12A1", grade="12", is_active=True)
        c2 = SchoolClass(name="12A2", grade="12", is_active=True)
        c3 = SchoolClass(name="12A3", grade="12", is_active=True)
        s_sinh = Subject(code="SINH", name="Sinh", is_active=True)
        s_toan = Subject(code="TOAN", name="Toán", is_active=True)
        s_dia = Subject(code="DIA", name="Địa", is_active=True)
        t1 = Teacher(
            code="GV01",
            full_name="Nguyễn Văn A",
            max_periods_per_week=20,
            max_periods_per_day=5,
            is_active=True,
        )
        t2 = Teacher(
            code="GV02",
            full_name="Trần Thị B",
            max_periods_per_week=20,
            max_periods_per_day=5,
            is_active=True,
        )
        db.add_all([c1, c2, c3, s_sinh, s_toan, s_dia, t1, t2])
        db.commit()
        week_id = week.id
        dia_id = s_dia.id

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Thứ", "Ca", "12A1", "12A2", "12A3"])
    ws.append(["Thứ 2", "1", "Sinh(A1,2,3)-GV01", "Sinh(A1,2,3)-GV01", "x"])
    ws.append(["", "2", "Toán-GV01", "Đia-GV02", "Họp CB"])
    ws.append(["Thứ 3", "1", "Toán-GV02", "", ""])
    ws.merge_cells("A2:A3")

    buf = BytesIO()
    wb.save(buf)

    res = client.post(
        "/api/v1/excel/import-grid",
        data={"school_week_id": str(week_id), "session_code": "afternoon"},
        files={
            "file": (
                "tkb_chieu.xlsx",
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        headers=headers,
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["parsed_classes"] == ["12A1", "12A2", "12A3"]
    assert data["lesson_groups_created"] == 1
    assert data["blocked_slots_created"] == 1
    assert data["events_created"] == 1
    assert data["entries_created"] == 5
    assert len(data["multi_teacher_conflicts"]) == 1
    assert data["pending_items_created"] == 2

    pending_res = client.get(
        f"/api/v1/import-pending?school_week_id={week_id}",
        headers=headers,
    )
    assert pending_res.status_code == 200
    items = pending_res.json()
    assert len(items) == 2
    dia_item = next(i for i in items if i["subject_raw"] == "Đia")
    assert dia_item["issue_type"] == "unmatched_subject"
    assert dia_item["status"] == "pending"

    patch_res = client.patch(
        f"/api/v1/import-pending/{dia_item['id']}",
        json={"status": "resolved", "resolved_subject_id": dia_id},
        headers=headers,
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["status"] == "resolved"
    assert patch_res.json()["resolved_subject_id"] == dia_id
