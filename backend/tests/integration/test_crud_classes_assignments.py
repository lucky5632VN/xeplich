from collections.abc import Generator
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import get_db
from app.core.security import hash_password
from app.main import create_app
from app.models import Base, Subject, Teacher, TeacherSubject, User


@pytest.fixture()
def classes_env(tmp_path: Path) -> Generator[tuple[TestClient, str, int, int, int], None, None]:
    db_file = tmp_path / "test_crud_classes.db"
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
            username="admin_cls",
            password_hash=hash_password("AdminPass123!"),
            role="admin",
            is_active=True,
        )
        t1 = Teacher(code="GV01", full_name="GV Toán", max_periods_per_week=20, max_periods_per_day=5)
        t2 = Teacher(code="GV02", full_name="GV Văn", max_periods_per_week=20, max_periods_per_day=5)
        s_toan = Subject(code="TOAN", name="Toán")
        db.add_all([admin, t1, t2, s_toan])
        db.flush()
        db.add(TeacherSubject(teacher_id=t1.id, subject_id=s_toan.id))
        db.commit()
        t1_id, t2_id, s_id = t1.id, t2.id, s_toan.id

    with TestClient(test_app) as client:
        token = client.post(
            "/api/v1/auth/login",
            json={"username": "admin_cls", "password": "AdminPass123!"},
        ).json()["access_token"]
        yield client, token, t1_id, t2_id, s_id

    test_app.dependency_overrides.clear()
    engine.dispose()


def test_classes_requirements_and_assignments_crud(
    classes_env: tuple[TestClient, str, int, int, int],
) -> None:
    client, token, t1_id, t2_id, s_id = classes_env
    headers = {"Authorization": f"Bearer {token}"}

    # Tạo lớp
    cls_resp = client.post("/api/v1/classes", json={"name": "6A1", "grade": "6"}, headers=headers)
    assert cls_resp.status_code == 201
    cls_id = cls_resp.json()["id"]

    # Yêu cầu môn học
    req_resp = client.post(
        "/api/v1/class-subject-requirements",
        json={"class_id": cls_id, "subject_id": s_id, "periods_per_week": 4},
        headers=headers,
    )
    assert req_resp.status_code == 201

    # Phân công GV chưa dạy môn đó -> 400
    bad_assign = client.post(
        "/api/v1/assignments",
        json={"class_id": cls_id, "subject_id": s_id, "teacher_id": t2_id},
        headers=headers,
    )
    assert bad_assign.status_code == 400

    # Phân công đúng GV -> 201
    ok_assign = client.post(
        "/api/v1/assignments",
        json={"class_id": cls_id, "subject_id": s_id, "teacher_id": t1_id},
        headers=headers,
    )
    assert ok_assign.status_code == 201
    assign_id = ok_assign.json()["id"]

    # Trùng cặp (lớp, môn) -> 409
    dup_assign = client.post(
        "/api/v1/assignments",
        json={"class_id": cls_id, "subject_id": s_id, "teacher_id": t1_id},
        headers=headers,
    )
    assert dup_assign.status_code == 409

    # Xoá lớp còn phân công & yêu cầu -> 409
    del_cls = client.delete(f"/api/v1/classes/{cls_id}", headers=headers)
    assert del_cls.status_code == 409
    assert "assignments" in del_cls.json()["detail"]

    # Gỡ phân công & yêu cầu -> xoá lớp thành công
    assert client.delete(f"/api/v1/assignments/{assign_id}", headers=headers).status_code == 204
    assert (
        client.delete(
            f"/api/v1/class-subject-requirements?class_id={cls_id}&subject_id={s_id}",
            headers=headers,
        ).status_code
        == 204
    )
    assert client.delete(f"/api/v1/classes/{cls_id}", headers=headers).status_code == 204

