import random
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.user import User
from app.models.academic import Assignment, SchoolClass, Subject
from app.models.schedule_config import Period, ScheduleSession, SchoolSessionWeekday, SchoolWeek, SystemSetting
from app.models.teacher import Teacher
from app.models.timetable import (
    ClassBlockedSlot,
    SchoolEvent,
    TeacherUnavailability,
    TimetableEntry,
)
from app.models.weekly_config import (
    AfternoonRequest,
    SchoolWeekAssignment,
    SchoolWeekClassRequirement,
    SchoolWeekRule,
    TeacherWeekRule,
)
from app.scheduler.afternoon import (
    AfternoonRequestItem,
    AfternoonSolverInput,
    solve_afternoon_requests_cpsat,
)
from app.scheduler.cpsat import (
    SolverBlockedSlot,
    SolverClass,
    SolverLockedEntry,
    SolverPeriod,
    SolverSchoolEvent,
    SolverSubject,
    SolverTeacher,
    SolverUnavailability,
)
from app.services.timetable import ensure_week_exists

router = APIRouter(tags=["weekly-config"])


# --- Schemas ---
class WeekClassReqIn(BaseModel):
    class_id: int
    subject_id: int
    periods: int = Field(..., ge=0)
    block_size: int = Field(default=1, ge=1, le=2)
    session: str = Field(default="morning", pattern="^(morning|afternoon)$")
    kind: str = Field(default="normal", pattern="^(normal|makeup|extra|review)$")


