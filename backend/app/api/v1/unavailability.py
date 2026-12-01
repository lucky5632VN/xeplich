from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.api.v1.settings import get_effective_settings
from app.core.database import get_db
from app.models.schedule_config import Period, ScheduleSession, SchoolWeek
from app.models.teacher import Teacher
from app.models.timetable import TeacherUnavailability
from app.models.user import User
from app.schemas.stats import (
    UnavailabilityCreate,
    UnavailabilityResponse,
    UnavailabilityStatusUpdate,
)

router = APIRouter(prefix="/teachers/{teacher_id}/unavailability", tags=["unavailability"])


def _ensure_teacher_access(current_user: User, teacher_id: int) -> None:
    if current_user.role != "admin" and current_user.teacher_id != teacher_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bạn chỉ được phép thao tác trên lịch bận của chính mình.",
        )


@router.get("", response_model=list[UnavailabilityResponse])
def list_unavailability(
    teacher_id: int,
    school_week_id: int | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TeacherUnavailability]:
    _ensure_teacher_access(current_user, teacher_id)
    if db.get(Teacher, teacher_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy giáo viên.")
    stmt = (
        select(TeacherUnavailability)
        .where(TeacherUnavailability.teacher_id == teacher_id)
        .order_by(TeacherUnavailability.weekday, TeacherUnavailability.period_id)
    )
    if school_week_id is not None:
        stmt = stmt.where(
            (TeacherUnavailability.school_week_id == school_week_id)
            | (TeacherUnavailability.school_week_id.is_(None))
        )
    return list(db.execute(stmt).scalars().all())


@router.post("", response_model=UnavailabilityResponse, status_code=status.HTTP_201_CREATED)
def create_unavailability(
    teacher_id: int,
    payload: UnavailabilityCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TeacherUnavailability:
    _ensure_teacher_access(current_user, teacher_id)
    if db.get(Teacher, teacher_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy giáo viên.")
    if payload.period_id is not None and db.get(Period, payload.period_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tiết học.")
    if payload.school_week_id is not None and db.get(SchoolWeek, payload.school_week_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tuần học.")
    if payload.session_id is not None and db.get(ScheduleSession, payload.session_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy buổi học.")

    eff = get_effective_settings(db)
    require_approval = bool(eff["require_unavailability_approval"])
    initial_status = "pending" if (require_approval and current_user.role != "admin") else "approved"

    item = TeacherUnavailability(
        teacher_id=teacher_id,
        weekday=payload.weekday,
        period_id=payload.period_id,
        school_week_id=payload.school_week_id,
        session_id=payload.session_id,
        reason=payload.reason,
        status=initial_status,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.patch("/{unavail_id}", response_model=UnavailabilityResponse)
def update_unavailability_status(
    teacher_id: int,
    unavail_id: int,
    payload: UnavailabilityStatusUpdate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> TeacherUnavailability:
    item = db.get(TeacherUnavailability, unavail_id)
    if item is None or item.teacher_id != teacher_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy lịch bận.")
    item.status = payload.status
    db.commit()
    db.refresh(item)
    return item


@router.delete("/{unavail_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_unavailability(
    teacher_id: int,
    unavail_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    _ensure_teacher_access(current_user, teacher_id)
    item = db.get(TeacherUnavailability, unavail_id)
    if item is None or item.teacher_id != teacher_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy lịch bận.")
    db.delete(item)
    db.commit()

