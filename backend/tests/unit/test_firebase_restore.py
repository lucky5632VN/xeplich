import json
from types import SimpleNamespace

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.models.academic import Assignment, SchoolClass, Subject
from app.models.schedule_config import Period, ScheduleSession, SchoolWeek
from app.models.teacher import Teacher
from app.models.timetable import TimetableEntry
from app.models.user import User
from app.services import firebase_sync


def _make_memory_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    return Session()


def test_restore_skips_when_db_not_empty():
    db = _make_memory_session()
    try:
        db.add(Teacher(id=1, code="GV01", full_name="Nguyen Van A", max_periods_per_week=17, max_periods_per_day=5))
        db.commit()
        res = firebase_sync.restore_from_firestore_if_empty(db)
        assert res == {"restored": False, "reason": "already_populated"}
    finally:
        db.close()


def test_restore_from_firestore_if_empty_populates_sqlite(monkeypatch):
    db = _make_memory_session()
    try:
        backup_payload = {
            "sessions": [{"id": 1, "name": "Sáng", "order_index": 1}],
            "periods": [{"id": 1, "session_id": 1, "index_in_session": 1, "block_size": 1, "start_time": "07:15:00", "end_time": "08:00:00"}],
            "session_weekdays": [],
            "settings": {"school_name": "THCS Demo"},
            "teachers": [{"id": 10, "code": "GV10", "full_name": "Trần Thị B", "max_periods_per_week": 17, "max_periods_per_day": 5, "avoid_first_period": True}],
            "subjects": [{"id": 20, "code": "TOAN", "name": "Toán", "is_heavy": True}],
            "classes": [{"id": 30, "name": "6A1", "grade": 6, "homeroom_teacher_id": 10}],
            "teacher_subjects": [],
            "school_weeks": [{"id": 1, "week_number": 1, "year": 2026, "start_date": "2026-09-07", "end_date": "2026-09-12"}],
            "users": [{"id": 100, "username": "admin", "password_hash": "hash123", "role": "admin", "teacher_id": None, "is_active": True}],
            "assignments": [{"id": 50, "class_id": 30, "subject_id": 20, "teacher_id": 10}],
        }
        week_payload = {
            "week_id": 1,
            "entries": [{"weekday": 2, "period_id": 1, "class_id": 30, "subject_id": 20, "teacher_id": 10, "is_locked": True}],
            "school_events": [],
            "afternoon_requests": [],
        }

        class FakeDocRef:
            def __init__(self, payload):
                self._payload = payload

            def get(self):
                return SimpleNamespace(exists=True, to_dict=lambda: self._payload)

        class FakeWeekDoc:
            id = "1"

            def to_dict(self):
                return week_payload

        class FakeCollection:
            def __init__(self, name):
                self._name = name

            def document(self, _doc_id):
                return FakeDocRef(backup_payload)

            def stream(self):
                return [FakeWeekDoc()] if self._name == "timetable_weeks" else []

        class FakeClient:
            def collection(self, name):
                return FakeCollection(name)

        monkeypatch.setattr(firebase_sync, "_ensure_firebase_app", lambda: (None, "demo-project"))
        monkeypatch.setattr(firebase_sync.firestore, "client", lambda: FakeClient())

        res = firebase_sync.restore_from_firestore_if_empty(db)
        assert res == {"restored": True, "teachers_count": 1, "users_count": 1, "entries_count": 1}

        assert db.scalar(select(ScheduleSession.name)) == "Sáng"
        assert db.scalar(select(Period.index_in_session)) == 1
        assert db.scalar(select(Teacher.avoid_first_period)) is True
        assert db.scalar(select(Subject.code)) == "TOAN"
        assert db.scalar(select(SchoolClass.name)) == "6A1"
        assert db.scalar(select(SchoolWeek.week_number)) == 1
        assert db.scalar(select(User.username)) == "admin"
        assert db.scalar(select(Assignment.id)) == 50
        entry = db.scalar(select(TimetableEntry))
        assert entry is not None and entry.is_locked is True and entry.weekday == 2
    finally:
        db.close()


def test_ensure_firebase_app_uses_credentials_json_env(monkeypatch):
    fake_json = json.dumps({"type": "service_account", "project_id": "stemhub-safety-db"})
    monkeypatch.setattr(firebase_sync.settings, "firebase_credentials_json", fake_json)
    monkeypatch.setattr(firebase_sync.firebase_admin, "_apps", {})
    monkeypatch.setattr(firebase_sync.credentials, "Certificate", lambda meta: ("cert", meta["project_id"]))
    monkeypatch.setattr(firebase_sync.firebase_admin, "initialize_app", lambda cred: ("app", cred))

    app, project_id = firebase_sync._ensure_firebase_app()
    assert project_id == "stemhub-safety-db"
    assert app == ("app", ("cert", "stemhub-safety-db"))

