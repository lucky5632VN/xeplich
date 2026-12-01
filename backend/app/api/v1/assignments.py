from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.academic import Assignment, SchoolClass, Subject, TeacherSubject
from app.models.room import Room
from app.models.teacher import Teacher
from app.models.user import User
from app.schemas.academic import AssignmentCreate, AssignmentResponse, AssignmentUpdate

router = APIRouter(prefix="/assignments", tags=["assignments"])


def _validate_teacher_teaches_subject(db: Session, teacher_id: int, subject_id: int) -> None:
    if db.get(Teacher, teacher_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy giáo viên.")
    if db.get(TeacherSubject, (teacher_id, subject_id)) is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Giáo viên được chọn chưa được khai báo dạy môn học này.",
        )


@router.get("", response_model=list[AssignmentResponse])
def list_assignments(
    class_id: int | None = Query(default=None),
    teacher_id: int | None = Query(default=None),
    subject_id: int | None = Query(default=None),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Assignment]:
    stmt = select(Assignment).order_by(Assignment.id)
    if class_id is not None:
        stmt = stmt.where(Assignment.class_id == class_id)
    if teacher_id is not None:
        stmt = stmt.where(Assignment.teacher_id == teacher_id)
    if subject_id is not None:
        stmt = stmt.where(Assignment.subject_id == subject_id)
    return list(db.execute(stmt).scalars().all())


@router.post("", response_model=AssignmentResponse, status_code=status.HTTP_201_CREATED)
def create_assignment(
    payload: AssignmentCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Assignment:
    if db.get(SchoolClass, payload.class_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy lớp học.")
    if db.get(Subject, payload.subject_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy môn học.")
    if payload.room_id is not None and db.get(Room, payload.room_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy phòng học.")

    _validate_teacher_teaches_subject(db, payload.teacher_id, payload.subject_id)

    existing = db.execute(
        select(Assignment).where(
            Assignment.class_id == payload.class_id,
            Assignment.subject_id == payload.subject_id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cặp lớp - môn này đã có phân công giáo viên.",
        )

    assignment = Assignment(**payload.model_dump())
    db.add(assignment)
    db.commit()
    db.refresh(assignment)
    return assignment


class BulkAssignByTeacherRequest(BaseModel):
    teacher_id: int
    subject_id: int
    class_ids: list[int]


@router.put("/by-teacher")
def bulk_assign_by_teacher(
    payload: BulkAssignByTeacherRequest,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Phân công hàng loạt nhiều lớp cho 1 (giáo viên, môn)."""
    if db.get(Teacher, payload.teacher_id) is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy giáo viên.")
    if db.get(Subject, payload.subject_id) is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy môn học.")

    exists_ts = db.scalar(
        select(TeacherSubject).where(
            TeacherSubject.teacher_id == payload.teacher_id,
            TeacherSubject.subject_id == payload.subject_id,
        )
    )
    if not exists_ts:
        db.add(TeacherSubject(teacher_id=payload.teacher_id, subject_id=payload.subject_id))
        db.flush()

    target_cids = set(payload.class_ids)
    old_mine = db.scalars(
        select(Assignment).where(
            Assignment.teacher_id == payload.teacher_id,
            Assignment.subject_id == payload.subject_id,
        )
    ).all()
    removed = 0
    for a in old_mine:
        if a.class_id not in target_cids:
            db.delete(a)
            removed += 1

    assigned = 0
    for cid in sorted(target_cids):
        existing = db.scalar(
            select(Assignment).where(
                Assignment.class_id == cid,
                Assignment.subject_id == payload.subject_id,
            )
        )
        if existing:
            existing.teacher_id = payload.teacher_id
        else:
            db.add(
                Assignment(
                    class_id=cid,
                    subject_id=payload.subject_id,
                    teacher_id=payload.teacher_id,
                )
            )
        assigned += 1

    db.commit()
    return {"assigned_count": assigned, "removed_count": removed}


@router.patch("/{assignment_id}", response_model=AssignmentResponse)
def update_assignment(
    assignment_id: int,
    payload: AssignmentUpdate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Assignment:
    assignment = db.get(Assignment, assignment_id)
    if assignment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy phân công.")

    updates = payload.model_dump(exclude_unset=True)
    if "teacher_id" in updates and updates["teacher_id"] is not None:
        _validate_teacher_teaches_subject(db, updates["teacher_id"], assignment.subject_id)
    if "room_id" in updates and updates["room_id"] is not None:
        if db.get(Room, updates["room_id"]) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy phòng học.")

    for key, value in updates.items():
        setattr(assignment, key, value)
    db.commit()
    db.refresh(assignment)
    return assignment


@router.delete("/{assignment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_assignment(
    assignment_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    assignment = db.get(Assignment, assignment_id)
    if assignment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy phân công.")
    db.delete(assignment)
    db.commit()

