from collections.abc import Generator
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import get_db
from app.core.security import hash_password
from app.main import create_app
from app.models import Assignment, Base, SchoolClass, Subject, Teacher, User


@pytest.fixture()
def crud_env(
    tmp_path: Path,
) -> Generator[tuple[TestClient, str, str, sessionmaker[Session]], None, None]:
    db_file = tmp_path / "test_crud_teachers.db"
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
        admin = User(
            username="admin_crud",
            password_hash=hash_password("AdminPass123!"),
            role="admin",
            is_active=True,
        )
        teacher_user = User(
            username="teacher_crud",
            password_hash=hash_password("TeacherPass123!"),
            role="teacher",
            is_active=True,
        )
        db.add_all([admin, teacher_user])
        db.commit()

    with TestClient(test_app) as client:
        admin_token = client.post(
            "/api/v1/auth/login",
            json={"username": "admin_crud", "password": "AdminPass123!"},
        ).json()["access_token"]
        teacher_token = client.post(
            "/api/v1/auth/login",
            json={"username": "teacher_crud", "password": "TeacherPass123!"},
        ).json()["access_token"]
        yield client, admin_token, teacher_token, TestingSessionLocal

    test_app.dependency_overrides.clear()
    engine.dispose()


def test_teachers_crud_and_permissions(
    crud_env: tuple[TestClient, str, str, sessionmaker[Session]],
) -> None:
    client, admin_token, teacher_token, _ = crud_env
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    teacher_headers = {"Authorization": f"Bearer {teacher_token}"}

    # Teacher không được tạo GV -> 403
    forbidden = client.post(
        "/api/v1/teachers",
        json={
            "code": "GV01",
            "full_name": "Nguyễn Văn A",
            "max_periods_per_week": 20,
            "max_periods_per_day": 5,
        },
        headers=teacher_headers,
    )
    assert forbidden.status_code == 403

    # Admin tạo GV -> 201
    created = client.post(
        "/api/v1/teachers",
        json={
            "code": "GV01",
            "full_name": "Nguyễn Văn A",
            "max_periods_per_week": 20,
            "max_periods_per_day": 5,
        },
        headers=admin_headers,
    )
    assert created.status_code == 201
    teacher_id = created.json()["id"]

    # Trùng mã GV -> 409
    dup = client.post(
        "/api/v1/teachers",
        json={
            "code": "GV01",
            "full_name": "Trùng Mã",
            "max_periods_per_week": 18,
            "max_periods_per_day": 4,
        },
        headers=admin_headers,
    )
    assert dup.status_code == 409

    # Teacher được xem danh sách & chi tiết
    lst = client.get("/api/v1/teachers", headers=teacher_headers)
    assert lst.status_code == 200
    assert len(lst.json()) == 1

    detail = client.get(f"/api/v1/teachers/{teacher_id}", headers=teacher_headers)
    assert detail.status_code == 200
    assert detail.json()["code"] == "GV01"

    # Admin cập nhật ngừng hoạt động
    patched = client.patch(
        f"/api/v1/teachers/{teacher_id}",
        json={"is_active": False},
        headers=admin_headers,
    )
    assert patched.status_code == 200
    assert patched.json()["is_active"] is False

    # Admin xoá GV khi chưa có tham chiếu -> 204
    deleted = client.delete(f"/api/v1/teachers/{teacher_id}", headers=admin_headers)
    assert deleted.status_code == 204


def test_delete_teacher_and_subject_with_references_returns_409(
    crud_env: tuple[TestClient, str, str, sessionmaker[Session]],
) -> None:
    client, admin_token, _, session_factory = crud_env
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    t_id = client.post(
        "/api/v1/teachers",
        json={
            "code": "GV02",
            "full_name": "Trần Thị B",
            "max_periods_per_week": 18,
            "max_periods_per_day": 5,
        },
        headers=admin_headers,
    ).json()["id"]
    s_id = client.post(
        "/api/v1/subjects",
        json={"code": "TOAN", "name": "Toán", "is_heavy": True},
        headers=admin_headers,
    ).json()["id"]

    # Gán GV - Môn
    link = client.post(
        "/api/v1/teacher-subjects",
        json={"teacher_id": t_id, "subject_id": s_id},
        headers=admin_headers,
    )
    assert link.status_code == 201

    # Tạo lớp và phân công tham chiếu tới GV & Môn
    with session_factory() as db:
        cls = SchoolClass(name="6A1", grade="6")
        db.add(cls)
        db.flush()
        db.add(Assignment(class_id=cls.id, subject_id=s_id, teacher_id=t_id))
        db.commit()

    # Xoá GV đang có phân công -> 409 kèm tên bảng tham chiếu
    del_t = client.delete(f"/api/v1/teachers/{t_id}", headers=admin_headers)
    assert del_t.status_code == 409
    assert "assignments" in del_t.json()["detail"]

    # Xoá Môn đang có phân công -> 409 kèm tên bảng tham chiếu
    del_s = client.delete(f"/api/v1/subjects/{s_id}", headers=admin_headers)
    assert del_s.status_code == 409
    assert "assignments" in del_s.json()["detail"]

