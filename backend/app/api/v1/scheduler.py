from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.api.v1.settings import get_effective_settings
from app.core.database import get_db
from app.models.academic import (
    Assignment,
    ClassSubjectRequirement,
    SchoolClass,
    Subject,
    TeacherSubject,
)
from app.models.schedule_config import Period, ScheduleSession, SchoolSessionWeekday
from app.models.teacher import Teacher
from app.models.timetable import (
    ClassBlockedSlot,
    LessonGroup,
    LessonGroupClass,
    SchoolEvent,
    TeacherUnavailability,
    TimetableEntry,
)
from app.models.user import User
from app.models.weekly_config import (
    SchoolWeekAssignment,
    SchoolWeekClassRequirement,
    SchoolWeekRule,
    TeacherWeekRule,
)
from app.scheduler.cpsat import (
    SolverAssignment,
    SolverBlockedSlot,
    SolverClass,
    SolverInput,
    SolverLessonGroup,
    SolverLockedEntry,
    SolverPeriod,
    SolverRequirement,
    SolverSchoolEvent,
    SolverSubject,
    SolverTeacher,
    SolverUnavailability,
    solve_timetable_cpsat,
)
from app.schemas.scheduler import AutoScheduleRequest, AutoScheduleResponse
from app.schemas.timetable import ConflictIssueSchema, TimetableEntryResponse
from app.services.conflict_checker import CandidateEntry, ExistingEntry
from app.services.history import log_timetable_change
from app.services.timetable import (
    ensure_week_exists,
    load_validation_context,
    validate_candidate,
)

router = APIRouter(tags=["scheduler"])


def _filter_periods_by_scope(
    periods: list[Period],
    sessions_by_id: dict[int, ScheduleSession],
    scope: str,
) -> list[Period]:
    if scope == "both":
        return periods
    target_order = 1 if scope == "morning" else 2
    return [
        p
        for p in periods
        if sessions_by_id.get(p.session_id) is not None
        and sessions_by_id[p.session_id].order_index == target_order
    ]


