from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.teacher import Teacher
from app.models.user import User
from app.schemas.stats import TeacherStatsResponse
from app.services.stats import get_teacher_stats_from_db

router = APIRouter(prefix="/stats/teachers", tags=["stats"])


@router.get("/me", response_model=TeacherStatsResponse)
def get_my_stats(
    as_of: date | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TeacherStatsResponse:
    if current_user.teacher_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tài khoản chưa được liên kết với hồ sơ giáo viên.",
        )
    effective_date = as_of or date.today()
    summary = get_teacher_stats_from_db(db, teacher_id=current_user.teacher_id, today=effective_date)
    return TeacherStatsResponse(
        teacher_id=current_user.teacher_id,
        as_of_date=effective_date,
        taught_sessions_to_date=summary.taught_sessions_to_date,
        taught_periods_to_date=summary.taught_periods_to_date,
        remaining_periods_current_week=summary.remaining_periods_current_week,
        current_week_id=summary.current_week_id,
    )


@router.get("/{teacher_id}", response_model=TeacherStatsResponse)
def get_teacher_stats(
    teacher_id: int,
    as_of: date | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TeacherStatsResponse:
    if current_user.role != "admin" and current_user.teacher_id != teacher_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bạn chỉ được phép xem thống kê của chính mình.",
        )
    if db.get(Teacher, teacher_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy giáo viên.")

    effective_date = as_of or date.today()
    summary = get_teacher_stats_from_db(db, teacher_id=teacher_id, today=effective_date)
    return TeacherStatsResponse(
        teacher_id=teacher_id,
        as_of_date=effective_date,
        taught_sessions_to_date=summary.taught_sessions_to_date,
        taught_periods_to_date=summary.taught_periods_to_date,
        remaining_periods_current_week=summary.remaining_periods_current_week,
        current_week_id=summary.current_week_id,
    )