class WeekClassReqOut(WeekClassReqIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    school_week_id: int


class WeekAssignmentIn(BaseModel):
    class_id: int
    subject_id: int
    teacher_id: int
    periods_quota: int | None = Field(default=None, ge=0)


class WeekAssignmentOut(WeekAssignmentIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    school_week_id: int


class TeacherWeekRuleIn(BaseModel):
    teacher_id: int
    max_per_day: int | None = Field(default=None, ge=0)
    max_per_week: int | None = Field(default=None, ge=0)
    max_consecutive: int | None = Field(default=None, ge=1)


class TeacherWeekRuleOut(TeacherWeekRuleIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    school_week_id: int


class SchoolWeekRuleIn(BaseModel):
    rule_key: str = Field(..., min_length=1, max_length=100)
    value: dict | list | int | float | bool | str | None = None
    scope_type: str = Field(default="school", pattern="^(school|grade|class)$")
    grade: str | None = None
    class_id: int | None = None


class SchoolWeekRuleOut(SchoolWeekRuleIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    school_week_id: int


class AfternoonRequestIn(BaseModel):
    class_id: int
    subject_id: int
    periods: int = Field(..., gt=0)
    block_size: int = Field(default=2, ge=1, le=2)
    kind: str = Field(default="normal", pattern="^(normal|makeup|extra|review)$")
    note: str | None = None


class AfternoonRequestOut(AfternoonRequestIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    school_week_id: int


# --- Class Requirements ---
@router.get("/school-weeks/{week_id}/class-requirements", response_model=list[WeekClassReqOut])
def list_week_class_requirements(
    week_id: int,
    class_id: int | None = Query(default=None),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SchoolWeekClassRequirement]:
    ensure_week_exists(db, week_id)
    stmt = select(SchoolWeekClassRequirement).where(
        SchoolWeekClassRequirement.school_week_id == week_id
    )
    if class_id is not None:
        stmt = stmt.where(SchoolWeekClassRequirement.class_id == class_id)
    return list(db.scalars(stmt).all())


@router.put("/school-weeks/{week_id}/class-requirements", response_model=list[WeekClassReqOut])
def upsert_week_class_requirements(
    week_id: int,
    items: list[WeekClassReqIn],
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[SchoolWeekClassRequirement]:
    ensure_week_exists(db, week_id)
    saved: list[SchoolWeekClassRequirement] = []
    for item in items:
        existing = db.scalar(
            select(SchoolWeekClassRequirement).where(
                SchoolWeekClassRequirement.school_week_id == week_id,
                SchoolWeekClassRequirement.class_id == item.class_id,
                SchoolWeekClassRequirement.subject_id == item.subject_id,
                SchoolWeekClassRequirement.session == item.session,
                SchoolWeekClassRequirement.kind == item.kind,
            )
        )
        if existing:
            existing.periods = item.periods
            existing.block_size = item.block_size
            saved.append(existing)
        else:
            row = SchoolWeekClassRequirement(school_week_id=week_id, **item.model_dump())
            db.add(row)
            saved.append(row)
    db.commit()
    for s in saved:
        db.refresh(s)
    return saved


@router.post(
    "/school-weeks/{week_id}/class-requirements/copy-from/{source_week_id}",
    response_model=list[WeekClassReqOut],
)
def copy_week_class_requirements(
    week_id: int,
    source_week_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[SchoolWeekClassRequirement]:
    ensure_week_exists(db, week_id)
    ensure_week_exists(db, source_week_id)
    src_rows = db.scalars(
        select(SchoolWeekClassRequirement).where(
            SchoolWeekClassRequirement.school_week_id == source_week_id
        )
    ).all()
    payload = [
        WeekClassReqIn(
            class_id=r.class_id,
            subject_id=r.subject_id,
            periods=r.periods,
            block_size=r.block_size,
            session=r.session,
            kind=r.kind,
        )
        for r in src_rows
    ]
    return upsert_week_class_requirements(week_id, payload, _, db)


# --- Assignments ---
@router.get("/school-weeks/{week_id}/assignments", response_model=list[WeekAssignmentOut])
def list_week_assignments(
    week_id: int,
    class_id: int | None = Query(default=None),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SchoolWeekAssignment]:
    ensure_week_exists(db, week_id)
    stmt = select(SchoolWeekAssignment).where(SchoolWeekAssignment.school_week_id == week_id)
    if class_id is not None:
        stmt = stmt.where(SchoolWeekAssignment.class_id == class_id)
    return list(db.scalars(stmt).all())


@router.put("/school-weeks/{week_id}/assignments", response_model=list[WeekAssignmentOut])
def upsert_week_assignments(
    week_id: int,
    items: list[WeekAssignmentIn],
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[SchoolWeekAssignment]:
    ensure_week_exists(db, week_id)
    saved: list[SchoolWeekAssignment] = []
    for item in items:
        existing = db.scalar(
            select(SchoolWeekAssignment).where(
                SchoolWeekAssignment.school_week_id == week_id,
                SchoolWeekAssignment.class_id == item.class_id,
                SchoolWeekAssignment.subject_id == item.subject_id,
                SchoolWeekAssignment.teacher_id == item.teacher_id,
            )
        )
        if existing:
            existing.periods_quota = item.periods_quota
            saved.append(existing)
        else:
            row = SchoolWeekAssignment(school_week_id=week_id, **item.model_dump())
            db.add(row)
            saved.append(row)
    db.commit()
    for s in saved:
        db.refresh(s)
    return saved


@router.delete(
    "/school-weeks/{week_id}/assignments/{assign_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_week_assignment(
    week_id: int,
    assign_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    row = db.get(SchoolWeekAssignment, assign_id)
    if not row or row.school_week_id != week_id:
        raise HTTPException(status_code=404, detail="Không tìm thấy phân công tuần")
    db.delete(row)
    db.commit()


# --- Teacher Week Rules ---
@router.get("/school-weeks/{week_id}/teacher-rules", response_model=list[TeacherWeekRuleOut])
def list_teacher_week_rules(
    week_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TeacherWeekRule]:
    ensure_week_exists(db, week_id)
    return list(
        db.scalars(
            select(TeacherWeekRule).where(TeacherWeekRule.school_week_id == week_id)
        ).all()
    )


@router.put("/school-weeks/{week_id}/teacher-rules", response_model=list[TeacherWeekRuleOut])
def upsert_teacher_week_rules(
    week_id: int,
    items: list[TeacherWeekRuleIn],
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[TeacherWeekRule]:
    ensure_week_exists(db, week_id)
    saved: list[TeacherWeekRule] = []
    for item in items:
        existing = db.scalar(
            select(TeacherWeekRule).where(
                TeacherWeekRule.school_week_id == week_id,
                TeacherWeekRule.teacher_id == item.teacher_id,
            )
        )
        if existing:
            existing.max_per_day = item.max_per_day
            existing.max_per_week = item.max_per_week
            existing.max_consecutive = item.max_consecutive
            saved.append(existing)
        else:
            row = TeacherWeekRule(school_week_id=week_id, **item.model_dump())
            db.add(row)
            saved.append(row)
    db.commit()
    for s in saved:
        db.refresh(s)
    return saved


# --- School Week Rules ---
@router.get("/school-weeks/{week_id}/rules", response_model=list[SchoolWeekRuleOut])
def list_school_week_rules(
    week_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SchoolWeekRule]:
    ensure_week_exists(db, week_id)
    return list(
        db.scalars(
            select(SchoolWeekRule).where(SchoolWeekRule.school_week_id == week_id)
        ).all()
    )


@router.put("/school-weeks/{week_id}/rules", response_model=list[SchoolWeekRuleOut])
def upsert_school_week_rules(
    week_id: int,
    items: list[SchoolWeekRuleIn],
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[SchoolWeekRule]:
    ensure_week_exists(db, week_id)
    saved: list[SchoolWeekRule] = []
    for item in items:
        existing = db.scalar(
            select(SchoolWeekRule).where(
                SchoolWeekRule.school_week_id == week_id,
                SchoolWeekRule.rule_key == item.rule_key,
                SchoolWeekRule.scope_type == item.scope_type,
                SchoolWeekRule.grade == item.grade,
                SchoolWeekRule.class_id == item.class_id,
            )
        )
        if existing:
            existing.value = item.value
            saved.append(existing)
        else:
            row = SchoolWeekRule(school_week_id=week_id, **item.model_dump())
            db.add(row)
            saved.append(row)
    db.commit()
    for s in saved:
        db.refresh(s)
    return saved


# --- Afternoon Requests ---
@router.get("/school-weeks/{week_id}/afternoon-requests", response_model=list[AfternoonRequestOut])
def list_afternoon_requests(
    week_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AfternoonRequest]:
    ensure_week_exists(db, week_id)
    return list(
        db.scalars(
            select(AfternoonRequest).where(AfternoonRequest.school_week_id == week_id)
        ).all()
    )


@router.post(
    "/school-weeks/{week_id}/afternoon-requests",
    response_model=AfternoonRequestOut,
    status_code=status.HTTP_201_CREATED,
)
def create_afternoon_request(
    week_id: int,
    payload: AfternoonRequestIn,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AfternoonRequest:
    ensure_week_exists(db, week_id)
    row = AfternoonRequest(school_week_id=week_id, **payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.delete(
    "/school-weeks/{week_id}/afternoon-requests/{req_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_afternoon_request(
    week_id: int,
    req_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    row = db.get(AfternoonRequest, req_id)
    if not row or row.school_week_id != week_id:
        raise HTTPException(status_code=404, detail="Không tìm thấy yêu cầu buổi chiều")
    db.delete(row)
    db.commit()


class UnplacedDetailSchema(BaseModel):
    request_id: int
    class_id: int
    subject_id: int
    teacher_id: int
    kind: str
    reason: str


class AfternoonSolveResponse(BaseModel):
    status: str
    solve_time_seconds: float
    placed_request_ids: list[int]
    unplaced_request_ids: list[int]
    created_count: int
    conflicts: list[str] = []
    max_requests_per_class: int = 0
    unplaced_details: list[UnplacedDetailSchema] = []


@router.post(
    "/school-weeks/{week_id}/afternoon-requests/solve",
    response_model=AfternoonSolveResponse,
)
def solve_afternoon_requests(
    week_id: int,
    save: bool = Query(default=True),
    replace_unlocked: bool = Query(default=True),
    random_seed: int | None = Query(default=None),
    timeout_seconds: int = Query(default=30, ge=1, le=300),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AfternoonSolveResponse:
    """Đặt danh sách afternoon_requests vào các ô trống buổi chiều."""
    ensure_week_exists(db, week_id)
    aft_session = db.scalar(
        select(ScheduleSession).where(ScheduleSession.order_index == 2)
    )
    if not aft_session:
        raise HTTPException(status_code=400, detail="Chưa cấu hình buổi chiều")

    aft_periods = list(
        db.scalars(select(Period).where(Period.session_id == aft_session.id)).all()
    )
    aft_period_ids = {p.id for p in aft_periods}
    all_periods = list(db.scalars(select(Period)).all())
    block_sizes = {p.id: p.block_size for p in all_periods}

    reqs = list(
        db.scalars(select(AfternoonRequest).where(AfternoonRequest.school_week_id == week_id)).all()
    )
    week_assigns = list(
        db.scalars(select(SchoolWeekAssignment).where(SchoolWeekAssignment.school_week_id == week_id)).all()
    )
    assign_lookup: dict[tuple[int, int], int] = {
        (wa.class_id, wa.subject_id): wa.teacher_id for wa in week_assigns
    }
    for a in db.scalars(select(Assignment)).all():
        assign_lookup.setdefault((a.class_id, a.subject_id), a.teacher_id)

    req_items = [
        AfternoonRequestItem(
            id=r.id,
            class_id=r.class_id,
            subject_id=r.subject_id,
            teacher_id=assign_lookup.get((r.class_id, r.subject_id), -1),
            periods=r.periods,
            block_size=r.block_size,
            kind=r.kind,
        )
        for r in reqs
    ]

    existing_entries = [
        SolverLockedEntry(
            weekday=e.weekday,
            period_id=e.period_id,
            class_id=e.class_id,
            subject_id=e.subject_id,
            teacher_id=e.teacher_id,
            room_id=e.room_id,
        )
        for e in db.scalars(select(TimetableEntry).where(TimetableEntry.school_week_id == week_id)).all()
        if not (replace_unlocked and not e.is_locked and e.period_id in aft_period_ids)
    ]
    sw_rows = db.scalars(
        select(SchoolSessionWeekday).where(
            SchoolSessionWeekday.session_id == aft_session.id,
            SchoolSessionWeekday.is_active.is_(True),
        )
    ).all()
    aft_wds = [sw.weekday for sw in sw_rows] or [2, 3, 4, 5, 6]

    p34_rule = db.scalar(
        select(SchoolWeekRule).where(
            SchoolWeekRule.school_week_id == week_id,
            SchoolWeekRule.rule_key == "afternoon_allow_p34_class_ids",
        )
    )
    allow_p34_class_ids: set[int] = set()
    if p34_rule and isinstance(p34_rule.value, list):
        for cid_val in p34_rule.value:
            try:
                allow_p34_class_ids.add(int(cid_val))
            except (TypeError, ValueError):
                continue

    morning_session = db.scalar(select(ScheduleSession).where(ScheduleSession.order_index == 1))
    morning_last_period_ids: set[int] = set()
    if morning_session:
        m_periods = [p for p in all_periods if p.session_id == morning_session.id]
        if m_periods:
            max_idx = max(p.index_in_session for p in m_periods)
            morning_last_period_ids = {p.id for p in m_periods if p.index_in_session == max_idx}

    unavail_rows = db.scalars(
        select(TeacherUnavailability).where(
            (TeacherUnavailability.school_week_id == week_id)
            | (TeacherUnavailability.school_week_id.is_(None))
        )
    ).all()
    solver_unavails: list[SolverUnavailability] = []
    for u in unavail_rows:
        if u.period_id is None and u.session_id is not None:
            for p in aft_periods:
                if p.session_id == u.session_id:
                    solver_unavails.append(
                        SolverUnavailability(teacher_id=u.teacher_id, weekday=u.weekday, period_id=p.id)
                    )
        else:
            solver_unavails.append(
                SolverUnavailability(teacher_id=u.teacher_id, weekday=u.weekday, period_id=u.period_id)
            )

    out = solve_afternoon_requests_cpsat(
        AfternoonSolverInput(
            teachers=[
                SolverTeacher(
                    id=t.id,
                    full_name=t.full_name,
                    max_periods_per_week=t.max_periods_per_week,
                    max_periods_per_day=t.max_periods_per_day,
                    is_active=t.is_active,
                    reduction_periods=t.reduction_periods,
                    avoid_first_period=t.avoid_first_period,
                    avoid_morning_last_and_afternoon_first=t.avoid_morning_last_and_afternoon_first,
                )
                for t in db.scalars(select(Teacher)).all()
            ],
            classes=[
                SolverClass(id=c.id, name=c.name, default_room_id=c.default_room_id, is_active=c.is_active)
                for c in db.scalars(select(SchoolClass)).all()
            ],
            subjects=[
                SolverSubject(id=s.id, name=s.name, is_heavy=s.is_heavy, is_active=s.is_active)
                for s in db.scalars(select(Subject)).all()
            ],
            afternoon_periods=[
                SolverPeriod(
                    id=p.id,
                    session_id=p.session_id,
                    session_order=aft_session.order_index,
                    index_in_session=p.index_in_session,
                    block_size=p.block_size,
                )
                for p in aft_periods
            ],
            requests=req_items,
            existing_entries=existing_entries,
            existing_period_block_sizes=block_sizes,
            unavailabilities=solver_unavails,
            afternoon_weekdays=aft_wds,
            allow_p34_class_ids=allow_p34_class_ids,
            morning_last_period_ids=morning_last_period_ids,
            random_seed=random_seed,
            blocked_slots=[
                SolverBlockedSlot(class_id=b.class_id, weekday=b.weekday, period_id=b.period_id)
                for b in db.scalars(
                    select(ClassBlockedSlot).where(
                        (ClassBlockedSlot.school_week_id == week_id) | (ClassBlockedSlot.school_week_id.is_(None))
                    )
                ).all()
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
                for ev in db.scalars(select(SchoolEvent).where(SchoolEvent.school_week_id == week_id)).all()
            ],
            timeout_seconds=timeout_seconds,
        )
    )

    created_count = 0
    if save:
        if replace_unlocked and aft_period_ids:
            old_rows = db.scalars(
                select(TimetableEntry).where(
                    TimetableEntry.school_week_id == week_id,
                    TimetableEntry.period_id.in_(aft_period_ids),
                    TimetableEntry.is_locked.is_(False),
                )
            ).all()
            for r in old_rows:
                db.delete(r)
            db.flush()
        for ge in out.entries:
            db.add(
                TimetableEntry(
                    school_week_id=week_id,
                    weekday=ge.weekday,
                    period_id=ge.period_id,
                    class_id=ge.class_id,
                    subject_id=ge.subject_id,
                    teacher_id=ge.teacher_id,
                    room_id=ge.room_id,
                )
            )
            created_count += 1
        db.commit()

    return AfternoonSolveResponse(
        status=out.status,
        solve_time_seconds=out.solve_time_seconds,
        placed_request_ids=out.placed_request_ids,
        unplaced_request_ids=out.unplaced_request_ids,
        created_count=created_count,
        conflicts=out.conflicts,
        max_requests_per_class=out.max_requests_per_class,
        unplaced_details=[
            UnplacedDetailSchema(
                request_id=d.request_id,
                class_id=d.class_id,
                subject_id=d.subject_id,
                teacher_id=d.teacher_id,
                kind=d.kind,
                reason=d.reason,
            )
            for d in out.unplaced_details
        ],
    )


@router.post("/school-weeks/{week_id}/afternoon-requests/copy-from/{source_week_id}")
def copy_afternoon_config_from_week(
    week_id: int,
    source_week_id: int,
    deduct_scheduled: bool = Query(default=False),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Sao chép yêu cầu buổi chiều, phân công tuần và cấu hình +3,4 từ tuần nguồn sang tuần đích.
    Nếu deduct_scheduled=True, tự động trừ đi số tiết buổi chiều đã xếp ở tuần nguồn (chỉ chuyển phần còn lại).
    """
    ensure_week_exists(db, week_id)
    ensure_week_exists(db, source_week_id)
    if week_id == source_week_id:
        raise HTTPException(status_code=400, detail="Tuần nguồn và tuần đích phải khác nhau.")

    # Xoá yêu cầu cũ của tuần đích rồi copy
    for old_r in db.scalars(select(AfternoonRequest).where(AfternoonRequest.school_week_id == week_id)).all():
        db.delete(old_r)
    db.flush()

    src_reqs = list(db.scalars(select(AfternoonRequest).where(AfternoonRequest.school_week_id == source_week_id)).all())
    copied_count = 0

    if not deduct_scheduled:
        for sr in src_reqs:
            db.add(
                AfternoonRequest(
                    school_week_id=week_id,
                    class_id=sr.class_id,
                    subject_id=sr.subject_id,
                    periods=sr.periods,
                    block_size=sr.block_size,
                    kind=sr.kind,
                    note=sr.note,
                )
            )
            copied_count += 1
    else:
        aft_session = db.scalar(select(ScheduleSession).where(ScheduleSession.order_index == 2))
        aft_periods = (
            db.scalars(select(Period).where(Period.session_id == aft_session.id)).all() if aft_session else []
        )
        aft_bs = {p.id: p.block_size for p in aft_periods}
        scheduled_by_pair: dict[tuple[int, int], int] = {}
        if aft_bs:
            src_entries = db.scalars(
                select(TimetableEntry).where(
                    TimetableEntry.school_week_id == source_week_id,
                    TimetableEntry.period_id.in_(list(aft_bs.keys())),
                )
            ).all()
            for e in src_entries:
                scheduled_by_pair[(e.class_id, e.subject_id)] = (
                    scheduled_by_pair.get((e.class_id, e.subject_id), 0) + aft_bs.get(e.period_id, 2)
                )

        req_totals: dict[tuple[int, int], tuple[int, str, str | None]] = {}
        for sr in src_reqs:
            k = (sr.class_id, sr.subject_id)
            prev_p, prev_kind, prev_note = req_totals.get(k, (0, sr.kind, sr.note))
            req_totals[k] = (prev_p + sr.periods, prev_kind or sr.kind, prev_note or sr.note)

        for (cid, sid), (tot_p, kind, note) in req_totals.items():
            rem = max(0, tot_p - scheduled_by_pair.get((cid, sid), 0))
            for _ in range(rem // 2):
                db.add(
                    AfternoonRequest(
                        school_week_id=week_id,
                        class_id=cid,
                        subject_id=sid,
                        periods=2,
                        block_size=2,
                        kind=kind,
                        note=note,
                    )
                )
                copied_count += 1
            if rem % 2 == 1:
                db.add(
                    AfternoonRequest(
                        school_week_id=week_id,
                        class_id=cid,
                        subject_id=sid,
                        periods=1,
                        block_size=1,
                        kind=kind,
                        note=note,
                    )
                )
                copied_count += 1

    # Copy cấu hình +3,4 nếu có
    src_p34 = db.scalar(
        select(SchoolWeekRule).where(
            SchoolWeekRule.school_week_id == source_week_id,
            SchoolWeekRule.rule_key == "afternoon_allow_p34_class_ids",
        )
    )
    if src_p34:
        dst_p34 = db.scalar(
            select(SchoolWeekRule).where(
                SchoolWeekRule.school_week_id == week_id,
                SchoolWeekRule.rule_key == "afternoon_allow_p34_class_ids",
            )
        )
        if dst_p34:
            dst_p34.value = src_p34.value
        else:
            db.add(
                SchoolWeekRule(
                    school_week_id=week_id,
                    rule_key="afternoon_allow_p34_class_ids",
                    value=src_p34.value,
                    scope_type="school",
                )
            )

    db.commit()
    return {"copied_requests": copied_count}


@router.delete("/school-weeks/{week_id}/afternoon-timetable")
def clear_afternoon_unlocked_timetable(
    week_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Xoá các tiết buổi chiều chưa khoá của tuần."""
    ensure_week_exists(db, week_id)
    aft_session = db.scalar(select(ScheduleSession).where(ScheduleSession.order_index == 2))
    if not aft_session:
        return {"deleted_count": 0}
    aft_pids = [p.id for p in db.scalars(select(Period).where(Period.session_id == aft_session.id)).all()]
    if not aft_pids:
        return {"deleted_count": 0}
    rows = db.scalars(
        select(TimetableEntry).where(
            TimetableEntry.school_week_id == week_id,
            TimetableEntry.period_id.in_(aft_pids),
            TimetableEntry.is_locked.is_(False),
        )
    ).all()
    for r in rows:
        db.delete(r)
    db.commit()
    return {"deleted_count": len(rows)}


class BulkFullWeekRequest(BaseModel):
    class_id: int
    mode: str = Field(default="extra", pattern="^(normal|makeup|extra|review)$")
    days_count: int = Field(default=6, ge=1, le=6)
    subject_ids: list[int]
    include_p34: bool = False


@router.post("/school-weeks/{week_id}/afternoon-requests/bulk-full-week")
def bulk_create_full_week_afternoon_requests(
    week_id: int,
    payload: BulkFullWeekRequest,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Tạo nhanh danh sách yêu cầu buổi chiều full tuần (học thêm hoặc học bù) cho một lớp."""
    ensure_week_exists(db, week_id)
    if not payload.subject_ids:
        raise HTTPException(status_code=400, detail="Cần chọn ít nhất 1 môn học.")

    slots_needed = payload.days_count * (2 if payload.include_p34 else 1)
    created = 0
    for idx in range(slots_needed):
        sid = payload.subject_ids[idx % len(payload.subject_ids)]
        db.add(
            AfternoonRequest(
                school_week_id=week_id,
                class_id=payload.class_id,
                subject_id=sid,
                periods=2,
                block_size=2,
                kind=payload.mode,
                note="Full tuần (+3,4)" if payload.include_p34 else "Full tuần",
            )
        )
        created += 1

    if payload.include_p34:
        rule = db.scalar(
            select(SchoolWeekRule).where(
                SchoolWeekRule.school_week_id == week_id,
                SchoolWeekRule.rule_key == "afternoon_allow_p34_class_ids",
            )
        )
        cur_ids = set(int(x) for x in (rule.value or [])) if rule and isinstance(rule.value, list) else set()
        cur_ids.add(payload.class_id)
        if rule:
            rule.value = sorted(cur_ids)
        else:
            db.add(
                SchoolWeekRule(
                    school_week_id=week_id,
                    rule_key="afternoon_allow_p34_class_ids",
                    value=sorted(cur_ids),
                    scope_type="school",
                )
            )

    db.commit()
    return {"created_requests": created}


class SyncRemainingItem(BaseModel):
    class_id: int
    subject_id: int
    remaining_periods: int = Field(ge=0, le=40)
    kind: str = Field(default="extra", pattern="^(normal|makeup|extra|review)$")
    note: str | None = Field(default=None, max_length=255)


class SyncRemainingRequest(BaseModel):
    items: list[SyncRemainingItem]


@router.post("/school-weeks/{week_id}/afternoon-requests/sync-remaining")
def sync_remaining_afternoon_requests(
    week_id: int,
    payload: SyncRemainingRequest,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Đồng bộ số tiết còn lại buổi chiều theo từng cặp (lớp, môn) sang danh sách afternoon_requests."""
    ensure_week_exists(db, week_id)
    created = 0
    for item in payload.items:
        old_rows = db.scalars(
            select(AfternoonRequest).where(
                AfternoonRequest.school_week_id == week_id,
                AfternoonRequest.class_id == item.class_id,
                AfternoonRequest.subject_id == item.subject_id,
            )
        ).all()
        for r in old_rows:
            db.delete(r)
        db.flush()

        pairs = item.remaining_periods // 2
        rem = item.remaining_periods % 2
        for _ in range(pairs):
            db.add(
                AfternoonRequest(
                    school_week_id=week_id,
                    class_id=item.class_id,
                    subject_id=item.subject_id,
                    periods=2,
                    block_size=2,
                    kind=item.kind,
                    note=item.note,
                )
            )
            created += 1
        if rem > 0:
            db.add(
                AfternoonRequest(
                    school_week_id=week_id,
                    class_id=item.class_id,
                    subject_id=item.subject_id,
                    periods=1,
                    block_size=1,
                    kind=item.kind,
                    note=item.note,
                )
            )
            created += 1

    db.commit()
    return {"updated_pairs": len(payload.items), "created_requests": created}


class AfternoonQuotaItem(BaseModel):
    class_id: int
    subject_id: int
    total_periods: int = Field(..., ge=0)
    kind: str = Field(default="extra", pattern="^(normal|makeup|extra|review)$")


class AfternoonQuotasPayload(BaseModel):
    quotas: list[AfternoonQuotaItem] = Field(default_factory=list)
    grade_modes: dict[str, str] = Field(default_factory=lambda: {"12": "full", "11": "4-5", "10": "4-5"})
    class_modes: dict[str, str] = Field(default_factory=dict)


def _load_afternoon_quotas_config(db: Session) -> dict:
    quotas_row = db.scalar(select(SystemSetting).where(SystemSetting.key == "afternoon_subject_quotas"))
    modes_row = db.scalar(select(SystemSetting).where(SystemSetting.key == "afternoon_weekly_schedule_mode"))
    quotas = quotas_row.value if quotas_row and isinstance(quotas_row.value, list) else []
    modes = modes_row.value if modes_row and isinstance(modes_row.value, dict) else {}
    return {
        "quotas": quotas,
        "grade_modes": modes.get("grade_modes") or {"12": "full", "11": "4-5", "10": "4-5"},
        "class_modes": modes.get("class_modes") or {},
    }


def _afternoon_period_map(db: Session) -> dict[int, int]:
    afternoon_sess_ids = {
        s.id
        for s in db.scalars(select(ScheduleSession)).all()
        if s.order_index == 2 or "chiều" in s.name.lower()
    }
    return {
        p.id: p.block_size
        for p in db.scalars(select(Period)).all()
        if p.session_id in afternoon_sess_ids
    }


@router.get("/afternoon-quotas")
def get_afternoon_quotas(
    before_week_id: int | None = Query(default=None),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Lấy quỹ tiết chung buổi chiều, cấu hình Full tuần / 4-5 buổi và số tiết đã dạy trước đó."""
    cfg = _load_afternoon_quotas_config(db)
    p_map = _afternoon_period_map(db)

    cutoff: tuple[int, int] | None = None
    if before_week_id is not None:
        w = db.get(SchoolWeek, before_week_id)
        if w is not None:
            cutoff = (w.year, w.week_number)

    weeks_by_id = {w.id: (w.year, w.week_number) for w in db.scalars(select(SchoolWeek)).all()}
    taught_by_pair: dict[str, int] = {}
    for e in db.scalars(select(TimetableEntry)).all():
        if e.period_id not in p_map:
            continue
        if cutoff is not None and weeks_by_id.get(e.school_week_id, (9999, 999)) >= cutoff:
            continue
        k = f"{e.class_id}-{e.subject_id}"
        taught_by_pair[k] = taught_by_pair.get(k, 0) + p_map[e.period_id]

    return {**cfg, "taught_by_pair": taught_by_pair}


@router.put("/afternoon-quotas")
def save_afternoon_quotas(
    payload: AfternoonQuotasPayload,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Lưu quỹ tiết chung buổi chiều và cấu hình Full tuần / 4-5 buổi theo khối hoặc lớp."""
    clean_quotas = [q.model_dump() for q in payload.quotas if q.total_periods > 0]
    modes_val = {"grade_modes": payload.grade_modes, "class_modes": payload.class_modes}

    row_q = db.scalar(select(SystemSetting).where(SystemSetting.key == "afternoon_subject_quotas"))
    if row_q is None:
        db.add(SystemSetting(key="afternoon_subject_quotas", value=clean_quotas))
    else:
        row_q.value = clean_quotas

    row_m = db.scalar(select(SystemSetting).where(SystemSetting.key == "afternoon_weekly_schedule_mode"))
    if row_m is None:
        db.add(SystemSetting(key="afternoon_weekly_schedule_mode", value=modes_val))
    else:
        row_m.value = modes_val

    db.commit()
    return {"saved_quotas": len(clean_quotas), **modes_val}


@router.post("/school-weeks/{week_id}/afternoon-requests/generate-from-quotas")
def generate_week_requests_from_quotas(
    week_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Tự động chọn môn học chiều cho tuần từ quỹ tiết chung: không lặp môn trong tuần, theo cấu hình Full tuần hoặc 4-5 buổi."""
    ensure_week_exists(db, week_id)
    current_week = db.get(SchoolWeek, week_id)
    assert current_week is not None

    cfg = _load_afternoon_quotas_config(db)
    quotas: list[dict] = cfg["quotas"]
    grade_modes: dict[str, str] = cfg["grade_modes"]
    class_modes: dict[str, str] = cfg["class_modes"]

    afternoon_sess = next(
        (s for s in db.scalars(select(ScheduleSession)).all() if s.order_index == 2 or "chiều" in s.name.lower()),
        None,
    )
    active_weekdays = [2, 3, 4, 5, 6]
    if afternoon_sess is not None:
        wds = list(
            db.scalars(
                select(SchoolSessionWeekday.weekday).where(
                    SchoolSessionWeekday.session_id == afternoon_sess.id,
                    SchoolSessionWeekday.is_active.is_(True),
                )
            ).all()
        )
        if wds:
            active_weekdays = sorted(wds)

    p_map = _afternoon_period_map(db)
    all_weeks = sorted(db.scalars(select(SchoolWeek)).all(), key=lambda w: (w.year, w.week_number))
    prev_weeks = [w for w in all_weeks if (w.year, w.week_number) < (current_week.year, current_week.week_number)]
    prev_week_id = prev_weeks[-1].id if prev_weeks else None
    prev_week_ids = {w.id for w in prev_weeks}

    taught_before: dict[tuple[int, int], int] = {}
    prev_subjects_by_class: dict[int, set[int]] = {}
    for e in db.scalars(select(TimetableEntry)).all():
        if e.period_id not in p_map or e.school_week_id not in prev_week_ids:
            continue
        k = (e.class_id, e.subject_id)
        taught_before[k] = taught_before.get(k, 0) + p_map[e.period_id]
        if prev_week_id is not None and e.school_week_id == prev_week_id:
            prev_subjects_by_class.setdefault(e.class_id, set()).add(e.subject_id)

    # Xoá các yêu cầu không phải Học bù của tuần hiện tại để tạo mới sạch sẽ
    old_reqs = db.scalars(
        select(AfternoonRequest).where(
            AfternoonRequest.school_week_id == week_id,
            AfternoonRequest.kind != "makeup",
        )
    ).all()
    for r in old_reqs:
        db.delete(r)
    db.flush()

    quotas_by_class: dict[int, list[dict]] = {}
    for q in quotas:
        cid = int(q["class_id"])
        sid = int(q["subject_id"])
        total_p = int(q.get("total_periods", 0))
        rem = total_p - taught_before.get((cid, sid), 0)
        if rem >= 2:
            quotas_by_class.setdefault(cid, []).append({"subject_id": sid, "kind": q.get("kind", "extra"), "rem": rem})

    classes = {c.id: c for c in db.scalars(select(SchoolClass).where(SchoolClass.is_active.is_(True))).all()}
    created = 0
    classes_processed = 0

    for cid, candidates in quotas_by_class.items():
        cls = classes.get(cid)
        if cls is None:
            continue
        grade_str = str(cls.grade or cls.name[:2])
        mode = class_modes.get(str(cid)) or grade_modes.get(grade_str) or "4-5"
        if mode == "full":
            target_sessions = len(active_weekdays)
        else:
            target_sessions = random.choice([4, 5])

        prev_subjs = prev_subjects_by_class.get(cid, set())
        fresh = [c for c in candidates if c["subject_id"] not in prev_subjs]
        repeated = [c for c in candidates if c["subject_id"] in prev_subjs]
        random.shuffle(fresh)
        random.shuffle(repeated)

        chosen: list[dict] = []
        seen_subjs: set[int] = set()
        for item in fresh + repeated:
            if item["subject_id"] in seen_subjs:
                continue
            seen_subjs.add(item["subject_id"])
            chosen.append(item)
            if len(chosen) >= target_sessions:
                break

        for item in chosen:
            db.add(
                AfternoonRequest(
                    school_week_id=week_id,
                    class_id=cid,
                    subject_id=item["subject_id"],
                    periods=2,
                    block_size=2,
                    kind=item["kind"],
                    note=None,
                )
            )
            created += 1
        classes_processed += 1

    db.commit()
    return {"classes_processed": classes_processed, "created_requests": created}