@router.post(
    "/school-weeks/{week_id}/timetable/auto",
    response_model=AutoScheduleResponse,
)
def auto_generate_timetable(
    week_id: int,
    payload: AutoScheduleRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AutoScheduleResponse:
    ensure_week_exists(db, week_id)
    eff = get_effective_settings(db)

    sessions_by_id = {
        s.id: s for s in db.execute(select(ScheduleSession)).scalars().all()
    }
    all_periods = list(db.execute(select(Period)).scalars().all())
    scoped_periods = _filter_periods_by_scope(all_periods, sessions_by_id, payload.scope)
    if not scoped_periods:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Không có tiết học nào thuộc phạm vi buổi đã chọn.",
        )

    scoped_period_ids = {p.id for p in scoped_periods}
    existing_entries = db.execute(
        select(TimetableEntry).where(TimetableEntry.school_week_id == week_id)
    ).scalars().all()

    # Giữ nguyên các ô đã khoá và các ô ngoài phạm vi scope
    locked_for_solver = [
        SolverLockedEntry(
            weekday=e.weekday,
            period_id=e.period_id,
            class_id=e.class_id,
            subject_id=e.subject_id,
            teacher_id=e.teacher_id,
            room_id=e.room_id,
        )
        for e in existing_entries
        if e.is_locked or e.period_id not in scoped_period_ids
    ]

    require_approval = bool(eff["require_unavailability_approval"])
    effective_unavail_statuses = {"approved"} if require_approval else {"approved", "pending"}
    unavail_rows = db.execute(
        select(TeacherUnavailability).where(
            (TeacherUnavailability.school_week_id == week_id)
            | (TeacherUnavailability.school_week_id.is_(None))
        )
    ).scalars().all()

    session_wd_rows = db.execute(select(SchoolSessionWeekday)).scalars().all()
    session_weekdays_map: dict[int, list[int]] = {}
    for swr in session_wd_rows:
        session_weekdays_map.setdefault(swr.session_id, []).append(swr.weekday)

    blocked_rows = db.execute(
        select(ClassBlockedSlot).where(
            (ClassBlockedSlot.school_week_id == week_id) | (ClassBlockedSlot.school_week_id.is_(None))
        )
    ).scalars().all()
    event_rows = db.execute(
        select(SchoolEvent).where(SchoolEvent.school_week_id == week_id)
    ).scalars().all()
    morning_session_id = next(
        (s.id for s in sessions_by_id.values() if s.order_index == 1), None
    )
    base_for_repair = [
        SolverLockedEntry(
            weekday=e.weekday,
            period_id=e.period_id,
            class_id=e.class_id,
            subject_id=e.subject_id,
            teacher_id=e.teacher_id,
            room_id=e.room_id,
        )
        for e in existing_entries
        if not e.is_locked and e.period_id in scoped_period_ids
    ]

    teacher_rules_map = {
        tr.teacher_id: tr
        for tr in db.execute(
            select(TeacherWeekRule).where(TeacherWeekRule.school_week_id == week_id)
        ).scalars().all()
    }
    week_rules = db.execute(
        select(SchoolWeekRule).where(SchoolWeekRule.school_week_id == week_id)
    ).scalars().all()
    is_holiday = any(r.rule_key == "holiday" and bool(r.value) for r in week_rules)
    multi_class_overrides: dict[int, bool] = {}
    for r in week_rules:
        if r.rule_key == "allow_multi_class_same_slot_overrides" and isinstance(r.value, dict):
            for k, v in r.value.items():
                try:
                    multi_class_overrides[int(k)] = bool(v)
                except (TypeError, ValueError):
                    continue

    week_reqs = db.execute(
        select(SchoolWeekClassRequirement).where(
            SchoolWeekClassRequirement.school_week_id == week_id
        )
    ).scalars().all()
    if week_reqs:
        req_map: dict[tuple[int, int], int] = {}
        for wr in week_reqs:
            if payload.scope == "morning" and wr.session != "morning":
                continue
            if payload.scope == "afternoon" and wr.session != "afternoon":
                continue
            req_map[(wr.class_id, wr.subject_id)] = req_map.get((wr.class_id, wr.subject_id), 0) + wr.periods
        solver_reqs = [
            SolverRequirement(class_id=c_id, subject_id=s_id, periods_per_week=cnt)
            for (c_id, s_id), cnt in sorted(req_map.items())
        ]
    else:
        solver_reqs = [
            SolverRequirement(
                class_id=r.class_id,
                subject_id=r.subject_id,
                periods_per_week=r.periods_per_week,
            )
            for r in db.execute(select(ClassSubjectRequirement)).scalars().all()
        ]

    week_assigns = db.execute(
        select(SchoolWeekAssignment).where(SchoolWeekAssignment.school_week_id == week_id)
    ).scalars().all()
    if week_assigns:
        solver_assigns = [
            SolverAssignment(
                class_id=wa.class_id,
                subject_id=wa.subject_id,
                teacher_id=wa.teacher_id,
                room_id=None,
                periods_quota=wa.periods_quota,
            )
            for wa in week_assigns
        ]
    else:
        solver_assigns = [
            SolverAssignment(
                class_id=a.class_id,
                subject_id=a.subject_id,
                teacher_id=a.teacher_id,
                room_id=a.room_id,
            )
            for a in db.execute(select(Assignment)).scalars().all()
        ]

    solver_input = SolverInput(
        teachers=[
            SolverTeacher(
                id=t.id,
                full_name=t.full_name,
                max_periods_per_week=(
                    teacher_rules_map[t.id].max_per_week
                    if t.id in teacher_rules_map and teacher_rules_map[t.id].max_per_week is not None
                    else t.max_periods_per_week
                ),
                max_periods_per_day=(
                    teacher_rules_map[t.id].max_per_day
                    if t.id in teacher_rules_map and teacher_rules_map[t.id].max_per_day is not None
                    else t.max_periods_per_day
                ),
                is_active=t.is_active,
                max_consecutive_periods=(
                    teacher_rules_map[t.id].max_consecutive
                    if t.id in teacher_rules_map
                    else None
                ),
                reduction_periods=t.reduction_periods,
                avoid_first_period=t.avoid_first_period,
                avoid_morning_last_and_afternoon_first=t.avoid_morning_last_and_afternoon_first,
            )
            for t in db.execute(select(Teacher)).scalars().all()
        ],
        classes=[
            SolverClass(
                id=c.id,
                name=c.name,
                default_room_id=c.default_room_id,
                is_active=c.is_active,
            )
            for c in db.execute(select(SchoolClass)).scalars().all()
        ],
        subjects=[
            SolverSubject(
                id=s.id,
                name=s.name,
                is_heavy=s.is_heavy,
                is_active=s.is_active,
                auto_schedule=s.auto_schedule,
                allow_multi_class_same_slot=multi_class_overrides.get(
                    s.id, s.allow_multi_class_same_slot
                ),
            )
            for s in db.execute(select(Subject)).scalars().all()
        ],
        periods=[
            SolverPeriod(
                id=p.id,
                session_id=p.session_id,
                session_order=sessions_by_id[p.session_id].order_index,
                index_in_session=p.index_in_session,
                block_size=p.block_size,
            )
            for p in scoped_periods
        ],
        requirements=solver_reqs,
        assignments=solver_assigns,
        teacher_subject_pairs={
            (ts.teacher_id, ts.subject_id)
            for ts in db.execute(select(TeacherSubject)).scalars().all()
        },
        locked_entries=locked_for_solver,
        unavailabilities=[
            SolverUnavailability(
                teacher_id=u.teacher_id,
                weekday=u.weekday,
                period_id=p.id if (u.period_id is None and u.session_id is not None) else u.period_id,
            )
            for u in unavail_rows
            if u.status in effective_unavail_statuses
            for p in (
                [sp for sp in scoped_periods if sp.session_id == u.session_id]
                if (u.period_id is None and u.session_id is not None)
                else [None]
            )
        ],
        active_weekdays=[int(d) for d in eff["active_weekdays"]],
        enable_rooms=bool(eff["enable_rooms"]),
        max_consecutive_periods=int(eff["max_consecutive_periods"]),
        timeout_seconds=payload.timeout_seconds or int(eff["solver_timeout_seconds"]),
        session_weekdays=session_weekdays_map or None,
        blocked_slots=[
            SolverBlockedSlot(class_id=b.class_id, weekday=b.weekday, period_id=b.period_id)
            for b in blocked_rows
        ],
        school_events=[
            SolverSchoolEvent(
                weekday=ev.weekday,
                period_id=ev.period_id,
                scope=ev.scope,
                class_id=ev.class_id,
                is_blocking=ev.is_blocking,
                block_auto=ev.block_auto,
            )
            for ev in event_rows
        ],
        morning_session_id=morning_session_id,
        require_morning_full_grid=payload.require_morning_full_grid,
        allow_empty_morning_slots=not payload.require_morning_full_grid,
        is_holiday_week=is_holiday,
        mode=payload.mode,
        base_entries=base_for_repair if payload.mode == "repair" else [],
    )

    output = solve_timetable_cpsat(solver_input)
    if output.status == "INFEASIBLE":
        return AutoScheduleResponse(
            status="INFEASIBLE",
            solve_time_seconds=output.solve_time_seconds,
            created_count=0,
            kept_locked_count=len(locked_for_solver),
            conflicts=output.conflicts,
        )

    # Xoá các ô chưa khoá trong phạm vi scope và kiểm tra lại qua conflict_checker trước khi lưu
    for e in existing_entries:
        if not e.is_locked and e.period_id in scoped_period_ids:
            db.delete(e)
    db.flush()

    ctx = load_validation_context(db, week_id)
    soft_warnings_map: dict[tuple[str, str], ConflictIssueSchema] = {}
    created_entries: list[TimetableEntry] = []

    for gen in output.entries:
        candidate = CandidateEntry(
            entry_id=None,
            school_week_id=week_id,
            weekday=gen.weekday,
            period_id=gen.period_id,
            class_id=gen.class_id,
            subject_id=gen.subject_id,
            teacher_id=gen.teacher_id,
            room_id=gen.room_id,
        )
        check_res = validate_candidate(ctx, candidate)
        if check_res.has_hard_errors:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Nghiệm từ bộ giải vi phạm ràng buộc cứng sau khi kiểm tra lại.",
            )
        for w in check_res.soft_warnings:
            soft_warnings_map[(w.code, w.message)] = ConflictIssueSchema(
                code=w.code,
                message=w.message,
            )

        new_entry = TimetableEntry(
            school_week_id=week_id,
            weekday=gen.weekday,
            period_id=gen.period_id,
            class_id=gen.class_id,
            subject_id=gen.subject_id,
            teacher_id=gen.teacher_id,
            room_id=gen.room_id,
            allow_multi_class_slot=gen.allow_multi_class_slot,
            is_locked=False,
        )
        db.add(new_entry)
        db.flush()
        ctx.existing_entries.append(
            ExistingEntry(
                id=new_entry.id,
                weekday=new_entry.weekday,
                period_id=new_entry.period_id,
                class_id=new_entry.class_id,
                subject_id=new_entry.subject_id,
                teacher_id=new_entry.teacher_id,
                room_id=new_entry.room_id,
            )
        )
        created_entries.append(new_entry)

    log_timetable_change(
        db,
        school_week_id=week_id,
        user_id=current_user.id,
        action="repair" if payload.mode == "repair" else "auto_generate",
        summary=(
            f"Xếp TKB tự động ({payload.scope}): {output.status}, "
            f"tạo {len(created_entries)} tiết trong {output.solve_time_seconds}s."
        ),
        before_data=None,
        after_data={
            "scope": payload.scope,
            "status": output.status,
            "created_count": len(created_entries),
            "solve_time_seconds": output.solve_time_seconds,
        },
    )
    db.commit()

    all_week_entries = db.execute(
        select(TimetableEntry)
        .where(TimetableEntry.school_week_id == week_id)
        .order_by(TimetableEntry.weekday, TimetableEntry.period_id, TimetableEntry.class_id)
    ).scalars().all()

    return AutoScheduleResponse(
        status=output.status,
        solve_time_seconds=output.solve_time_seconds,
        created_count=len(created_entries),
        kept_locked_count=len(locked_for_solver),
        conflicts=[],
        soft_warnings=list(soft_warnings_map.values()),
        entries=[TimetableEntryResponse.model_validate(e) for e in all_week_entries],
        diff=output.diff,
    )

