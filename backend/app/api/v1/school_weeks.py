from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.schedule_config import SchoolWeek
from app.models.timetable import TimetableChangeLog, TimetableEntry
from app.models.user import User
from app.schemas.schedule_config import SchoolWeekCreate, SchoolWeekResponse, SchoolWeekUpdate

router = APIRouter(prefix="/school-weeks", tags=["school-weeks"])


@router.get("", response_model=list[SchoolWeekResponse])
def list_school_weeks(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SchoolWeek]:
    return list(
        db.execute(
            select(SchoolWeek).order_by(SchoolWeek.year.desc(), SchoolWeek.week_number.desc())
        )
        .scalars()
        .all()
    )


@router.post("", response_model=SchoolWeekResponse, status_code=status.HTTP_201_CREATED)
def create_school_week(
    payload: SchoolWeekCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SchoolWeek:
    if payload.start_date.weekday() != 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ngày bắt đầu tuần (start_date) bắt buộc phải là Thứ 2.",
        )
    if payload.end_date < payload.start_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ngày kết thúc tuần phải sau hoặc bằng ngày bắt đầu.",
        )
    dup = db.execute(
        select(SchoolWeek).where(
            SchoolWeek.year == payload.year,
            SchoolWeek.week_number == payload.week_number,
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Tuần {payload.week_number} năm {payload.year} đã tồn tại.",
        )

    week = SchoolWeek(**payload.model_dump())
    db.add(week)
    db.commit()
    db.refresh(week)
    return week


@router.patch("/{week_id}", response_model=SchoolWeekResponse)
def update_school_week(
    week_id: int,
    payload: SchoolWeekUpdate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SchoolWeek:
    week = db.get(SchoolWeek, week_id)
    if week is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tuần học.")
    updates = payload.model_dump(exclude_unset=True)
    for key, value in updates.items():
        setattr(week, key, value)
    if week.start_date.weekday() != 0:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ngày bắt đầu tuần (start_date) bắt buộc phải là Thứ 2.",
        )
    if week.end_date < week.start_date:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ngày kết thúc tuần phải sau hoặc bằng ngày bắt đầu.",
        )
    db.commit()
    db.refresh(week)
    return week


@router.delete("/{week_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_school_week(
    week_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    week = db.get(SchoolWeek, week_id)
    if week is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tuần học.")
    refs: list[str] = []
    if db.execute(select(func.count()).select_from(TimetableEntry).where(TimetableEntry.school_week_id == week_id)).scalar_one() > 0:
        refs.append("timetable_entries (thời khoá biểu)")
    if db.execute(select(func.count()).select_from(TimetableChangeLog).where(TimetableChangeLog.school_week_id == week_id)).scalar_one() > 0:
        refs.append("timetable_change_logs (lịch sử thay đổi)")
    if refs:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Không thể xoá tuần học vì còn dữ liệu tham chiếu tại: {', '.join(refs)}.",
        )
    db.delete(week)
    db.commit()

