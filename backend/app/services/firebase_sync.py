from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any

import firebase_admin
from firebase_admin import credentials, firestore
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.academic import Assignment, SchoolClass, Subject, TeacherSubject
from app.models.schedule_config import Period, ScheduleSession, SchoolSessionWeekday, SchoolWeek, SystemSetting
from app.models.teacher import Teacher
from app.models.timetable import SchoolEvent, TimetableEntry
from app.models.weekly_config import AfternoonRequest


def resolve_credentials_path() -> Path | None:
    """Tìm đường dẫn file Firebase Admin SDK JSON (không log nội dung khoá)."""
    candidates: list[Path] = []
    if settings.firebase_credentials_path:
        candidates.append(Path(settings.firebase_credentials_path))
    env_gac = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
    if env_gac:
        candidates.append(Path(env_gac))

    repo_root = Path(__file__).resolve().parents[3]
    for p in candidates:
        if p.is_file():
            return p
        rel = repo_root / p
        if rel.is_file():
            return rel

    for match in sorted(repo_root.glob("*firebase-adminsdk*.json")):
        if match.is_file():
            return match
    return None


def _ensure_firebase_app() -> tuple[firebase_admin.App, str]:
    cred_path = resolve_credentials_path()
    if cred_path is not None:
        with cred_path.open("r", encoding="utf-8") as fh:
            meta = json.load(fh)
        project_id = str(meta.get("project_id") or "")
        if not firebase_admin._apps:
            cred = credentials.Certificate(str(cred_path))
            app = firebase_admin.initialize_app(cred)
        else:
            app = firebase_admin.get_app()
        return app, project_id

    if os.environ.get("K_SERVICE") or os.environ.get("GOOGLE_CLOUD_PROJECT"):
        project_id = os.environ.get("GOOGLE_CLOUD_PROJECT", "stemhub-safety-db")
        if not firebase_admin._apps:
            app = firebase_admin.initialize_app()
        else:
            app = firebase_admin.get_app()
        return app, project_id

    raise RuntimeError("Không tìm thấy file cấu hình Firebase Admin SDK (*firebase-adminsdk*.json).")


def get_firebase_status() -> dict[str, Any]:
    cred_path = resolve_credentials_path()
    if cred_path is None:
        return {"configured": False, "connected": False, "project_id": None, "detail": "Chưa có file service account."}
    try:
        _, project_id = _ensure_firebase_app()
        client = firestore.client()
        # Kiểm tra kết nối nhẹ bằng đọc metadata doc
        client.collection("school_config").document("status").get()
        return {
            "configured": True,
            "connected": True,
            "project_id": project_id,
            "credentials_file": cred_path.name,
        }
    except Exception as exc:
        return {
            "configured": True,
            "connected": False,
            "project_id": None,
            "credentials_file": cred_path.name,
            "detail": str(exc),
        }


