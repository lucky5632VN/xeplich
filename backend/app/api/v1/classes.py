from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.academic import Assignment, ClassSubjectRequirement, SchoolClass
from app.models.room import Room
from app.models.teacher import Teacher
from app.models.timetable import TimetableEntry
from app.models.user import User
from app.schemas.academic import SchoolClassCreate, SchoolClassResponse, SchoolClassUpdate

router = APIRouter(prefix="/classes", tags=["classes"])


def _validate_class_fks(
    db: Session,
    homeroom_teacher_id: int | None,
    default_room_id: int | None,
) -> None:
    if homeroom_teacher_id is not None and db.get(Teacher, homeroom_teacher_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy giáo viên chủ nhiệm.",
        )
    if default_room_id is not None and db.get(Room, default_room_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy phòng học mặc định.",
        )


@router.get("", response_model=list[SchoolClassResponse])
def list_classes(
    is_active: bool | None = Query(default=None),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SchoolClass]:
    stmt = select(SchoolClass).order_by(SchoolClass.name)
    if is_active is not None:
        stmt = stmt.where(SchoolClass.is_active == is_active)
    return list(db.execute(stmt).scalars().all())


@router.post("", response_model=SchoolClassResponse, status_code=status.HTTP_201_CREATED)
def create_class(
    payload: SchoolClassCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SchoolClass:
    existing = db.execute(
        select(SchoolClass).where(SchoolClass.name == payload.name)
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Tên lớp '{payload.name}' đã tồn tại.",
        )
    _validate_class_fks(db, payload.homeroom_teacher_id, payload.default_room_id)

    school_class = SchoolClass(**payload.model_dump())
    db.add(school_class)
    db.commit()
    db.refresh(school_class)
    return school_class


@router.patch("/{class_id}", response_model=SchoolClassResponse)
def update_class(
    class_id: int,
    payload: SchoolClassUpdate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SchoolClass:
    school_class = db.get(SchoolClass, class_id)
    if school_class is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy lớp học.")

    updates = payload.model_dump(exclude_unset=True)
    if "name" in updates and updates["name"] != school_class.name:
        dup = db.execute(
            select(SchoolClass).where(SchoolClass.name == updates["name"])
        ).scalar_one_or_none()
        if dup is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Tên lớp '{updates['name']}' đã tồn tại.",
            )

    _validate_class_fks(
        db,
        updates.get("homeroom_teacher_id"),
        updates.get("default_room_id"),
    )
    for key, value in updates.items():
        setattr(school_class, key, value)
    db.commit()
    db.refresh(school_class)
    return school_class


@router.delete("/{class_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_class(
    class_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    school_class = db.get(SchoolClass, class_id)
    if school_class is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy lớp học.")

    refs: list[str] = []
    if db.execute(select(func.count()).select_from(TimetableEntry).where(TimetableEntry.class_id == class_id)).scalar_one() > 0:
        refs.append("timetable_entries (thời khoá biểu)")
    if db.execute(select(func.count()).select_from(Assignment).where(Assignment.class_id == class_id)).scalar_one() > 0:
        refs.append("assignments (phân công giảng dạy)")
    if db.execute(select(func.count()).select_from(ClassSubjectRequirement).where(ClassSubjectRequirement.class_id == class_id)).scalar_one() > 0:
        refs.append("class_subject_requirements (yêu cầu môn học)")

    if refs:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Không thể xoá lớp học vì còn dữ liệu tham chiếu tại: {', '.join(refs)}. Hãy dùng chức năng Ngừng hoạt động.",
        )

    try:
        db.delete(school_class)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Không thể xoá lớp học vì còn dữ liệu tham chiếu trong hệ thống.",
        )

