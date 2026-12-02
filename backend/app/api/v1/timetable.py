from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.timetable import TimetableChangeLog, TimetableEntry, TimetableVersion
from app.models.user import User
from app.schemas.timetable import (
    ConflictIssueSchema,
    CopyWeekResponse,
    TimetableChangeLogResponse,
    TimetableEntryCreate,
    TimetableEntryMutationResponse,
    TimetableEntryResponse,
    TimetableEntryUpdate,
)
from app.services.conflict_checker import CandidateEntry, ExistingEntry
from app.services.history import log_timetable_change
from app.services.timetable import (
    ensure_week_exists,
    load_validation_context,
    serialize_entry,
    validate_candidate,
)

router = APIRouter(tags=["timetable"])


@router.get("/school-weeks/{week_id}/timetable", response_model=list[TimetableEntryResponse])
def get_week_timetable(
    week_id: int,
    class_id: int | None = Query(default=None),
    teacher_id: int | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TimetableEntry]:
    ensure_week_exists(db, week_id)

    stmt = select(TimetableEntry).where(TimetableEntry.school_week_id == week_id)

    if current_user.role != "admin":
        if current_user.teacher_id is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tài khoản chưa được liên kết với hồ sơ giáo viên.",
            )
        if teacher_id is not None and teacher_id != current_user.teacher_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bạn chỉ được phép xem thời khoá biểu của chính mình.",
            )
        versions = db.scalars(
            select(TimetableVersion).where(TimetableVersion.school_week_id == week_id)
        ).all()
        if versions and not any(v.status == "published" for v in versions):
            return []
        stmt = stmt.where(TimetableEntry.teacher_id == current_user.teacher_id)
    else:
        if teacher_id is not None:
            stmt = stmt.where(TimetableEntry.teacher_id == teacher_id)

    if class_id is not None:
        stmt = stmt.where(TimetableEntry.class_id == class_id)

    stmt = stmt.order_by(TimetableEntry.weekday, TimetableEntry.period_id, TimetableEntry.class_id)
    return list(db.execute(stmt).scalars().all())


@router.post(
    "/school-weeks/{week_id}/timetable/entries",
    response_model=TimetableEntryMutationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_timetable_entry(
    week_id: int,
    payload: TimetableEntryCreate,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> TimetableEntryMutationResponse:
    ensure_week_exists(db, week_id)
    ctx = load_validation_context(db, week_id)

    candidate = CandidateEntry(
        entry_id=None,
        school_week_id=week_id,
        weekday=payload.weekday,
        period_id=payload.period_id,
        class_id=payload.class_id,
        subject_id=payload.subject_id,
        teacher_id=payload.teacher_id,
        room_id=payload.room_id,
    )
    result = validate_candidate(ctx, candidate)
    if result.has_hard_errors:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Không thể xếp tiết do vi phạm ràng buộc cứng.",
                "hard_errors": [{"code": e.code, "message": e.message} for e in result.hard_errors],
                "soft_warnings": [
                    {"code": w.code, "message": w.message} for w in result.soft_warnings
                ],
            },
        )

    entry = TimetableEntry(school_week_id=week_id, **payload.model_dump())
    db.add(entry)
    db.flush()

    log_timetable_change(
        db,
        school_week_id=week_id,
        user_id=current_user.id,
        action="manual_create",
        summary=f"Xếp tiết thủ công cho lớp {payload.class_id}, thứ {payload.weekday}.",
        before_data=None,
        after_data=serialize_entry(entry),
    )
    db.commit()
    db.refresh(entry)

    return TimetableEntryMutationResponse(
        entry=TimetableEntryResponse.model_validate(entry),
        soft_warnings=[
            ConflictIssueSchema(code=w.code, message=w.message) for w in result.soft_warnings
        ],
    )


@router.patch("/timetable/entries/{entry_id}", response_model=TimetableEntryMutationResponse)
def update_timetable_entry(
    entry_id: int,
    payload: TimetableEntryUpdate,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> TimetableEntryMutationResponse:
    entry = db.get(TimetableEntry, entry_id)
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy tiết trong thời khoá biểu.",
        )

    before = serialize_entry(entry)
    updates = payload.model_dump(exclude_unset=True)
    for key, value in updates.items():
        setattr(entry, key, value)

    # Kiểm tra xung đột nếu thay đổi các trường liên quan lịch
    ctx = load_validation_context(db, entry.school_week_id)
    candidate = CandidateEntry(
        entry_id=entry.id,
        school_week_id=entry.school_week_id,
        weekday=entry.weekday,
        period_id=entry.period_id,
        class_id=entry.class_id,
        subject_id=entry.subject_id,
        teacher_id=entry.teacher_id,
        room_id=entry.room_id,
    )
    result = validate_candidate(ctx, candidate)
    if result.has_hard_errors:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Không thể cập nhật tiết do vi phạm ràng buộc cứng.",
                "hard_errors": [{"code": e.code, "message": e.message} for e in result.hard_errors],
                "soft_warnings": [
                    {"code": w.code, "message": w.message} for w in result.soft_warnings
                ],
            },
        )

    log_timetable_change(
        db,
        school_week_id=entry.school_week_id,
        user_id=current_user.id,
        action="manual_update",
        summary=f"Cập nhật tiết TKB #{entry.id}.",
        before_data=before,
        after_data=serialize_entry(entry),
    )
    db.commit()
    db.refresh(entry)

    return TimetableEntryMutationResponse(
        entry=TimetableEntryResponse.model_validate(entry),
        soft_warnings=[
            ConflictIssueSchema(code=w.code, message=w.message) for w in result.soft_warnings
        ],
    )


