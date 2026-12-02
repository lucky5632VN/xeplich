from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.core.database import get_db
from app.core.security import create_access_token, hash_password, verify_password
from app.main import create_app
from app.models import Base
from app.models.teacher import Teacher
from app.models.user import User


def test_teacher_change_password_and_preferences_and_unavail_isolation(tmp_path: Path):
    db_file = tmp_path / "test_teacher_portal.db"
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
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    app = create_app()

    def _override_db():
        s = TestingSession()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_db

    with TestingSession() as db:
        t1 = Teacher(code="TEST_GV1", full_name="GV Test 1", max_periods_per_week=20, max_periods_per_day=5)
        t2 = Teacher(code="TEST_GV2", full_name="GV Test 2", max_periods_per_week=20, max_periods_per_day=5)
        db.add_all([t1, t2])
        db.flush()

        u1 = User(
            username="test_gv1_portal",
            password_hash=hash_password("pass1234"),
            role="teacher",
            teacher_id=t1.id,
            is_active=True,
        )
        db.add(u1)
        db.commit()
        db.refresh(t1)
        db.refresh(t2)
        db.refresh(u1)

        token = create_access_token(subject=str(u1.id), role=u1.role)
        headers = {"Authorization": f"Bearer {token}"}

    with TestClient(app) as client:
        # 1. Đổi mật khẩu sai MK cũ -> 400
        r_bad = client.post(
            "/api/v1/auth/change-password",
            json={"current_password": "wrong", "new_password": "newpass123"},
            headers=headers,
        )
        assert r_bad.status_code == 400

        # 2. Đổi mật khẩu đúng MK cũ -> 200
        r_ok = client.post(
            "/api/v1/auth/change-password",
            json={"current_password": "pass1234", "new_password": "newpass123"},
            headers=headers,
        )
        assert r_ok.status_code == 200
        with TestingSession() as db_chk:
            u_refreshed = db_chk.get(User, u1.id)
            assert u_refreshed is not None
            assert verify_password("newpass123", u_refreshed.password_hash)

        # 3. Cập nhật nguyện vọng cá nhân -> 200
        r_pref = client.patch(
            "/api/v1/teachers/me/preferences",
            json={"avoid_first_period": True, "avoid_morning_last_and_afternoon_first": True},
            headers=headers,
        )
        assert r_pref.status_code == 200
        assert r_pref.json()["avoid_first_period"] is True
        assert r_pref.json()["avoid_morning_last_and_afternoon_first"] is True

        # 4. Truy cập lịch bận GV khác -> 403
        r_cross = client.get(f"/api/v1/teachers/{t2.id}/unavailability", headers=headers)
        assert r_cross.status_code == 403

        # 5. Admin cấp TK hàng loạt (dọn orphan + tạo TK cho t2)
        with TestingSession() as db_adm:
            adm = User(
                username="admin_portal_test",
                password_hash=hash_password("admin1234"),
                role="admin",
                teacher_id=None,
                is_active=True,
            )
            orphan = User(
                username="gv_orphan_old",
                password_hash=hash_password("pass1234"),
                role="teacher",
                teacher_id=None,
                is_active=True,
            )
            db_adm.add_all([adm, orphan])
            db_adm.commit()
            adm_token = create_access_token(subject=str(adm.id), role=adm.role)

        adm_headers = {"Authorization": f"Bearer {adm_token}"}
        r_bulk = client.post(
            "/api/v1/teachers/bulk-accounts",
            json={"default_password": "gv1234", "cleanup_orphan_teacher_users": True},
            headers=adm_headers,
        )
        assert r_bulk.status_code == 200
        body = r_bulk.json()
        assert body["cleaned_orphans"] == 1
        assert body["created_count"] == 1
        assert body["accounts"][0]["teacher_id"] == t2.id
        assert body["accounts"][0]["username"] == "testgv2"

        r_accts = client.get("/api/v1/teachers/accounts", headers=adm_headers)
        assert r_accts.status_code == 200
        assert len(r_accts.json()) == 2

    engine.dispose()
