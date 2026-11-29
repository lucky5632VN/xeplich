from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.academic import ClassSubjectRequirement, SchoolClass, Subject
from app.models.user import User
from app.schemas.academic import (
    ClassSubjectRequirementCreate,
    ClassSubjectRequirementResponse,
    ClassSubjectRequirementUpdate,
)

router = APIRouter(prefix="/class-subject-requirements", tags=["class-subject-requirements"])


@router.get("", response_model=list[ClassSubjectRequirementResponse])
def list_requirements(
    class_id: int | None = Query(default=None),
    subject_id: int | None = Query(default=None),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ClassSubjectRequirement]:
    stmt = select(ClassSubjectRequirement)
    if class_id is not None:
        stmt = stmt.where(ClassSubjectRequirement.class_id == class_id)
    if subject_id is not None:
        stmt = stmt.where(ClassSubjectRequirement.subject_id == subject_id)
    return list(db.execute(stmt).scalars().all())


@router.post("", response_model=ClassSubjectRequirementResponse, status_code=status.HTTP_201_CREATED)
def create_requirement(
    payload: ClassSubjectRequirementCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ClassSubjectRequirement:
    if db.get(SchoolClass, payload.class_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy lớp học.")
    if db.get(Subject, payload.subject_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy môn học.")

    existing = db.get(ClassSubjectRequirement, (payload.class_id, payload.subject_id))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Yêu cầu số tiết cho cặp lớp - môn này đã tồn tại.",
        )

    req = ClassSubjectRequirement(**payload.model_dump())
    db.add(req)
    db.commit()
    db.refresh(req)
    return req


@router.patch("/{class_id}/{subject_id}", response_model=ClassSubjectRequirementResponse)
def update_requirement(
    class_id: int,
    subject_id: int,
    payload: ClassSubjectRequirementUpdate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ClassSubjectRequirement:
    req = db.get(ClassSubjectRequirement, (class_id, subject_id))
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy yêu cầu môn học cho lớp này.",
        )
    req.periods_per_week = payload.periods_per_week
    db.commit()
    db.refresh(req)
    return req


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def delete_requirement(
    class_id: int = Query(...),
    subject_id: int = Query(...),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    req = db.get(ClassSubjectRequirement, (class_id, subject_id))
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy yêu cầu môn học cho lớp này.",
        )
    db.delete(req)
    db.commit()

