from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.academic import Subject, TeacherSubject
from app.models.teacher import Teacher
from app.models.user import User
from app.schemas.academic import TeacherSubjectCreate, TeacherSubjectResponse

router = APIRouter(prefix="/teacher-subjects", tags=["teacher-subjects"])


@router.get("", response_model=list[TeacherSubjectResponse])
def list_teacher_subjects(
    teacher_id: int | None = Query(default=None),
    subject_id: int | None = Query(default=None),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TeacherSubject]:
    stmt = select(TeacherSubject)
    if teacher_id is not None:
        stmt = stmt.where(TeacherSubject.teacher_id == teacher_id)
    if subject_id is not None:
        stmt = stmt.where(TeacherSubject.subject_id == subject_id)
    return list(db.execute(stmt).scalars().all())


@router.post("", response_model=TeacherSubjectResponse, status_code=status.HTTP_201_CREATED)
def add_teacher_subject(
    payload: TeacherSubjectCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> TeacherSubject:
    if db.get(Teacher, payload.teacher_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy giáo viên.")
    if db.get(Subject, payload.subject_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy môn học.")

    existing = db.get(TeacherSubject, (payload.teacher_id, payload.subject_id))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Giáo viên đã được gán môn học này.",
        )

    link = TeacherSubject(teacher_id=payload.teacher_id, subject_id=payload.subject_id)
    db.add(link)
    db.commit()
    return link


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def remove_teacher_subject(
    teacher_id: int = Query(...),
    subject_id: int = Query(...),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    link = db.get(TeacherSubject, (teacher_id, subject_id))
    if link is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy liên kết giáo viên - môn học.",
        )
    db.delete(link)
    db.commit()

