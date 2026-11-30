from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.academic import (
    ClassSubjectRequirement,
    CurriculumGroup,
    CurriculumGroupRequirement,
    SchoolClass,
    Subject,
)
from app.models.user import User
from app.schemas.academic import (
    CurriculumGroupCreate,
    CurriculumGroupRequirementItem,
    CurriculumGroupRequirementResponse,
    CurriculumGroupResponse,
    CurriculumGroupUpdate,
)

router = APIRouter(prefix="/curriculum-groups", tags=["curriculum-groups"])


@router.get("", response_model=list[CurriculumGroupResponse])
def list_curriculum_groups(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CurriculumGroup]:
    return list(db.execute(select(CurriculumGroup).order_by(CurriculumGroup.code)).scalars().all())


@router.post("", response_model=CurriculumGroupResponse, status_code=status.HTTP_201_CREATED)
def create_curriculum_group(
    payload: CurriculumGroupCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> CurriculumGroup:
    dup = db.execute(
        select(CurriculumGroup).where(CurriculumGroup.code == payload.code)
    ).scalar_one_or_none()
    if dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Mã nhóm chương trình '{payload.code}' đã tồn tại.",
        )
    group = CurriculumGroup(**payload.model_dump())
    db.add(group)
    db.commit()
    db.refresh(group)
    return group


@router.patch("/{group_id}", response_model=CurriculumGroupResponse)
def update_curriculum_group(
    group_id: int,
    payload: CurriculumGroupUpdate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> CurriculumGroup:
    group = db.get(CurriculumGroup, group_id)
    if group is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy nhóm chương trình.",
        )
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(group, key, value)
    db.commit()
    db.refresh(group)
    return group


@router.delete("/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_curriculum_group(
    group_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    group = db.get(CurriculumGroup, group_id)
    if group is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy nhóm chương trình.",
        )
    cls_cnt = db.execute(
        select(func.count()).select_from(SchoolClass).where(SchoolClass.curriculum_group_id == group_id)
    ).scalar_one()
    if cls_cnt > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Không thể xoá nhóm chương trình vì còn lớp học tham chiếu (classes).",
        )
    db.delete(group)
    db.commit()


@router.get("/{group_id}/requirements", response_model=list[CurriculumGroupRequirementResponse])
def list_group_requirements(
    group_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CurriculumGroupRequirement]:
    if db.get(CurriculumGroup, group_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy nhóm chương trình.")
    return list(
        db.execute(
            select(CurriculumGroupRequirement).where(
                CurriculumGroupRequirement.curriculum_group_id == group_id
            )
        )
        .scalars()
        .all()
    )


@router.post("/{group_id}/requirements", response_model=CurriculumGroupRequirementResponse)
def upsert_group_requirement(
    group_id: int,
    payload: CurriculumGroupRequirementItem,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> CurriculumGroupRequirement:
    if db.get(CurriculumGroup, group_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy nhóm chương trình.")
    if db.get(Subject, payload.subject_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy môn học.")

    item = db.get(CurriculumGroupRequirement, (group_id, payload.subject_id))
    if item is None:
        item = CurriculumGroupRequirement(
            curriculum_group_id=group_id,
            subject_id=payload.subject_id,
            periods_per_week=payload.periods_per_week,
        )
        db.add(item)
    else:
        item.periods_per_week = payload.periods_per_week
    db.commit()
    db.refresh(item)
    return item


@router.post("/{group_id}/apply-to-classes")
def apply_group_requirements_to_classes(
    group_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Đồng bộ số tiết môn của nhóm chương trình sang class_subject_requirements của các lớp thuộc nhóm."""
    if db.get(CurriculumGroup, group_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy nhóm chương trình.")

    reqs = db.execute(
        select(CurriculumGroupRequirement).where(
            CurriculumGroupRequirement.curriculum_group_id == group_id
        )
    ).scalars().all()
    classes = db.execute(
        select(SchoolClass).where(SchoolClass.curriculum_group_id == group_id)
    ).scalars().all()

    synced = 0
    for cls in classes:
        for r in reqs:
            existing = db.get(ClassSubjectRequirement, (cls.id, r.subject_id))
            if existing is None:
                db.add(
                    ClassSubjectRequirement(
                        class_id=cls.id,
                        subject_id=r.subject_id,
                        periods_per_week=r.periods_per_week,
                    )
                )
            else:
                existing.periods_per_week = r.periods_per_week
            synced += 1

    db.commit()
    return {"classes_count": len(classes), "synced_requirements": synced}

