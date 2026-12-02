from datetime import date, datetime, time, timezone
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
from app.models.user import User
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
    if settings.firebase_credentials_json:
        meta = json.loads(settings.firebase_credentials_json)
        project_id = str(meta.get("project_id") or "")
        if not firebase_admin._apps:
            cred = credentials.Certificate(meta)
            app = firebase_admin.initialize_app(cred)
        else:
            app = firebase_admin.get_app()
        return app, project_id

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
    has_env_json = bool(settings.firebase_credentials_json)
    if cred_path is None and not has_env_json and not (os.environ.get("K_SERVICE") or os.environ.get("GOOGLE_CLOUD_PROJECT")):
        return {"configured": False, "connected": False, "project_id": None, "detail": "Chưa có file service account."}
    try:
        _, project_id = _ensure_firebase_app()
        client = firestore.client()
        client.collection("school_config").document("status").get()
        return {
            "configured": True,
            "connected": True,
            "project_id": project_id,
            "credentials_file": cred_path.name if cred_path else "ENV_JSON",
        }
    except Exception as exc:
        return {
            "configured": True,
            "connected": False,
            "project_id": None,
            "credentials_file": cred_path.name if cred_path else "ENV_JSON",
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
            "avoid_first_period": t.avoid_first_period,
            "avoid_morning_last_and_afternoon_first": t.avoid_morning_last_and_afternoon_first,
            "is_active": t.is_active,
        }
        for t in db.scalars(select(Teacher).order_by(Teacher.id)).all()
    ]
    users_data = [
        {
            "id": u.id,
            "username": u.username,
            "password_hash": u.password_hash,
            "role": u.role,
            "teacher_id": u.teacher_id,
            "is_active": u.is_active,
        }
        for u in db.scalars(select(User).order_by(User.id)).all()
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
            "users": users_data,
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


def restore_from_firestore_if_empty(db: Session) -> dict[str, Any]:
    """Tự động nạp lại dữ liệu từ Cloud Firestore nếu SQLite đang trống (hữu ích khi container miễn phí restart)."""
    if db.query(Teacher).count() > 0 or db.query(User).count() > 0:
        return {"restored": False, "reason": "already_populated"}

    _ensure_firebase_app()
    client = firestore.client()
    snap = client.collection("school_config").document("backup").get()
    if not snap.exists:
        return {"restored": False, "reason": "no_backup_in_firestore"}

    data = snap.to_dict() or {}
    for s in data.get("sessions", []):
        db.add(ScheduleSession(id=s["id"], name=s["name"], order_index=s["order_index"]))
    db.flush()

    for p in data.get("periods", []):
        db.add(
            Period(
                id=p["id"],
                session_id=p["session_id"],
                index_in_session=p["index_in_session"],
                block_size=p.get("block_size", 1),
                start_time=time.fromisoformat(p["start_time"]) if p.get("start_time") else None,
                end_time=time.fromisoformat(p["end_time"]) if p.get("end_time") else None,
            )
        )
    for sw in data.get("session_weekdays", []):
        db.add(SchoolSessionWeekday(session_id=sw["session_id"], weekday=sw["weekday"], is_active=sw["is_active"]))
    for k, v in (data.get("settings") or {}).items():
        db.add(SystemSetting(key=k, value=v))
    for t in data.get("teachers", []):
        db.add(
            Teacher(
                id=t["id"],
                code=t["code"],
                full_name=t["full_name"],
                max_periods_per_week=t["max_periods_per_week"],
                max_periods_per_day=t["max_periods_per_day"],
                concurrent_role=t.get("concurrent_role"),
                reduction_periods=t.get("reduction_periods", 0),
                avoid_first_period=bool(t.get("avoid_first_period", False)),
                avoid_morning_last_and_afternoon_first=bool(t.get("avoid_morning_last_and_afternoon_first", False)),
                is_active=bool(t.get("is_active", True)),
            )
        )
    for s in data.get("subjects", []):
        db.add(
            Subject(
                id=s["id"],
                code=s["code"],
                name=s["name"],
                is_heavy=bool(s.get("is_heavy", False)),
                is_active=bool(s.get("is_active", True)),
            )
        )
    db.flush()

    for c in data.get("classes", []):
        db.add(
            SchoolClass(
                id=c["id"],
                name=c["name"],
                grade=c.get("grade"),
                homeroom_teacher_id=c.get("homeroom_teacher_id"),
                is_active=bool(c.get("is_active", True)),
            )
        )
    for ts in data.get("teacher_subjects", []):
        db.add(TeacherSubject(teacher_id=ts["teacher_id"], subject_id=ts["subject_id"]))
    for w in data.get("school_weeks", []):
        db.add(
            SchoolWeek(
                id=w["id"],
                week_number=w["week_number"],
                year=w["year"],
                start_date=date.fromisoformat(w["start_date"]),
                end_date=date.fromisoformat(w["end_date"]),
            )
        )
    for u in data.get("users", []):
        db.add(
            User(
                id=u["id"],
                username=u["username"],
                password_hash=u["password_hash"],
                role=u["role"],
                teacher_id=u.get("teacher_id"),
                is_active=bool(u.get("is_active", True)),
            )
        )
    db.flush()

    for a in data.get("assignments", []):
        db.add(Assignment(id=a["id"], class_id=a["class_id"], subject_id=a["subject_id"], teacher_id=a["teacher_id"]))

    restored_entries = 0
    for w_doc in client.collection("timetable_weeks").stream():
        wd = w_doc.to_dict() or {}
        wid = int(wd.get("week_id") or w_doc.id)
        for e in wd.get("entries", []):
            db.add(
                TimetableEntry(
                    school_week_id=wid,
                    weekday=e["weekday"],
                    period_id=e["period_id"],
                    class_id=e["class_id"],
                    subject_id=e["subject_id"],
                    teacher_id=e["teacher_id"],
                    is_locked=bool(e.get("is_locked", False)),
                    note=e.get("note"),
                )
            )
            restored_entries += 1
        for ev in wd.get("school_events", []):
            db.add(
                SchoolEvent(
                    school_week_id=wid,
                    weekday=ev["weekday"],
                    period_id=ev["period_id"],
                    scope=ev["scope"],
                    class_id=ev.get("class_id"),
                    title=ev.get("title", ""),
                    is_blocking=True,
                    block_auto=True,
                )
            )
        for r in wd.get("afternoon_requests", []):
            db.add(
                AfternoonRequest(
                    school_week_id=wid,
                    class_id=r["class_id"],
                    subject_id=r["subject_id"],
                    periods=r["periods"],
                    block_size=2,
                    kind=r.get("kind", "extra"),
                )
            )

    db.commit()
    return {
        "restored": True,
        "teachers_count": len(data.get("teachers", [])),
        "users_count": len(data.get("users", [])),
        "entries_count": restored_entries,
    }

