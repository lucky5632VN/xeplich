from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.academic import SchoolClass, Subject
from app.models.schedule_config import Period
from app.models.teacher import Teacher
from app.models.timetable import LessonGroup, LessonGroupClass, TimetableEntry
from app.models.user import User
from app.schemas.timetable import LessonGroupCreate, LessonGroupResponse
from app.services.conflict_checker import CandidateEntry, ExistingEntry
from app.services.timetable import ensure_week_exists, load_validation_context, validate_candidate

router = APIRouter(prefix="/lesson-groups", tags=["lesson-groups"])


@router.get("", response_model=list[LessonGroupResponse])
def list_lesson_groups(
    school_week_id: int | None = Query(default=None),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[LessonGroupResponse]:
    stmt = select(LessonGroup).order_by(LessonGroup.id.desc())
    if school_week_id is not None:
        stmt = stmt.where(LessonGroup.school_week_id == school_week_id)
    groups = list(db.execute(stmt).scalars().all())
    result: list[LessonGroupResponse] = []
    for g in groups:
        c_ids = list(
            db.execute(
                select(LessonGroupClass.class_id).where(LessonGroupClass.group_id == g.id)
            )
            .scalars()
            .all()
        )
        result.append(
            LessonGroupResponse(
                id=g.id,
                school_week_id=g.school_week_id,
                weekday=g.weekday,
                period_id=g.period_id,
                teacher_id=g.teacher_id,
                subject_id=g.subject_id,
                kind=g.kind,
                class_ids=c_ids,
            )
        )
    return result


@router.post("", response_model=LessonGroupResponse, status_code=status.HTTP_201_CREATED)
def create_lesson_group(
    payload: LessonGroupCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> LessonGroupResponse:
    ensure_week_exists(db, payload.school_week_id)
    if db.get(Period, payload.period_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tiết học.")
    if db.get(Teacher, payload.teacher_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy giáo viên.")
    if db.get(Subject, payload.subject_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy môn học.")

    unique_class_ids = list(dict.fromkeys(payload.class_ids))
    if payload.kind != "hsg" and len(unique_class_ids) == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Cần chọn ít nhất 1 lớp (trừ lịch Bồi dưỡng HSG).",
        )
    for cid in unique_class_ids:
        if db.get(SchoolClass, cid) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Không tìm thấy lớp #{cid}.")

    if len(unique_class_ids) == 0:
        busy_entry = db.scalar(
            select(TimetableEntry).where(
                TimetableEntry.school_week_id == payload.school_week_id,
                TimetableEntry.weekday == payload.weekday,
                TimetableEntry.period_id == payload.period_id,
                TimetableEntry.teacher_id == payload.teacher_id,
            )
        )
        busy_group = db.scalar(
            select(LessonGroup).where(
                LessonGroup.school_week_id == payload.school_week_id,
                LessonGroup.weekday == payload.weekday,
                LessonGroup.period_id == payload.period_id,
                LessonGroup.teacher_id == payload.teacher_id,
            )
        )
        if busy_entry is not None or busy_group is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Giáo viên đã có lịch dạy ở khung giờ này.",
            )

    group = LessonGroup(
        school_week_id=payload.school_week_id,
        weekday=payload.weekday,
        period_id=payload.period_id,
        teacher_id=payload.teacher_id,
        subject_id=payload.subject_id,
        kind=payload.kind,
    )
    db.add(group)
    db.flush()

    ctx = load_validation_context(db, payload.school_week_id)

    for cid in unique_class_ids:
        # Buổi học nhóm (hsg/support/makeup/exam_prep/gdqp/normal) không bắt buộc có Assignment trước
        # nên tạm thêm triple vào context nếu kind != 'normal'
        if payload.kind != "normal":
            ctx.assigned_triples.add((cid, payload.subject_id, payload.teacher_id))

        candidate = CandidateEntry(
            entry_id=None,
            school_week_id=payload.school_week_id,
            weekday=payload.weekday,
            period_id=payload.period_id,
            class_id=cid,
            subject_id=payload.subject_id,
            teacher_id=payload.teacher_id,
            lesson_group_id=group.id,
        )
        res = validate_candidate(ctx, candidate)
        if res.has_hard_errors:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "message": f"Không thể xếp buổi nhóm cho lớp #{cid} do vi phạm ràng buộc cứng.",
                    "hard_errors": [{"code": e.code, "message": e.message} for e in res.hard_errors],
                },
            )

        db.add(LessonGroupClass(group_id=group.id, class_id=cid))
        entry = TimetableEntry(
            school_week_id=payload.school_week_id,
            weekday=payload.weekday,
            period_id=payload.period_id,
            class_id=cid,
            subject_id=payload.subject_id,
            teacher_id=payload.teacher_id,
            lesson_group_id=group.id,
            is_locked=False,
        )
        db.add(entry)
        db.flush()
        ctx.existing_entries.append(
            ExistingEntry(
                id=entry.id,
                weekday=entry.weekday,
                period_id=entry.period_id,
                class_id=entry.class_id,
                subject_id=entry.subject_id,
                teacher_id=entry.teacher_id,
                lesson_group_id=group.id,
            )
        )

    db.commit()
    return LessonGroupResponse(
        id=group.id,
        school_week_id=group.school_week_id,
        weekday=group.weekday,
        period_id=group.period_id,
        teacher_id=group.teacher_id,
        subject_id=group.subject_id,
        kind=group.kind,
        class_ids=unique_class_ids,
    )


@router.delete("/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_lesson_group(
    group_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    group = db.get(LessonGroup, group_id)
    if group is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy buổi học nhóm.")
    db.execute(delete(TimetableEntry).where(TimetableEntry.lesson_group_id == group_id))
    db.delete(group)
    db.commit()

