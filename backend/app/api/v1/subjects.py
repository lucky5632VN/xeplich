from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.academic import Assignment, ClassSubjectRequirement, Subject, TeacherSubject
from app.models.timetable import TimetableEntry
from app.models.user import User
from app.schemas.academic import SubjectCreate, SubjectResponse, SubjectUpdate

router = APIRouter(prefix="/subjects", tags=["subjects"])


@router.get("", response_model=list[SubjectResponse])
def list_subjects(
    is_active: bool | None = Query(default=None),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Subject]:
    stmt = select(Subject).order_by(Subject.code)
    if is_active is not None:
        stmt = stmt.where(Subject.is_active == is_active)
    return list(db.execute(stmt).scalars().all())


@router.post("", response_model=SubjectResponse, status_code=status.HTTP_201_CREATED)
def create_subject(
    payload: SubjectCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Subject:
    existing = db.execute(select(Subject).where(Subject.code == payload.code)).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Mã môn học '{payload.code}' đã tồn tại.",
        )
    subject = Subject(**payload.model_dump())
    db.add(subject)
    db.commit()
    db.refresh(subject)
    return subject


@router.patch("/{subject_id}", response_model=SubjectResponse)
def update_subject(
    subject_id: int,
    payload: SubjectUpdate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Subject:
    subject = db.get(Subject, subject_id)
    if subject is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy môn học.")

    updates = payload.model_dump(exclude_unset=True)
    if "code" in updates and updates["code"] != subject.code:
        dup = db.execute(select(Subject).where(Subject.code == updates["code"])).scalar_one_or_none()
        if dup is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Mã môn học '{updates['code']}' đã tồn tại.",
            )

    for key, value in updates.items():
        setattr(subject, key, value)
    db.commit()
    db.refresh(subject)
    return subject


@router.delete("/{subject_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_subject(
    subject_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    subject = db.get(Subject, subject_id)
    if subject is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy môn học.")

    refs: list[str] = []
    if db.execute(select(func.count()).select_from(TimetableEntry).where(TimetableEntry.subject_id == subject_id)).scalar_one() > 0:
        refs.append("timetable_entries (thời khoá biểu)")
    if db.execute(select(func.count()).select_from(Assignment).where(Assignment.subject_id == subject_id)).scalar_one() > 0:
        refs.append("assignments (phân công giảng dạy)")
    if db.execute(select(func.count()).select_from(ClassSubjectRequirement).where(ClassSubjectRequirement.subject_id == subject_id)).scalar_one() > 0:
        refs.append("class_subject_requirements (yêu cầu môn học)")
    if db.execute(select(func.count()).select_from(TeacherSubject).where(TeacherSubject.subject_id == subject_id)).scalar_one() > 0:
        refs.append("teacher_subjects (giáo viên dạy môn)")

    if refs:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Không thể xoá môn học vì còn dữ liệu tham chiếu tại: {', '.join(refs)}. Hãy dùng chức năng Ngừng hoạt động.",
        )

    try:
        db.delete(subject)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Không thể xoá môn học vì còn dữ liệu tham chiếu trong hệ thống.",
        )

