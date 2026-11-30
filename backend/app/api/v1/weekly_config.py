from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.user import User
from app.models.weekly_config import (
    AfternoonRequest,
    SchoolWeekAssignment,
    SchoolWeekClassRequirement,
    SchoolWeekRule,
    TeacherWeekRule,
)
from app.services.timetable import ensure_week_exists

router = APIRouter(tags=["weekly-config"])


# --- Schemas ---
class WeekClassReqIn(BaseModel):
    class_id: int
    subject_id: int
    periods: int = Field(..., ge=0)
    block_size: int = Field(default=1, ge=1, le=2)
    session: str = Field(default="morning", pattern="^(morning|afternoon)$")
    kind: str = Field(default="normal", pattern="^(normal|makeup|extra|review)$")


class WeekClassReqOut(WeekClassReqIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    school_week_id: int


class WeekAssignmentIn(BaseModel):
    class_id: int
    subject_id: int
    teacher_id: int
    periods_quota: int | None = Field(default=None, ge=0)


class WeekAssignmentOut(WeekAssignmentIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    school_week_id: int


class TeacherWeekRuleIn(BaseModel):
    teacher_id: int
    max_per_day: int | None = Field(default=None, ge=0)
    max_per_week: int | None = Field(default=None, ge=0)
    max_consecutive: int | None = Field(default=None, ge=1)


class TeacherWeekRuleOut(TeacherWeekRuleIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    school_week_id: int


class SchoolWeekRuleIn(BaseModel):
    rule_key: str = Field(..., min_length=1, max_length=100)
    value: dict | list | int | float | bool | str | None = None
    scope_type: str = Field(default="school", pattern="^(school|grade|class)$")
    grade: str | None = None
    class_id: int | None = None


class SchoolWeekRuleOut(SchoolWeekRuleIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    school_week_id: int


class AfternoonRequestIn(BaseModel):
    class_id: int
    subject_id: int
    periods: int = Field(..., gt=0)
    block_size: int = Field(default=2, ge=1, le=2)
    kind: str = Field(default="normal", pattern="^(normal|makeup|extra|review)$")
    note: str | None = None


class AfternoonRequestOut(AfternoonRequestIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    school_week_id: int


# --- Class Requirements ---
@router.get("/school-weeks/{week_id}/class-requirements", response_model=list[WeekClassReqOut])
def list_week_class_requirements(
    week_id: int,
    class_id: int | None = Query(default=None),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SchoolWeekClassRequirement]:
    ensure_week_exists(db, week_id)
    stmt = select(SchoolWeekClassRequirement).where(
        SchoolWeekClassRequirement.school_week_id == week_id
    )
    if class_id is not None:
        stmt = stmt.where(SchoolWeekClassRequirement.class_id == class_id)
    return list(db.scalars(stmt).all())


@router.put("/school-weeks/{week_id}/class-requirements", response_model=list[WeekClassReqOut])
def upsert_week_class_requirements(
    week_id: int,
    items: list[WeekClassReqIn],
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[SchoolWeekClassRequirement]:
    ensure_week_exists(db, week_id)
    saved: list[SchoolWeekClassRequirement] = []
    for item in items:
        existing = db.scalar(
            select(SchoolWeekClassRequirement).where(
                SchoolWeekClassRequirement.school_week_id == week_id,
                SchoolWeekClassRequirement.class_id == item.class_id,
                SchoolWeekClassRequirement.subject_id == item.subject_id,
                SchoolWeekClassRequirement.session == item.session,
                SchoolWeekClassRequirement.kind == item.kind,
            )
        )
        if existing:
            existing.periods = item.periods
            existing.block_size = item.block_size
            saved.append(existing)
        else:
            row = SchoolWeekClassRequirement(school_week_id=week_id, **item.model_dump())
            db.add(row)
            saved.append(row)
    db.commit()
    for s in saved:
        db.refresh(s)
    return saved


@router.post(
    "/school-weeks/{week_id}/class-requirements/copy-from/{source_week_id}",
    response_model=list[WeekClassReqOut],
)
def copy_week_class_requirements(
    week_id: int,
    source_week_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[SchoolWeekClassRequirement]:
    ensure_week_exists(db, week_id)
    ensure_week_exists(db, source_week_id)
    src_rows = db.scalars(
        select(SchoolWeekClassRequirement).where(
            SchoolWeekClassRequirement.school_week_id == source_week_id
        )
    ).all()
    payload = [
        WeekClassReqIn(
            class_id=r.class_id,
            subject_id=r.subject_id,
            periods=r.periods,
            block_size=r.block_size,
            session=r.session,
            kind=r.kind,
        )
        for r in src_rows
    ]
    return upsert_week_class_requirements(week_id, payload, _, db)


# --- Assignments ---
@router.get("/school-weeks/{week_id}/assignments", response_model=list[WeekAssignmentOut])
def list_week_assignments(
    week_id: int,
    class_id: int | None = Query(default=None),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SchoolWeekAssignment]:
    ensure_week_exists(db, week_id)
    stmt = select(SchoolWeekAssignment).where(SchoolWeekAssignment.school_week_id == week_id)
    if class_id is not None:
        stmt = stmt.where(SchoolWeekAssignment.class_id == class_id)
    return list(db.scalars(stmt).all())


@router.put("/school-weeks/{week_id}/assignments", response_model=list[WeekAssignmentOut])
def upsert_week_assignments(
    week_id: int,
    items: list[WeekAssignmentIn],
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[SchoolWeekAssignment]:
    ensure_week_exists(db, week_id)
    saved: list[SchoolWeekAssignment] = []
    for item in items:
        existing = db.scalar(
            select(SchoolWeekAssignment).where(
                SchoolWeekAssignment.school_week_id == week_id,
                SchoolWeekAssignment.class_id == item.class_id,
                SchoolWeekAssignment.subject_id == item.subject_id,
                SchoolWeekAssignment.teacher_id == item.teacher_id,
            )
        )
        if existing:
            existing.periods_quota = item.periods_quota
            saved.append(existing)
        else:
            row = SchoolWeekAssignment(school_week_id=week_id, **item.model_dump())
            db.add(row)
            saved.append(row)
    db.commit()
    for s in saved:
        db.refresh(s)
    return saved


@router.delete(
    "/school-weeks/{week_id}/assignments/{assign_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_week_assignment(
    week_id: int,
    assign_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    row = db.get(SchoolWeekAssignment, assign_id)
    if not row or row.school_week_id != week_id:
        raise HTTPException(status_code=404, detail="Không tìm thấy phân công tuần")
    db.delete(row)
    db.commit()


# --- Teacher Week Rules ---
@router.get("/school-weeks/{week_id}/teacher-rules", response_model=list[TeacherWeekRuleOut])
def list_teacher_week_rules(
    week_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TeacherWeekRule]:
    ensure_week_exists(db, week_id)
    return list(
        db.scalars(
            select(TeacherWeekRule).where(TeacherWeekRule.school_week_id == week_id)
        ).all()
    )


@router.put("/school-weeks/{week_id}/teacher-rules", response_model=list[TeacherWeekRuleOut])
def upsert_teacher_week_rules(
    week_id: int,
    items: list[TeacherWeekRuleIn],
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[TeacherWeekRule]:
    ensure_week_exists(db, week_id)
    saved: list[TeacherWeekRule] = []
    for item in items:
        existing = db.scalar(
            select(TeacherWeekRule).where(
                TeacherWeekRule.school_week_id == week_id,
                TeacherWeekRule.teacher_id == item.teacher_id,
            )
        )
        if existing:
            existing.max_per_day = item.max_per_day
            existing.max_per_week = item.max_per_week
            existing.max_consecutive = item.max_consecutive
            saved.append(existing)
        else:
            row = TeacherWeekRule(school_week_id=week_id, **item.model_dump())
            db.add(row)
            saved.append(row)
    db.commit()
    for s in saved:
        db.refresh(s)
    return saved


# --- School Week Rules ---
@router.get("/school-weeks/{week_id}/rules", response_model=list[SchoolWeekRuleOut])
def list_school_week_rules(
    week_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SchoolWeekRule]:
    ensure_week_exists(db, week_id)
    return list(
        db.scalars(
            select(SchoolWeekRule).where(SchoolWeekRule.school_week_id == week_id)
        ).all()
    )


@router.put("/school-weeks/{week_id}/rules", response_model=list[SchoolWeekRuleOut])
def upsert_school_week_rules(
    week_id: int,
    items: list[SchoolWeekRuleIn],
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[SchoolWeekRule]:
    ensure_week_exists(db, week_id)
    saved: list[SchoolWeekRule] = []
    for item in items:
        existing = db.scalar(
            select(SchoolWeekRule).where(
                SchoolWeekRule.school_week_id == week_id,
                SchoolWeekRule.rule_key == item.rule_key,
                SchoolWeekRule.scope_type == item.scope_type,
                SchoolWeekRule.grade == item.grade,
                SchoolWeekRule.class_id == item.class_id,
            )
        )
        if existing:
            existing.value = item.value
            saved.append(existing)
        else:
            row = SchoolWeekRule(school_week_id=week_id, **item.model_dump())
            db.add(row)
            saved.append(row)
    db.commit()
    for s in saved:
        db.refresh(s)
    return saved


# --- Afternoon Requests ---
@router.get("/school-weeks/{week_id}/afternoon-requests", response_model=list[AfternoonRequestOut])
def list_afternoon_requests(
    week_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AfternoonRequest]:
    ensure_week_exists(db, week_id)
    return list(
        db.scalars(
            select(AfternoonRequest).where(AfternoonRequest.school_week_id == week_id)
        ).all()
    )


@router.post(
    "/school-weeks/{week_id}/afternoon-requests",
    response_model=AfternoonRequestOut,
    status_code=status.HTTP_201_CREATED,
)
def create_afternoon_request(
    week_id: int,
    payload: AfternoonRequestIn,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AfternoonRequest:
    ensure_week_exists(db, week_id)
    row = AfternoonRequest(school_week_id=week_id, **payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.delete(
    "/school-weeks/{week_id}/afternoon-requests/{req_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_afternoon_request(
    week_id: int,
    req_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    row = db.get(AfternoonRequest, req_id)
    if not row or row.school_week_id != week_id:
        raise HTTPException(status_code=404, detail="Không tìm thấy yêu cầu buổi chiều")
    db.delete(row)
    db.commit()

