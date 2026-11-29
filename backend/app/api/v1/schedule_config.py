from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.schedule_config import Period, ScheduleSession
from app.models.timetable import TeacherUnavailability, TimetableEntry
from app.models.user import User
from app.schemas.schedule_config import (
    PeriodCreate,
    PeriodResponse,
    PeriodUpdate,
    ScheduleSessionCreate,
    ScheduleSessionResponse,
    ScheduleSessionUpdate,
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

