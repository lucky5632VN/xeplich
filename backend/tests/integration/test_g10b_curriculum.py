from collections.abc import Generator
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import get_db
from app.core.security import hash_password
from app.main import create_app
from app.models import Base, User


@pytest.fixture()
def g10b_env(tmp_path: Path) -> Generator[tuple[TestClient, str], None, None]:
    db_file = tmp_path / "test_g10b.db"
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
                username="admin_g10b",
                password_hash=hash_password("AdminPass123!"),
                role="admin",
                is_active=True,
            )
        )
        db.commit()

    with TestClient(test_app) as client:
        token = client.post(
            "/api/v1/auth/login",
            json={"username": "admin_g10b", "password": "AdminPass123!"},
        ).json()["access_token"]
        yield client, token

    test_app.dependency_overrides.clear()
    engine.dispose()


def test_curriculum_groups_and_subject_variants(g10b_env: tuple[TestClient, str]) -> None:
    client, token = g10b_env
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Tạo môn gốc và môn biến thể (CĐToán) - không tự gộp
    base_math = client.post(
        "/api/v1/subjects",
        json={"code": "TOAN", "name": "Toán", "variant_kind": "normal"},
        headers=headers,
    )
    assert base_math.status_code == 201
    base_id = base_math.json()["id"]

    cd_math = client.post(
        "/api/v1/subjects",
        json={
            "code": "CD_TOAN",
            "name": "CĐ Toán",
            "variant_kind": "chuyen_de",
            "base_subject_id": base_id,
        },
        headers=headers,
    )
    assert cd_math.status_code == 201
    cd_id = cd_math.json()["id"]
    assert cd_id != base_id

    # 2. Tạo nhóm chương trình "Khối 10 chọn"
    grp = client.post(
        "/api/v1/curriculum-groups",
        json={"code": "K10_CHON", "name": "Khối 10 chọn", "grade": "10"},
        headers=headers,
    )
    assert grp.status_code == 201
    grp_id = grp.json()["id"]

    # Gắn yêu cầu môn vào nhóm
    assert (
        client.post(
            f"/api/v1/curriculum-groups/{grp_id}/requirements",
            json={"subject_id": base_id, "periods_per_week": 4},
            headers=headers,
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/curriculum-groups/{grp_id}/requirements",
            json={"subject_id": cd_id, "periods_per_week": 2},
            headers=headers,
        ).status_code
        == 200
    )

    # 3. Tạo lớp 10A1 thuộc nhóm và đồng bộ yêu cầu
    cls = client.post(
        "/api/v1/classes",
        json={"name": "10A1", "grade": "10", "curriculum_group_id": grp_id},
        headers=headers,
    )
    assert cls.status_code == 201
    cls_id = cls.json()["id"]

    applied = client.post(f"/api/v1/curriculum-groups/{grp_id}/apply-to-classes", headers=headers)
    assert applied.status_code == 200
    assert applied.json() == {"classes_count": 1, "synced_requirements": 2}

    reqs = client.get(f"/api/v1/class-subject-requirements?class_id={cls_id}", headers=headers).json()
    assert len(reqs) == 2

