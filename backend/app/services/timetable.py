from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.settings import get_effective_settings
from app.models.academic import Assignment, AssignmentRequest, SchoolClass, Subject
from app.models.schedule_config import Period, SchoolSessionWeekday, SchoolWeek
from app.models.teacher import Teacher
from app.models.timetable import (
    ClassBlockedSlot,
    SchoolEvent,
    TeacherUnavailability,
    TimetableEntry,
)
from app.models.weekly_config import SchoolWeekAssignment, SchoolWeekRule
from app.services.conflict_checker import (
    CandidateEntry,
    ClassBlockedSlotInfo,
    ClassInfo,
    ConflictConfig,
    ConflictResult,
    ExistingEntry,
    PeriodInfo,
    SchoolEventInfo,
    SubjectInfo,
    TeacherInfo,
    UnavailabilityInfo,
    check_timetable_conflicts,
)


@dataclass
class TimetableValidationContext:
    existing_entries: list[ExistingEntry]
    teachers_by_id: dict[int, TeacherInfo]
    classes_by_id: dict[int, ClassInfo]
    subjects_by_id: dict[int, SubjectInfo]
    periods_by_id: dict[int, PeriodInfo]
    unavailabilities: list[UnavailabilityInfo]
    assigned_triples: set[tuple[int, int, int]]
    config: ConflictConfig
    session_weekdays_map: dict[int, set[int]]
    events: list[SchoolEventInfo]
    blocked_slots: list[ClassBlockedSlotInfo]


