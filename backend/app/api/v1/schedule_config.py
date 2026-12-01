from datetime import time

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.academic import SchoolClass
from app.models.schedule_config import Period, ScheduleSession, SchoolSessionWeekday, SchoolWeek
from app.models.timetable import ClassBlockedSlot, SchoolEvent, TeacherUnavailability, TimetableEntry
from app.models.user import User
from app.schemas.schedule_config import (
    ClassBlockedSlotCreate,
    ClassBlockedSlotResponse,
    PeriodCreate,
    PeriodResponse,
    PeriodUpdate,
    ScheduleSessionCreate,
    ScheduleSessionResponse,
    ScheduleSessionUpdate,
    SchoolEventCreate,
    SchoolEventResponse,
    SessionWeekdayResponse,
    SessionWeekdayUpsert,
)

router = APIRouter(tags=["schedule-config"])


# --- Sessions ---
@router.get("/sessions", response_model=list[ScheduleSessionResponse])
def list_sessions(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ScheduleSession]:
    return list(db.execute(select(ScheduleSession).order_by(ScheduleSession.order_index)).scalars().all())


@router.post("/sessions", response_model=ScheduleSessionResponse, status_code=status.HTTP_201_CREATED)
def create_session(
    payload: ScheduleSessionCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ScheduleSession:
    dup_name = db.execute(
        select(ScheduleSession).where(ScheduleSession.name == payload.name)
    ).scalar_one_or_none()
    if dup_name is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Tên buổi học '{payload.name}' đã tồn tại.",
        )
    dup_order = db.execute(
        select(ScheduleSession).where(ScheduleSession.order_index == payload.order_index)
    ).scalar_one_or_none()
    if dup_order is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Thứ tự buổi học '{payload.order_index}' đã tồn tại.",
        )
    session = ScheduleSession(**payload.model_dump())
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


