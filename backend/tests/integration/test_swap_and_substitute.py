from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.core.database import get_db
from app.core.security import create_access_token, hash_password
from app.main import create_app
from app.models import Base
from app.models.academic import Assignment, SchoolClass, Subject, TeacherSubject
from app.models.schedule_config import Period, ScheduleSession, SchoolSessionWeekday, SchoolWeek
from app.models.teacher import Teacher
from app.models.timetable import TeacherUnavailability, TimetableEntry
from app.models.user import User


def test_teacher_swap_options_and_available_teachers(tmp_path: Path):
    db_file = tmp_path / "test_swap_sub.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False}, future=True)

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
        sess = ScheduleSession(name="Chiều", order_index=2)
        db.add(sess)
        db.flush()
        p1 = Period(session_id=sess.id, index_in_session=1, block_size=2)
        p2 = Period(session_id=sess.id, index_in_session=2, block_size=2)
        db.add_all([p1, p2])
        db.add_all([
            SchoolSessionWeekday(session_id=sess.id, weekday=2, is_active=True),
            SchoolSessionWeekday(session_id=sess.id, weekday=3, is_active=True),
        ])
        week = SchoolWeek(week_number=1, year=2026, start_date=date(2026, 9, 7), end_date=date(2026, 9, 13))
        db.add(week)

        t1 = Teacher(code="GV1", full_name="Nguyễn Văn A", max_periods_per_week=17, max_periods_per_day=5)
        t2 = Teacher(code="GV2", full_name="Trần Thị B", max_periods_per_week=17, max_periods_per_day=5)
        t3 = Teacher(code="GV3", full_name="Lê Văn C", max_periods_per_week=17, max_periods_per_day=5)
        db.add_all([t1, t2, t3])
        db.flush()

        s1 = Subject(code="TOAN", name="Toán")
        s2 = Subject(code="VAN", name="Ngữ văn")
        db.add_all([s1, s2])
        db.flush()

        cls = SchoolClass(name="10A1", grade=10)
        db.add(cls)
        db.flush()

        db.add_all([
            TeacherSubject(teacher_id=t1.id, subject_id=s1.id),
            TeacherSubject(teacher_id=t2.id, subject_id=s2.id),
            TeacherSubject(teacher_id=t3.id, subject_id=s1.id),
            Assignment(class_id=cls.id, subject_id=s1.id, teacher_id=t1.id),
            Assignment(class_id=cls.id, subject_id=s2.id, teacher_id=t2.id),
            TeacherUnavailability(teacher_id=t3.id, weekday=2, period_id=p1.id, status="approved"),
        ])
        db.flush()

        e1 = TimetableEntry(
            school_week_id=week.id, weekday=2, period_id=p1.id, class_id=cls.id, subject_id=s1.id, teacher_id=t1.id
        )
        e2 = TimetableEntry(
            school_week_id=week.id, weekday=3, period_id=p1.id, class_id=cls.id, subject_id=s2.id, teacher_id=t2.id
        )
        db.add_all([e1, e2])

        admin_u = User(username="admin_test", password_hash=hash_password("pw"), role="admin")
        gv1_u = User(username="gv1_test", password_hash=hash_password("pw"), role="teacher", teacher_id=t1.id)
        db.add_all([admin_u, gv1_u])
        db.commit()

        admin_headers = {"Authorization": f"Bearer {create_access_token(subject=str(admin_u.id), role='admin')}"}
        gv1_headers = {"Authorization": f"Bearer {create_access_token(subject=str(gv1_u.id), role='teacher')}"}
        e1_id, e2_id, week_id, p1_id, s2_id = e1.id, e2.id, week.id, p1.id, s2.id

    with TestClient(app) as client:
        # 1. GV1 xem gợi ý đổi tiết cho tiết của mình
        r = client.get(f"/api/v1/school-weeks/{week_id}/teacher-swap-options?entry_id={e1_id}", headers=gv1_headers)
        assert r.status_code == 200, r.text
        data = r.json()
        assert len(data["move_options"]) == 2  # Thứ 2 tiết 2 và Thứ 3 tiết 2
        assert len(data["swap_options"]) == 1
        assert data["swap_options"][0]["other_teacher_name"] == "Trần Thị B"

        # 2. GV1 không được xem gợi ý cho tiết của GV2
        r_forbidden = client.get(
            f"/api/v1/school-weeks/{week_id}/teacher-swap-options?entry_id={e2_id}",
            headers=gv1_headers,
        )
        assert r_forbidden.status_code == 403

        # 3. Admin tìm GV rảnh vào Thứ 2 tiết 1 (GV1 bận dạy, GV3 báo bận -> chỉ còn GV2)
        r_avail = client.get(
            f"/api/v1/school-weeks/{week_id}/available-teachers?weekday=2&period_id={p1_id}&subject_id={s2_id}",
            headers=admin_headers,
        )
        assert r_avail.status_code == 200, r_avail.text
        avail = r_avail.json()
        assert [x["code"] for x in avail] == ["GV2"]
        assert avail[0]["matches_subject"] is True

        # 4. GV thường không được gọi endpoint admin này
        r_gv_avail = client.get(
            f"/api/v1/school-weeks/{week_id}/available-teachers?weekday=2&period_id={p1_id}",
            headers=gv1_headers,
        )
        assert r_gv_avail.status_code == 403

        # 5. Tạo lịch HSG không cần chọn lớp (class_ids=[]) -> 201, trùng GV -> 409, loại khác rỗng -> 422
        r_hsg = client.post(
            "/api/v1/lesson-groups",
            json={
                "school_week_id": week_id,
                "weekday": 3,
                "period_id": p1_id,
                "teacher_id": t1.id,
                "subject_id": s1.id,
                "kind": "hsg",
                "class_ids": [],
            },
            headers=admin_headers,
        )
        assert r_hsg.status_code == 201, r_hsg.text
        assert r_hsg.json()["class_ids"] == []

        r_hsg_dup = client.post(
            "/api/v1/lesson-groups",
            json={
                "school_week_id": week_id,
                "weekday": 3,
                "period_id": p1_id,
                "teacher_id": t1.id,
                "subject_id": s1.id,
                "kind": "hsg",
                "class_ids": [],
            },
            headers=admin_headers,
        )
        assert r_hsg_dup.status_code == 409

        r_support_empty = client.post(
            "/api/v1/lesson-groups",
            json={
                "school_week_id": week_id,
                "weekday": 3,
                "period_id": p1_id,
                "teacher_id": t3.id,
                "subject_id": s1.id,
                "kind": "support",
                "class_ids": [],
            },
            headers=admin_headers,
        )
        assert r_support_empty.status_code == 422

        # 6. Lưu quỹ tiết chung + cấu hình Full tuần / 4-5 buổi và chia tuần không lặp môn
        s3 = Subject(code="LY", name="Vật lý")
        s4 = Subject(code="HOA", name="Hóa học")
        s5 = Subject(code="ANH", name="Tiếng Anh")
        s6 = Subject(code="SINH", name="Sinh học")
        with TestingSession() as db2:
            db2.add_all([s3, s4, s5, s6])
            w2 = SchoolWeek(week_number=2, year=2026, start_date=date(2026, 9, 14), end_date=date(2026, 9, 20))
            db2.add(w2)
            db2.commit()
            extra_sids = [s1.id, s2.id, s3.id, s4.id, s5.id, s6.id]
            w2_id = w2.id
            cls_id = cls.id

        quotas_payload = {
            "quotas": [
                {"class_id": cls_id, "subject_id": sid, "total_periods": 6, "kind": "extra"}
                for sid in extra_sids
            ],
            "grade_modes": {"10": "4-5", "11": "4-5", "12": "full"},
            "class_modes": {},
        }
        r_put_q = client.put("/api/v1/afternoon-quotas", json=quotas_payload, headers=admin_headers)
        assert r_put_q.status_code == 200, r_put_q.text

        r_gen = client.post(
            f"/api/v1/school-weeks/{w2_id}/afternoon-requests/generate-from-quotas",
            headers=admin_headers,
        )
        assert r_gen.status_code == 200, r_gen.text
        gen_data = r_gen.json()
        assert gen_data["classes_processed"] == 1
        assert gen_data["created_requests"] in (2, 4, 5)  # active_weekdays has 2 in test fixture or 4-5 capped by distinct subjects

        r_reqs = client.get(f"/api/v1/school-weeks/{w2_id}/afternoon-requests", headers=admin_headers)
        assert r_reqs.status_code == 200
        req_subjs = [x["subject_id"] for x in r_reqs.json()]
        assert len(req_subjs) == len(set(req_subjs))  # Không bao giờ lặp lại môn trong cùng 1 tuần