def load_validation_context(db: Session, school_week_id: int) -> TimetableValidationContext:
    """Tải toàn bộ dữ liệu nền cần thiết để chạy hàm kiểm tra xung đột thuần tuý."""
    eff = get_effective_settings(db)
    config = ConflictConfig(
        enable_rooms=bool(eff["enable_rooms"]),
        require_unavailability_approval=bool(eff["require_unavailability_approval"]),
        max_consecutive_periods=int(eff["max_consecutive_periods"]),
        active_weekdays=tuple(int(d) for d in eff["active_weekdays"]),
    )

    existing_rows = db.execute(
        select(TimetableEntry).where(TimetableEntry.school_week_id == school_week_id)
    ).scalars().all()
    existing_entries = [
        ExistingEntry(
            id=row.id,
            weekday=row.weekday,
            period_id=row.period_id,
            class_id=row.class_id,
            subject_id=row.subject_id,
            teacher_id=row.teacher_id,
            room_id=row.room_id,
            lesson_group_id=row.lesson_group_id,
        )
        for row in existing_rows
    ]

    teachers_by_id = {
        t.id: TeacherInfo(
            id=t.id,
            full_name=t.full_name,
            max_periods_per_week=max(0, t.max_periods_per_week - t.reduction_periods),
            max_periods_per_day=t.max_periods_per_day,
            is_active=t.is_active,
        )
        for t in db.execute(select(Teacher)).scalars().all()
    }
    classes_by_id = {
        c.id: ClassInfo(id=c.id, name=c.name, is_active=c.is_active)
        for c in db.execute(select(SchoolClass)).scalars().all()
    }
    week_rules = db.execute(
        select(SchoolWeekRule).where(SchoolWeekRule.school_week_id == school_week_id)
    ).scalars().all()
    multi_class_overrides: dict[int, bool] = {}
    for r in week_rules:
        if r.rule_key == "allow_multi_class_same_slot_overrides" and isinstance(r.value, dict):
            for k, v in r.value.items():
                try:
                    multi_class_overrides[int(k)] = bool(v)
                except (TypeError, ValueError):
                    continue
    subjects_by_id = {
        s.id: SubjectInfo(
            id=s.id,
            name=s.name,
            is_active=s.is_active,
            allow_multi_class_same_slot=multi_class_overrides.get(
                s.id, s.allow_multi_class_same_slot
            ),
        )
        for s in db.execute(select(Subject)).scalars().all()
    }
    periods_by_id = {
        p.id: PeriodInfo(
            id=p.id,
            session_id=p.session_id,
            index_in_session=p.index_in_session,
            block_size=p.block_size,
        )
        for p in db.execute(select(Period)).scalars().all()
    }
    unavailabilities: list[UnavailabilityInfo] = []
    unavail_rows = db.execute(
        select(TeacherUnavailability).where(
            (TeacherUnavailability.school_week_id == school_week_id)
            | (TeacherUnavailability.school_week_id.is_(None))
        )
    ).scalars().all()
    for u in unavail_rows:
        if u.period_id is None and u.session_id is not None:
            for p_id, p_info in periods_by_id.items():
                if p_info.session_id == u.session_id:
                    unavailabilities.append(
                        UnavailabilityInfo(
                            teacher_id=u.teacher_id,
                            weekday=u.weekday,
                            period_id=p_id,
                            status=u.status,
                        )
                    )
        else:
            unavailabilities.append(
                UnavailabilityInfo(
                    teacher_id=u.teacher_id,
                    weekday=u.weekday,
                    period_id=u.period_id,
                    status=u.status,
                )
            )
    assigned_triples = {
        (a.class_id, a.subject_id, a.teacher_id)
        for a in db.execute(select(Assignment)).scalars().all()
    }
    for swa in db.execute(
        select(SchoolWeekAssignment).where(SchoolWeekAssignment.school_week_id == school_week_id)
    ).scalars().all():
        assigned_triples.add((swa.class_id, swa.subject_id, swa.teacher_id))
    # Nếu có yêu cầu đổi phân công đã duyệt mà effective_week.start_date > target_week.start_date,
    # thì ở target_week (tuần trước khi có hiệu lực) vẫn giữ from_teacher_id.
    target_week = db.get(SchoolWeek, school_week_id)
    if target_week is not None:
        approved_reqs = db.execute(
            select(AssignmentRequest, SchoolWeek)
            .join(SchoolWeek, AssignmentRequest.effective_week_id == SchoolWeek.id)
            .where(AssignmentRequest.status == "approved")
            .order_by(SchoolWeek.start_date.asc(), AssignmentRequest.id.asc())
        ).all()
        for req, eff_week in approved_reqs:
            if target_week.start_date < eff_week.start_date:
                assigned_triples.discard((req.class_id, req.subject_id, req.to_teacher_id))
                assigned_triples.add((req.class_id, req.subject_id, req.from_teacher_id))

    session_weekdays_map: dict[int, set[int]] = {}
    for sw in db.execute(select(SchoolSessionWeekday)).scalars().all():
        bucket = session_weekdays_map.setdefault(sw.session_id, set())
        if sw.is_active:
            bucket.add(sw.weekday)

    events = [
        SchoolEventInfo(
            weekday=ev.weekday,
            period_id=ev.period_id,
            scope=ev.scope,
            class_id=ev.class_id,
            title=ev.title,
            is_blocking=ev.is_blocking,
        )
        for ev in db.execute(
            select(SchoolEvent).where(SchoolEvent.school_week_id == school_week_id)
        ).scalars().all()
    ]

    blocked_slots = [
        ClassBlockedSlotInfo(
            class_id=bs.class_id,
            weekday=bs.weekday,
            period_id=bs.period_id,
        )
        for bs in db.execute(
            select(ClassBlockedSlot).where(
                (ClassBlockedSlot.school_week_id == school_week_id)
                | (ClassBlockedSlot.school_week_id.is_(None))
            )
        ).scalars().all()
    ]

    return TimetableValidationContext(
        existing_entries=existing_entries,
        teachers_by_id=teachers_by_id,
        classes_by_id=classes_by_id,
        subjects_by_id=subjects_by_id,
        periods_by_id=periods_by_id,
        unavailabilities=unavailabilities,
        assigned_triples=assigned_triples,
        config=config,
        session_weekdays_map=session_weekdays_map,
        events=events,
        blocked_slots=blocked_slots,
    )


def validate_candidate(
    ctx: TimetableValidationContext,
    candidate: CandidateEntry,
) -> ConflictResult:
    return check_timetable_conflicts(
        candidate=candidate,
        existing_entries=ctx.existing_entries,
        teachers_by_id=ctx.teachers_by_id,
        classes_by_id=ctx.classes_by_id,
        subjects_by_id=ctx.subjects_by_id,
        periods_by_id=ctx.periods_by_id,
        unavailabilities=ctx.unavailabilities,
        assigned_triples=ctx.assigned_triples,
        config=ctx.config,
        session_weekdays_map=ctx.session_weekdays_map,
        events=ctx.events,
        blocked_slots=ctx.blocked_slots,
    )


def ensure_week_exists(db: Session, week_id: int) -> SchoolWeek:
    week = db.get(SchoolWeek, week_id)
    if week is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy tuần học.",
        )
    return week


def serialize_entry(entry: TimetableEntry) -> dict[str, Any]:
    return {
        "id": entry.id,
        "school_week_id": entry.school_week_id,
        "weekday": entry.weekday,
        "period_id": entry.period_id,
        "class_id": entry.class_id,
        "subject_id": entry.subject_id,
        "teacher_id": entry.teacher_id,
        "room_id": entry.room_id,
        "is_locked": entry.is_locked,
        "note": entry.note,
    }