@router.patch("/sessions/{session_id}", response_model=ScheduleSessionResponse)
def update_session(
    session_id: int,
    payload: ScheduleSessionUpdate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ScheduleSession:
    session = db.get(ScheduleSession, session_id)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy buổi học.")
    updates = payload.model_dump(exclude_unset=True)
    for key, value in updates.items():
        setattr(session, key, value)
    db.commit()
    db.refresh(session)
    return session


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(
    session_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    session = db.get(ScheduleSession, session_id)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy buổi học.")
    period_count = db.execute(
        select(func.count()).select_from(Period).where(Period.session_id == session_id)
    ).scalar_one()
    if period_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Không thể xoá buổi học vì còn dữ liệu tham chiếu tại: periods (tiết học).",
        )
    db.delete(session)
    db.commit()


# --- Periods ---
@router.get("/periods", response_model=list[PeriodResponse])
def list_periods(
    session_id: int | None = Query(default=None),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Period]:
    stmt = (
        select(Period)
        .join(ScheduleSession, Period.session_id == ScheduleSession.id)
        .order_by(ScheduleSession.order_index, Period.index_in_session)
    )
    if session_id is not None:
        stmt = stmt.where(Period.session_id == session_id)
    return list(db.execute(stmt).scalars().all())


@router.post("/periods", response_model=PeriodResponse, status_code=status.HTTP_201_CREATED)
def create_period(
    payload: PeriodCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Period:
    if db.get(ScheduleSession, payload.session_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy buổi học.")
    if payload.start_time and payload.end_time and payload.end_time <= payload.start_time:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Giờ kết thúc phải sau giờ bắt đầu.",
        )
    dup = db.execute(
        select(Period).where(
            Period.session_id == payload.session_id,
            Period.index_in_session == payload.index_in_session,
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Tiết thứ này trong buổi học đã tồn tại.",
        )
    period = Period(**payload.model_dump())
    db.add(period)
    db.commit()
    db.refresh(period)
    return period


@router.patch("/periods/{period_id}", response_model=PeriodResponse)
def update_period(
    period_id: int,
    payload: PeriodUpdate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Period:
    period = db.get(Period, period_id)
    if period is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tiết học.")
    updates = payload.model_dump(exclude_unset=True)
    for key, value in updates.items():
        setattr(period, key, value)
    if period.start_time and period.end_time and period.end_time <= period.start_time:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Giờ kết thúc phải sau giờ bắt đầu.",
        )
    db.commit()
    db.refresh(period)
    return period


class AutoPeriodTimesRequest(BaseModel):
    morning_start: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    afternoon_start: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")


def _to_minutes(hhmm: str) -> int:
    hh, mm = map(int, hhmm.split(":"))
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        raise ValueError("Giờ không hợp lệ")
    return hh * 60 + mm


def _to_time(total_min: int) -> time:
    return time(hour=(total_min // 60) % 24, minute=total_min % 60)


@router.post("/periods/auto-times", response_model=list[PeriodResponse])
def auto_compute_period_times(
    payload: AutoPeriodTimesRequest,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[Period]:
    """Tự động tính giờ từng tiết từ giờ vào học:
    - Sáng: +15p đầu giờ, mỗi tiết 45p, ra chơi 5p.
    - Chiều: Tiết 1,2 dài 90p (1h30p), ra chơi 15p, Tiết 3,4 dài 90p (1h30p).
    """
    sessions = {
        s.order_index: s
        for s in db.execute(select(ScheduleSession)).scalars().all()
    }
    if payload.morning_start and 1 in sessions:
        try:
            m_base = _to_minutes(payload.morning_start) + 15
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Giờ vào học sáng không hợp lệ.") from exc
        m_periods = db.execute(
            select(Period)
            .where(Period.session_id == sessions[1].id)
            .order_by(Period.index_in_session.asc())
        ).scalars().all()
        for p in m_periods:
            st = m_base + (p.index_in_session - 1) * (45 + 5)
            p.start_time = _to_time(st)
            p.end_time = _to_time(st + 45)

    if payload.afternoon_start and 2 in sessions:
        try:
            a_base = _to_minutes(payload.afternoon_start)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Giờ vào học chiều không hợp lệ.") from exc
        a_periods = db.execute(
            select(Period)
            .where(Period.session_id == sessions[2].id)
            .order_by(Period.index_in_session.asc())
        ).scalars().all()
        for p in a_periods:
            if p.index_in_session == 1:
                st = a_base
                dur = 90
            else:
                st = a_base + (p.index_in_session - 1) * (90 + 15)
                dur = 90
            p.start_time = _to_time(st)
            p.end_time = _to_time(st + dur)

    db.commit()
    return list(
        db.execute(select(Period).order_by(Period.session_id.asc(), Period.index_in_session.asc()))
        .scalars()
        .all()
    )


@router.delete("/periods/{period_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_period(
    period_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    period = db.get(Period, period_id)
    if period is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tiết học.")
    refs: list[str] = []
    if db.execute(select(func.count()).select_from(TimetableEntry).where(TimetableEntry.period_id == period_id)).scalar_one() > 0:
        refs.append("timetable_entries (thời khoá biểu)")
    if db.execute(select(func.count()).select_from(TeacherUnavailability).where(TeacherUnavailability.period_id == period_id)).scalar_one() > 0:
        refs.append("teacher_unavailability (lịch bận)")
    if refs:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Không thể xoá tiết học vì còn dữ liệu tham chiếu tại: {', '.join(refs)}.",
        )
    db.delete(period)
    db.commit()


# --- Session Weekdays ---
@router.get("/session-weekdays", response_model=list[SessionWeekdayResponse])
def list_session_weekdays(
    session_id: int | None = Query(default=None),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SchoolSessionWeekday]:
    stmt = select(SchoolSessionWeekday).order_by(SchoolSessionWeekday.session_id, SchoolSessionWeekday.weekday)
    if session_id is not None:
        stmt = stmt.where(SchoolSessionWeekday.session_id == session_id)
    return list(db.execute(stmt).scalars().all())


@router.post("/session-weekdays", response_model=SessionWeekdayResponse)
def upsert_session_weekday(
    payload: SessionWeekdayUpsert,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SchoolSessionWeekday:
    if db.get(ScheduleSession, payload.session_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy buổi học.")
    item = db.execute(
        select(SchoolSessionWeekday).where(
            SchoolSessionWeekday.session_id == payload.session_id,
            SchoolSessionWeekday.weekday == payload.weekday,
        )
    ).scalar_one_or_none()
    if item is None:
        item = SchoolSessionWeekday(**payload.model_dump())
        db.add(item)
    else:
        item.is_active = payload.is_active
    db.commit()
    db.refresh(item)
    return item


# --- School Events ---
@router.get("/school-events", response_model=list[SchoolEventResponse])
def list_school_events(
    school_week_id: int | None = Query(default=None),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SchoolEvent]:
    stmt = select(SchoolEvent).order_by(SchoolEvent.weekday, SchoolEvent.period_id)
    if school_week_id is not None:
        stmt = stmt.where(SchoolEvent.school_week_id == school_week_id)
    return list(db.execute(stmt).scalars().all())


@router.post("/school-events", response_model=SchoolEventResponse, status_code=status.HTTP_201_CREATED)
def create_school_event(
    payload: SchoolEventCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SchoolEvent:
    if db.get(SchoolWeek, payload.school_week_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tuần học.")
    if db.get(Period, payload.period_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tiết học.")
    if payload.scope == "class" and (payload.class_id is None or db.get(SchoolClass, payload.class_id) is None):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Sự kiện theo lớp phải chọn lớp hợp lệ.")
    ev = SchoolEvent(**payload.model_dump())
    db.add(ev)
    db.commit()
    db.refresh(ev)
    return ev


@router.delete("/school-events/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_school_event(
    event_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    ev = db.get(SchoolEvent, event_id)
    if ev is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy sự kiện.")
    db.delete(ev)
    db.commit()


# --- Class Blocked Slots ---
@router.get("/class-blocked-slots", response_model=list[ClassBlockedSlotResponse])
def list_class_blocked_slots(
    school_week_id: int | None = Query(default=None),
    class_id: int | None = Query(default=None),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ClassBlockedSlot]:
    stmt = select(ClassBlockedSlot)
    if school_week_id is not None:
        stmt = stmt.where(ClassBlockedSlot.school_week_id == school_week_id)
    if class_id is not None:
        stmt = stmt.where(ClassBlockedSlot.class_id == class_id)
    return list(db.execute(stmt).scalars().all())


@router.post("/class-blocked-slots", response_model=ClassBlockedSlotResponse, status_code=status.HTTP_201_CREATED)
def create_class_blocked_slot(
    payload: ClassBlockedSlotCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ClassBlockedSlot:
    if db.get(SchoolClass, payload.class_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy lớp học.")
    if db.get(Period, payload.period_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tiết học.")
    slot = ClassBlockedSlot(**payload.model_dump())
    db.add(slot)
    db.commit()
    db.refresh(slot)
    return slot


@router.delete("/class-blocked-slots/{slot_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_class_blocked_slot(
    slot_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    slot = db.get(ClassBlockedSlot, slot_id)
    if slot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy ô chặn.")
    db.delete(slot)
    db.commit()