def sync_backup_to_firestore(db: Session) -> dict[str, Any]:
    """Đồng bộ toàn bộ dữ liệu nền nhà trường lên Cloud Firestore (`school_config/backup`)."""
    _, project_id = _ensure_firebase_app()
    client = firestore.client()
    now_iso = datetime.now(timezone.utc).isoformat()

    teachers_data = [
        {
            "id": t.id,
            "code": t.code,
            "full_name": t.full_name,
            "max_periods_per_week": t.max_periods_per_week,
            "max_periods_per_day": t.max_periods_per_day,
            "concurrent_role": t.concurrent_role,
            "reduction_periods": t.reduction_periods,
            "is_active": t.is_active,
        }
        for t in db.scalars(select(Teacher).order_by(Teacher.id)).all()
    ]
    subjects_data = [
        {"id": s.id, "code": s.code, "name": s.name, "is_heavy": s.is_heavy, "is_active": s.is_active}
        for s in db.scalars(select(Subject).order_by(Subject.id)).all()
    ]
    classes_data = [
        {"id": c.id, "name": c.name, "grade": c.grade, "homeroom_teacher_id": c.homeroom_teacher_id, "is_active": c.is_active}
        for c in db.scalars(select(SchoolClass).order_by(SchoolClass.id)).all()
    ]
    assignments_data = [
        {"id": a.id, "class_id": a.class_id, "subject_id": a.subject_id, "teacher_id": a.teacher_id}
        for a in db.scalars(select(Assignment).order_by(Assignment.id)).all()
    ]
    weeks_data = [
        {
            "id": w.id,
            "week_number": w.week_number,
            "year": w.year,
            "start_date": w.start_date.isoformat(),
            "end_date": w.end_date.isoformat(),
        }
        for w in db.scalars(select(SchoolWeek).order_by(SchoolWeek.year, SchoolWeek.week_number)).all()
    ]
    settings_data = {r.key: r.value for r in db.scalars(select(SystemSetting)).all()}
    sessions_data = [
        {"id": s.id, "name": s.name, "order_index": s.order_index}
        for s in db.scalars(select(ScheduleSession).order_by(ScheduleSession.order_index)).all()
    ]
    periods_data = [
        {
            "id": p.id,
            "session_id": p.session_id,
            "index_in_session": p.index_in_session,
            "block_size": p.block_size,
            "start_time": p.start_time.isoformat() if p.start_time else None,
            "end_time": p.end_time.isoformat() if p.end_time else None,
        }
        for p in db.scalars(select(Period).order_by(Period.session_id, Period.index_in_session)).all()
    ]
    session_weekdays_data = [
        {"session_id": sw.session_id, "weekday": sw.weekday, "is_active": sw.is_active}
        for sw in db.scalars(select(SchoolSessionWeekday)).all()
    ]
    ts_data = [
        {"teacher_id": ts.teacher_id, "subject_id": ts.subject_id}
        for ts in db.scalars(select(TeacherSubject)).all()
    ]

    client.collection("school_config").document("backup").set(
        {
            "updated_at": now_iso,
            "project_id": project_id,
            "teachers_count": len(teachers_data),
            "classes_count": len(classes_data),
            "assignments_count": len(assignments_data),
            "teachers": teachers_data,
            "subjects": subjects_data,
            "classes": classes_data,
            "assignments": assignments_data,
            "teacher_subjects": ts_data,
            "school_weeks": weeks_data,
            "sessions": sessions_data,
            "periods": periods_data,
            "session_weekdays": session_weekdays_data,
            "settings": settings_data,
        }
    )
    return {
        "project_id": project_id,
        "updated_at": now_iso,
        "teachers_count": len(teachers_data),
        "classes_count": len(classes_data),
        "assignments_count": len(assignments_data),
    }


def sync_week_to_firestore(db: Session, week_id: int) -> dict[str, Any]:
    """Đồng bộ TKB & sự kiện của một tuần học lên Cloud Firestore (`timetable_weeks/{week_id}`)."""
    week = db.get(SchoolWeek, week_id)
    if week is None:
        raise ValueError("Không tìm thấy tuần học.")
    _, project_id = _ensure_firebase_app()
    client = firestore.client()
    now_iso = datetime.now(timezone.utc).isoformat()

    entries = [
        {
            "id": e.id,
            "weekday": e.weekday,
            "period_id": e.period_id,
            "class_id": e.class_id,
            "subject_id": e.subject_id,
            "teacher_id": e.teacher_id,
            "lesson_group_id": e.lesson_group_id,
            "is_locked": e.is_locked,
            "note": e.note,
        }
        for e in db.scalars(select(TimetableEntry).where(TimetableEntry.school_week_id == week_id)).all()
    ]
    events = [
        {
            "id": ev.id,
            "weekday": ev.weekday,
            "period_id": ev.period_id,
            "scope": ev.scope,
            "class_id": ev.class_id,
            "title": ev.title,
        }
        for ev in db.scalars(select(SchoolEvent).where(SchoolEvent.school_week_id == week_id)).all()
    ]
    reqs = [
        {
            "id": r.id,
            "class_id": r.class_id,
            "subject_id": r.subject_id,
            "periods": r.periods,
            "kind": r.kind,
        }
        for r in db.scalars(select(AfternoonRequest).where(AfternoonRequest.school_week_id == week_id)).all()
    ]

    client.collection("timetable_weeks").document(str(week_id)).set(
        {
            "week_id": week.id,
            "week_number": week.week_number,
            "year": week.year,
            "start_date": week.start_date.isoformat(),
            "end_date": week.end_date.isoformat(),
            "updated_at": now_iso,
            "entries_count": len(entries),
            "entries": entries,
            "school_events": events,
            "afternoon_requests": reqs,
        }
    )
    return {
        "project_id": project_id,
        "week_id": week.id,
        "entries_count": len(entries),
        "updated_at": now_iso,
    }

