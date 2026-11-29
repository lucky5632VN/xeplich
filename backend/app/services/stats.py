from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.schedule_config import Period, SchoolWeek
from app.models.timetable import TimetableEntry
from app.utils.date_utils import get_date_for_weekday


@dataclass(frozen=True)
class StatEntryItem:
    school_week_id: int
    entry_date: date
    session_id: int


@dataclass(frozen=True)
class TeacherStatsSummary:
    taught_sessions_to_date: int
    taught_periods_to_date: int
    remaining_periods_current_week: int
    current_week_id: int | None


def compute_teacher_stats(
    items: list[StatEntryItem],
    *,
    today: date,
    current_week_id: int | None,
) -> TeacherStatsSummary:
    """Hàm thuần tuý tính số buổi/tiết đã dạy đến hết hôm nay và số tiết còn lại trong tuần."""
    taught_periods = 0
    taught_sessions: set[tuple[date, int]] = set()
    remaining_current_week = 0

    for item in items:
        if item.entry_date <= today:
            taught_periods += 1
            taught_sessions.add((item.entry_date, item.session_id))
        elif current_week_id is not None and item.school_week_id == current_week_id:
            remaining_current_week += 1

    return TeacherStatsSummary(
        taught_sessions_to_date=len(taught_sessions),
        taught_periods_to_date=taught_periods,
        remaining_periods_current_week=remaining_current_week,
        current_week_id=current_week_id,
    )


def get_teacher_stats_from_db(
    db: Session,
    *,
    teacher_id: int,
    today: date | None = None,
) -> TeacherStatsSummary:
    """Truy vấn DB và tính thống kê giảng dạy cho một giáo viên."""
    as_of = today or date.today()

    weeks = {w.id: w for w in db.execute(select(SchoolWeek)).scalars().all()}
    periods = {p.id: p for p in db.execute(select(Period)).scalars().all()}
    entries = db.execute(
        select(TimetableEntry).where(TimetableEntry.teacher_id == teacher_id)
    ).scalars().all()

    current_week_id: int | None = None
    for w in weeks.values():
        if w.start_date <= as_of <= w.end_date:
            current_week_id = w.id
            break

    items: list[StatEntryItem] = []
    for entry in entries:
        week = weeks.get(entry.school_week_id)
        period = periods.get(entry.period_id)
        if week is None or period is None:
            continue
        entry_date = get_date_for_weekday(week.start_date, entry.weekday)
        items.append(
            StatEntryItem(
                school_week_id=entry.school_week_id,
                entry_date=entry_date,
                session_id=period.session_id,
            )
        )

    return compute_teacher_stats(items, today=as_of, current_week_id=current_week_id)

