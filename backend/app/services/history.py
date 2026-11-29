from typing import Any

from sqlalchemy.orm import Session

from app.models.timetable import TimetableChangeLog


def log_timetable_change(
    db: Session,
    *,
    school_week_id: int,
    user_id: int | None,
    action: str,
    summary: str,
    before_data: dict[str, Any] | list[Any] | None = None,
    after_data: dict[str, Any] | list[Any] | None = None,
) -> TimetableChangeLog:
    """Ghi lại một bản ghi lịch sử thay đổi thời khoá biểu."""
    entry = TimetableChangeLog(
        school_week_id=school_week_id,
        user_id=user_id,
        action=action,
        summary=summary,
        before_data=before_data,
        after_data=after_data,
    )
    db.add(entry)
    return entry

