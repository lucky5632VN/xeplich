from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.academic import Assignment, SchoolClass, Subject, TeacherSubject
from app.models.schedule_config import Period, ScheduleSession, SchoolSessionWeekday, SchoolWeek, SystemSetting
from app.models.teacher import Teacher
from app.models.user import User
from app.schemas.schedule_config import SystemSettingsResponse, SystemSettingsUpdate

router = APIRouter(prefix="/settings", tags=["settings"])

DEFAULT_SETTINGS: dict[str, Any] = {
    "active_weekdays": [2, 3, 4, 5, 6, 7],
    "max_consecutive_periods": 3,
    "enable_rooms": False,
    "require_unavailability_approval": False,
    "solver_timeout_seconds": 30,
}


def get_effective_settings(db: Session) -> dict[str, Any]:
    """Đọc toàn bộ system_settings từ DB và trộn với giá trị mặc định."""
    rows = db.execute(select(SystemSetting)).scalars().all()
    merged = dict(DEFAULT_SETTINGS)
    extra: dict[str, Any] = {}
    for row in rows:
        if row.key in DEFAULT_SETTINGS:
            merged[row.key] = row.value
        else:
            extra[row.key] = row.value
    merged["extra"] = extra
    return merged


@router.get("", response_model=SystemSettingsResponse)
def read_settings(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SystemSettingsResponse:
    return SystemSettingsResponse(**get_effective_settings(db))


@router.patch("", response_model=SystemSettingsResponse)
def update_settings(
    payload: SystemSettingsUpdate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SystemSettingsResponse:
    updates = payload.model_dump(exclude_unset=True)
    if "active_weekdays" in updates and updates["active_weekdays"] is not None:
        days = updates["active_weekdays"]
        if not days or any(d < 2 or d > 8 for d in days) or len(set(days)) != len(days):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Danh sách thứ học (active_weekdays) phải chứa các giá trị duy nhất từ 2 đến 8.",
            )
        updates["active_weekdays"] = sorted(days)

    for key, value in updates.items():
        row = db.execute(select(SystemSetting).where(SystemSetting.key == key)).scalar_one_or_none()
        if row is None:
            db.add(SystemSetting(key=key, value=value))
        else:
            row.value = value
    db.commit()
    return SystemSettingsResponse(**get_effective_settings(db))


@router.get("/backup")
def export_data_backup(
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Xuất bản sao lưu JSON toàn bộ dữ liệu nền nhà trường."""
    return {
        "settings": get_effective_settings(db),
        "teachers": [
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
        ],
        "subjects": [
            {
                "id": s.id,
                "code": s.code,
                "name": s.name,
                "is_heavy": s.is_heavy,
                "variant_kind": s.variant_kind,
                "is_active": s.is_active,
            }
            for s in db.scalars(select(Subject).order_by(Subject.id)).all()
        ],
        "classes": [
            {
                "id": c.id,
                "name": c.name,
                "grade": c.grade,
                "homeroom_teacher_id": c.homeroom_teacher_id,
                "is_active": c.is_active,
            }
            for c in db.scalars(select(SchoolClass).order_by(SchoolClass.id)).all()
        ],
        "teacher_subjects": [
            {"teacher_id": ts.teacher_id, "subject_id": ts.subject_id}
            for ts in db.scalars(select(TeacherSubject)).all()
        ],
        "assignments": [
            {"id": a.id, "class_id": a.class_id, "subject_id": a.subject_id, "teacher_id": a.teacher_id}
            for a in db.scalars(select(Assignment).order_by(Assignment.id)).all()
        ],
        "sessions": [
            {"id": s.id, "name": s.name, "order_index": s.order_index}
            for s in db.scalars(select(ScheduleSession).order_by(ScheduleSession.order_index)).all()
        ],
        "periods": [
            {
                "id": p.id,
                "session_id": p.session_id,
                "index_in_session": p.index_in_session,
                "block_size": p.block_size,
                "start_time": p.start_time.isoformat() if p.start_time else None,
                "end_time": p.end_time.isoformat() if p.end_time else None,
            }
            for p in db.scalars(select(Period).order_by(Period.session_id, Period.index_in_session)).all()
        ],
        "session_weekdays": [
            {"session_id": sw.session_id, "weekday": sw.weekday, "is_active": sw.is_active}
            for sw in db.scalars(select(SchoolSessionWeekday)).all()
        ],
        "school_weeks": [
            {
                "id": w.id,
                "week_number": w.week_number,
                "year": w.year,
                "start_date": w.start_date.isoformat(),
                "end_date": w.end_date.isoformat(),
            }
            for w in db.scalars(select(SchoolWeek).order_by(SchoolWeek.year, SchoolWeek.week_number)).all()
        ],
    }

