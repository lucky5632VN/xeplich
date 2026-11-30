from collections.abc import Generator
from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import Workbook
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import get_db
from app.core.security import hash_password
from app.main import create_app
from app.models import Base, Teacher, TeacherAlias, User


@pytest.fixture()
def alias_env(tmp_path: Path) -> Generator[tuple[TestClient, str, sessionmaker[Session]], None, None]:
    db_file = tmp_path / "test_g10a.db"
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
                username="admin_g10a",
                password_hash=hash_password("AdminPass123!"),
                role="admin",
                is_active=True,
            )
        )
        db.commit()

    with TestClient(test_app) as client:
        token = client.post(
            "/api/v1/auth/login",
            json={"username": "admin_g10a", "password": "AdminPass123!"},
        ).json()["access_token"]
        yield client, token, TestingSessionLocal

    test_app.dependency_overrides.clear()
    engine.dispose()


def test_import_teacher_directory_and_ambiguous_alias_pending_queue(
    alias_env: tuple[TestClient, str, sessionmaker[Session]],
) -> None:
    client, token, session_factory = alias_env
    headers = {"Authorization": f"Bearer {token}"}

    # Tạo Excel danh bạ có 2 GV: HươngL và HươngT cùng có alias ngắn "Hương"
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(["Mã GV", "Họ tên đầy đủ", "Định mức tuần", "Tối đa tiết/ngày", "Alias"])
    ws.append(["HươngL", "Nguyễn Thị Lan Hương", 20, 5, "Hương, HươngL"])
    ws.append(["HươngT", "Trần Thị Thu Hương", 20, 5, "Hương, HươngT"])

    buf = BytesIO()
    wb.save(buf)

    resp = client.post(
        "/api/v1/teacher-aliases/import-directory",
        files={"file": ("directory.xlsx", buf.getvalue(), "application/octet-stream")},
        headers=headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["created_teachers"] == 2
    assert data["created_aliases"] == 2  # HươngL và HươngT mỗi mã 1 GV
    assert data["pending_approvals"] == 1  # Alias "Hương" vào hàng chờ duyệt, không tự gộp

    with session_factory() as db:
        assert db.query(Teacher).count() == 2
        assert db.query(TeacherAlias).filter(TeacherAlias.alias == "Hương").first() is None

    # Xem hàng chờ và duyệt gán "Hương" cho HươngL
    pending = client.get("/api/v1/teacher-aliases/pending", headers=headers).json()
    assert len(pending) == 1
    assert pending[0]["alias"] == "Hương"
    target_t_id = pending[0]["candidate_teacher_ids"][0]

    resolved = client.patch(
        f"/api/v1/teacher-aliases/pending/{pending[0]['id']}",
        json={"status": "approved", "resolved_teacher_id": target_t_id},
        headers=headers,
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "approved"

    aliases = client.get("/api/v1/teacher-aliases", headers=headers).json()
    assert any(a["alias"] == "Hương" and a["teacher_id"] == target_t_id for a in aliases)