class TimetableSwapRequest(BaseModel):
    entry_id_1: int
    entry_id_2: int | None = None
    target_weekday: int | None = None
    target_period_id: int | None = None


@router.post("/school-weeks/{week_id}/timetable/swap")
def swap_timetable_entries(
    week_id: int,
    payload: TimetableSwapRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Hoán đổi vị trí 2 tiết TKB hoặc chuyển 1 tiết sang ô trống (có kiểm tra xung đột)."""
    ensure_week_exists(db, week_id)
    e1 = db.get(TimetableEntry, payload.entry_id_1)
    if e1 is None or e1.school_week_id != week_id:
        raise HTTPException(status_code=404, detail="Không tìm thấy tiết thứ nhất trong tuần này.")
    if e1.is_locked:
        raise HTTPException(status_code=400, detail="Tiết thứ nhất đang bị khoá, vui lòng mở khoá trước.")

    if payload.entry_id_2 is not None:
        e2 = db.get(TimetableEntry, payload.entry_id_2)
        if e2 is None or e2.school_week_id != week_id:
            raise HTTPException(status_code=404, detail="Không tìm thấy tiết thứ hai trong tuần này.")
        if e2.is_locked:
            raise HTTPException(status_code=400, detail="Tiết thứ hai đang bị khoá, vui lòng mở khoá trước.")
        if e1.id == e2.id:
            return {"status": "no_change"}

        w1, p1 = e1.weekday, e1.period_id
        w2, p2 = e2.weekday, e2.period_id
        # Tạm dời để tránh đụng unique constraint khi flush trên SQLite
        e1.weekday = 8
        e1.period_id = p2
        db.flush()
        e2.weekday = w1
        e2.period_id = p1
        db.flush()
        e1.weekday = w2
        db.flush()

        ctx = load_validation_context(db, week_id)
        for ent in (e1, e2):
            res = validate_candidate(
                ctx,
                CandidateEntry(
                    entry_id=ent.id,
                    school_week_id=week_id,
                    weekday=ent.weekday,
                    period_id=ent.period_id,
                    class_id=ent.class_id,
                    subject_id=ent.subject_id,
                    teacher_id=ent.teacher_id,
                    room_id=ent.room_id,
                ),
            )
            if res.has_hard_errors:
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "message": "Không thể hoán đổi do vi phạm ràng buộc cứng.",
                        "hard_errors": [{"code": e.code, "message": e.message} for e in res.hard_errors],
                    },
                )
        log_timetable_change(
            db,
            school_week_id=week_id,
            user_id=current_user.id,
            action="manual_swap",
            summary=f"Hoán đổi tiết #{e1.id} và #{e2.id}.",
        )
        db.commit()
        return {"status": "swapped"}

    if payload.target_weekday is None or payload.target_period_id is None:
        raise HTTPException(status_code=400, detail="Cần chọn ô đích để chuyển tiết.")

    e1.weekday = payload.target_weekday
    e1.period_id = payload.target_period_id
    db.flush()
    ctx = load_validation_context(db, week_id)
    res = validate_candidate(
        ctx,
        CandidateEntry(
            entry_id=e1.id,
            school_week_id=week_id,
            weekday=e1.weekday,
            period_id=e1.period_id,
            class_id=e1.class_id,
            subject_id=e1.subject_id,
            teacher_id=e1.teacher_id,
            room_id=e1.room_id,
        ),
    )
    if res.has_hard_errors:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Không thể chuyển tiết sang ô này do vi phạm ràng buộc cứng.",
                "hard_errors": [{"code": e.code, "message": e.message} for e in res.hard_errors],
            },
        )
    log_timetable_change(
        db,
        school_week_id=week_id,
        user_id=current_user.id,
        action="manual_move",
        summary=f"Chuyển tiết #{e1.id} sang Thứ {payload.target_weekday}.",
    )
    db.commit()
    return {"status": "moved"}


class BulkLockRequest(BaseModel):
    is_locked: bool
    class_id: int | None = None
    weekday: int | None = None
    period_ids: list[int] | None = None


@router.post("/school-weeks/{week_id}/timetable/bulk-lock")
def bulk_lock_timetable_entries(
    week_id: int,
    payload: BulkLockRequest,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Khoá hoặc mở khoá hàng loạt các tiết trong tuần (theo lớp, theo thứ, hoặc theo danh sách tiết)."""
    ensure_week_exists(db, week_id)
    stmt = select(TimetableEntry).where(TimetableEntry.school_week_id == week_id)
    if payload.class_id is not None:
        stmt = stmt.where(TimetableEntry.class_id == payload.class_id)
    if payload.weekday is not None:
        stmt = stmt.where(TimetableEntry.weekday == payload.weekday)
    if payload.period_ids:
        stmt = stmt.where(TimetableEntry.period_id.in_(payload.period_ids))

    rows = db.scalars(stmt).all()
    for r in rows:
        r.is_locked = payload.is_locked
    db.commit()
    return {"updated_count": len(rows)}


@router.delete("/timetable/entries/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_timetable_entry(
    entry_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    entry = db.get(TimetableEntry, entry_id)
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy tiết trong thời khoá biểu.",
        )

    before = serialize_entry(entry)
    week_id = entry.school_week_id
    db.delete(entry)
    log_timetable_change(
        db,
        school_week_id=week_id,
        user_id=current_user.id,
        action="manual_delete",
        summary=f"Xoá tiết TKB #{entry_id}.",
        before_data=before,
        after_data=None,
    )
    db.commit()


@router.post(
    "/school-weeks/{week_id}/timetable/copy-from/{source_week_id}",
    response_model=CopyWeekResponse,
)
def copy_timetable_from_week(
    week_id: int,
    source_week_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> CopyWeekResponse:
    if week_id == source_week_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tuần đích và tuần nguồn không được trùng nhau.",
        )
    ensure_week_exists(db, week_id)
    ensure_week_exists(db, source_week_id)

    source_entries = db.execute(
        select(TimetableEntry).where(TimetableEntry.school_week_id == source_week_id)
    ).scalars().all()
    ctx = load_validation_context(db, week_id)

    copied_count = 0
    skipped_reasons: list[str] = []

    for src in source_entries:
        candidate = CandidateEntry(
            entry_id=None,
            school_week_id=week_id,
            weekday=src.weekday,
            period_id=src.period_id,
            class_id=src.class_id,
            subject_id=src.subject_id,
            teacher_id=src.teacher_id,
            room_id=src.room_id,
        )
        res = validate_candidate(ctx, candidate)
        if res.has_hard_errors:
            reasons = "; ".join(e.message for e in res.hard_errors)
            skipped_reasons.append(
                f"Thứ {src.weekday}, tiết {src.period_id}, lớp {src.class_id}: {reasons}"
            )
            continue

        new_entry = TimetableEntry(
            school_week_id=week_id,
            weekday=src.weekday,
            period_id=src.period_id,
            class_id=src.class_id,
            subject_id=src.subject_id,
            teacher_id=src.teacher_id,
            room_id=src.room_id,
            is_locked=src.is_locked,
            note=src.note,
        )
        db.add(new_entry)
        db.flush()
        ctx.existing_entries.append(
            ExistingEntry(
                id=new_entry.id,
                weekday=new_entry.weekday,
                period_id=new_entry.period_id,
                class_id=new_entry.class_id,
                subject_id=new_entry.subject_id,
                teacher_id=new_entry.teacher_id,
                room_id=new_entry.room_id,
            )
        )
        copied_count += 1

    log_timetable_change(
        db,
        school_week_id=week_id,
        user_id=current_user.id,
        action="copy_week",
        summary=f"Sao chép {copied_count} tiết từ tuần #{source_week_id} sang tuần #{week_id}.",
        before_data=None,
        after_data={"source_week_id": source_week_id, "copied_count": copied_count},
    )
    db.commit()

    return CopyWeekResponse(
        copied_count=copied_count,
        skipped_count=len(skipped_reasons),
        skipped_reasons=skipped_reasons,
    )


@router.get(
    "/school-weeks/{week_id}/timetable/history",
    response_model=list[TimetableChangeLogResponse],
)
def get_timetable_history(
    week_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[TimetableChangeLog]:
    ensure_week_exists(db, week_id)
    stmt = (
        select(TimetableChangeLog)
        .where(TimetableChangeLog.school_week_id == week_id)
        .order_by(TimetableChangeLog.id.desc())
    )
    return list(db.execute(stmt).scalars().all())

