from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.academic import Assignment, SchoolClass, TeacherSubject
from app.models.teacher import Teacher
from app.models.timetable import TeacherUnavailability, TimetableEntry
from app.models.user import User
from app.schemas.academic import TeacherCreate, TeacherResponse, TeacherUpdate

router = APIRouter(prefix="/teachers", tags=["teachers"])


@router.get("", response_model=list[TeacherResponse])
def list_teachers(
    is_active: bool | None = Query(default=None),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Teacher]:
    stmt = select(Teacher).order_by(Teacher.code)
    if is_active is not None:
        stmt = stmt.where(Teacher.is_active == is_active)
    return list(db.execute(stmt).scalars().all())


@router.get("/{teacher_id}", response_model=TeacherResponse)
def get_teacher(
    teacher_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Teacher:
    teacher = db.get(Teacher, teacher_id)
    if teacher is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy giáo viên.")
    return teacher


@router.post("", response_model=TeacherResponse, status_code=status.HTTP_201_CREATED)
def create_teacher(
    payload: TeacherCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Teacher:
    existing = db.execute(select(Teacher).where(Teacher.code == payload.code)).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Mã giáo viên '{payload.code}' đã tồn tại.",
        )
    teacher = Teacher(**payload.model_dump())
    db.add(teacher)
    db.commit()
    db.refresh(teacher)
    return teacher


@router.patch("/{teacher_id}", response_model=TeacherResponse)
def update_teacher(
    teacher_id: int,
    payload: TeacherUpdate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Teacher:
    teacher = db.get(Teacher, teacher_id)
    if teacher is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy giáo viên.")

    updates = payload.model_dump(exclude_unset=True)
    if "code" in updates and updates["code"] != teacher.code:
        dup = db.execute(select(Teacher).where(Teacher.code == updates["code"])).scalar_one_or_none()
        if dup is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Mã giáo viên '{updates['code']}' đã tồn tại.",
            )

    for key, value in updates.items():
        setattr(teacher, key, value)
    db.commit()
    db.refresh(teacher)
    return teacher


@router.delete("/{teacher_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_teacher(
    teacher_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    teacher = db.get(Teacher, teacher_id)
    if teacher is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy giáo viên.")

    refs: list[str] = []
    if db.execute(select(func.count()).select_from(TimetableEntry).where(TimetableEntry.teacher_id == teacher_id)).scalar_one() > 0:
        refs.append("timetable_entries (thời khoá biểu)")
    if db.execute(select(func.count()).select_from(Assignment).where(Assignment.teacher_id == teacher_id)).scalar_one() > 0:
        refs.append("assignments (phân công giảng dạy)")
    if db.execute(select(func.count()).select_from(SchoolClass).where(SchoolClass.homeroom_teacher_id == teacher_id)).scalar_one() > 0:
        refs.append("classes (giáo viên chủ nhiệm)")
    if db.execute(select(func.count()).select_from(TeacherUnavailability).where(TeacherUnavailability.teacher_id == teacher_id)).scalar_one() > 0:
        refs.append("teacher_unavailability (lịch bận)")
    if db.execute(select(func.count()).select_from(TeacherSubject).where(TeacherSubject.teacher_id == teacher_id)).scalar_one() > 0:
        refs.append("teacher_subjects (môn giảng dạy)")
    if db.execute(select(func.count()).select_from(User).where(User.teacher_id == teacher_id)).scalar_one() > 0:
        refs.append("users (tài khoản đăng nhập)")

    if refs:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Không thể xoá giáo viên vì còn dữ liệu tham chiếu tại: {', '.join(refs)}. Hãy dùng chức năng Ngừng hoạt động.",
        )

    try:
        db.delete(teacher)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Không thể xoá giáo viên vì còn dữ liệu tham chiếu trong hệ thống.",
        )

