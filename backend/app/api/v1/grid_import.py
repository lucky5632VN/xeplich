from __future__ import annotations

import unicodedata
from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_admin
from app.models.academic import SchoolClass, Subject
from app.models.import_queue import ImportPendingItem
from app.models.schedule_config import Period, ScheduleSession, SchoolWeek
from app.models.teacher import Teacher, TeacherAlias
from app.models.timetable import (
    ClassBlockedSlot,
    LessonGroup,
    LessonGroupClass,
    SchoolEvent,
    TimetableEntry,
)
from app.models.user import User
from app.services.grid_parser import normalize_class_name, parse_grid_file

router = APIRouter(tags=["grid-import"])


def _norm_key(val: str | None) -> str:
    if not val:
        return ""
    return unicodedata.normalize("NFC", val).strip().lower()


class ImportPendingItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    school_week_id: int | None
    session_code: str
    weekday: int | None
    period_id: int | None
    class_id: int | None
    class_name_raw: str | None
    raw_cell: str
    issue_type: str
    subject_raw: str | None
    teacher_raw: str | None
    details: str | None
    status: str
    resolved_subject_id: int | None
    resolved_teacher_id: int | None
    created_at: datetime


class ResolvePendingItemRequest(BaseModel):
    status: str = "resolved"
    resolved_subject_id: int | None = None
    resolved_teacher_id: int | None = None


class GridImportResponse(BaseModel):
    school_week_id: int
    session_code: str
    dry_run: bool
    parsed_classes: list[str]
    entries_created: int
    lesson_groups_created: int
    blocked_slots_created: int
    events_created: int
    pending_items_created: int
    multi_teacher_conflicts: list[dict]
    pending_items: list[ImportPendingItemOut]


@router.post("/excel/import-grid", response_model=GridImportResponse)
async def import_grid_timetable(
    school_week_id: int = Form(...),
    session_code: str = Form("afternoon"),
    dry_run: bool = Form(False),
    replace_existing: bool = Form(True),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> GridImportResponse:
    """Import TKB dạng lưới (Excel hoặc PDF) cho buổi sáng hoặc buổi chiều."""
    week = db.get(SchoolWeek, school_week_id)
    if not week:
        raise HTTPException(status_code=404, detail="Không tìm thấy tuần học")

    sessions = db.scalars(select(ScheduleSession).order_by(ScheduleSession.order_index)).all()
    sc_low = session_code.strip().lower()
    session: ScheduleSession | None = None
    for s in sessions:
        s_low = s.name.strip().lower()
        if s_low == sc_low:
            session = s
            break
    if session is None and sc_low in {"morning", "sang", "sáng"}:
        session = next((s for s in sessions if s.order_index == 1 or "sáng" in s.name.lower()), None)
    if session is None and sc_low in {"afternoon", "chieu", "chiều"}:
        session = next((s for s in sessions if s.order_index == 2 or "chiều" in s.name.lower()), None)
    if not session:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy buổi {session_code}")

    content = await file.read()
    filename = file.filename or "upload.xlsx"

    classes = db.scalars(select(SchoolClass).where(SchoolClass.is_active.is_(True))).all()
    classes_by_norm = {normalize_class_name(c.name): c for c in classes}

    try:
        parsed = parse_grid_file(
            filename=filename,
            content=content,
            known_classes=[c.name for c in classes],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    periods = db.scalars(
        select(Period).where(Period.session_id == session.id)
    ).all()
    periods_by_idx = {p.index_in_session: p for p in periods}

    subjects = db.scalars(select(Subject).where(Subject.is_active.is_(True))).all()
    subjects_by_key: dict[str, Subject] = {}
    for s in subjects:
        subjects_by_key[_norm_key(s.code)] = s
        subjects_by_key[_norm_key(s.name)] = s

    teachers = db.scalars(select(Teacher).where(Teacher.is_active.is_(True))).all()
    teachers_by_code: dict[str, list[Teacher]] = {}
    for t in teachers:
        teachers_by_code.setdefault(_norm_key(t.code), []).append(t)

    aliases = db.scalars(select(TeacherAlias)).all()
    teacher_by_id = {t.id: t for t in teachers}
    aliases_by_key: dict[str, list[Teacher]] = {}
    for al in aliases:
        t_obj = teacher_by_id.get(al.teacher_id)
        if t_obj:
            aliases_by_key.setdefault(_norm_key(al.alias), []).append(t_obj)

    if replace_existing and not dry_run:
        session_period_ids = [p.id for p in periods]
        if session_period_ids:
            existing_entries = db.scalars(
                select(TimetableEntry).where(
                    TimetableEntry.school_week_id == school_week_id,
                    TimetableEntry.period_id.in_(session_period_ids),
                )
            ).all()
            for ee in existing_entries:
                db.delete(ee)
            db.flush()

    entries_created = 0
    lesson_groups_created = 0
    blocked_slots_created = 0
    events_created = 0
    pending_items: list[ImportPendingItem] = []

    # Track blocked slots
    for bs in parsed.blocked_slots:
        cls = classes_by_norm.get(normalize_class_name(bs.class_name))
        period = periods_by_idx.get(bs.period_index)
        if not cls or not period:
            continue
        if not dry_run:
            exists = db.scalar(
                select(ClassBlockedSlot).where(
                    ClassBlockedSlot.school_week_id == school_week_id,
                    ClassBlockedSlot.class_id == cls.id,
                    ClassBlockedSlot.weekday == bs.weekday,
                    ClassBlockedSlot.period_id == period.id,
                )
            )
            if not exists:
                db.add(
                    ClassBlockedSlot(
                        school_week_id=school_week_id,
                        class_id=cls.id,
                        weekday=bs.weekday,
                        period_id=period.id,
                        reason="x",
                    )
                )
                blocked_slots_created += 1
        else:
            blocked_slots_created += 1

    # Track school events
    for ev in parsed.events:
        period = periods_by_idx.get(ev.period_index)
        if not period:
            continue
        if not dry_run:
            exists = db.scalar(
                select(SchoolEvent).where(
                    SchoolEvent.school_week_id == school_week_id,
                    SchoolEvent.weekday == ev.weekday,
                    SchoolEvent.period_id == period.id,
                    SchoolEvent.title == ev.title,
                )
            )
            if not exists:
                db.add(
                    SchoolEvent(
                        school_week_id=school_week_id,
                        weekday=ev.weekday,
                        period_id=period.id,
                        scope=ev.scope,
                        title=ev.title,
                        is_blocking=True,
                    )
                )
                events_created += 1
        else:
            events_created += 1

    # Deduplicate group entries across multiple class columns
    seen_group_keys: set[tuple[int, int, str, str]] = set()
    class_subject_teachers: dict[tuple[int, int], set[int]] = {}
    multi_teacher_conflicts: list[dict] = []

    def _add_pending(
        issue_type: str,
        raw_cell: str,
        weekday: int | None,
        period_id: int | None,
        class_id: int | None,
        class_name_raw: str | None,
        subject_raw: str | None,
        teacher_raw: str | None,
        details: str | None = None,
    ) -> None:
        item = ImportPendingItem(
            school_week_id=school_week_id,
            session_code=session_code,
            weekday=weekday,
            period_id=period_id,
            class_id=class_id,
            class_name_raw=class_name_raw,
            raw_cell=raw_cell,
            issue_type=issue_type,
            subject_raw=subject_raw,
            teacher_raw=teacher_raw,
            details=details,
            status="pending",
        )
        if not dry_run:
            db.add(item)
            db.flush()
        pending_items.append(item)

    for pe in parsed.entries:
        period = periods_by_idx.get(pe.period_index)
        cls = classes_by_norm.get(normalize_class_name(pe.class_name))
        if not cls:
            _add_pending(
                issue_type="unmatched_class",
                raw_cell=pe.raw_cell,
                weekday=pe.weekday,
                period_id=period.id if period else None,
                class_id=None,
                class_name_raw=pe.class_name,
                subject_raw=pe.subject_raw,
                teacher_raw=pe.teacher_raw,
                details=f"Không tìm thấy lớp {pe.class_name}",
            )
            continue
        if not period:
            _add_pending(
                issue_type="parse_error",
                raw_cell=pe.raw_cell,
                weekday=pe.weekday,
                period_id=None,
                class_id=cls.id,
                class_name_raw=pe.class_name,
                subject_raw=pe.subject_raw,
                teacher_raw=pe.teacher_raw,
                details=f"Không tìm thấy tiết {pe.period_index} trong buổi {session_code}",
            )
            continue

        # Match subject (exact NFC case-insensitive, preserving Vietnamese accents)
        subj = subjects_by_key.get(_norm_key(pe.subject_raw))
        if not subj and pe.subject_base_raw and pe.variant_kind:
            base_subj = subjects_by_key.get(_norm_key(pe.subject_base_raw))
            if base_subj:
                subj = next(
                    (
                        s
                        for s in subjects
                        if s.base_subject_id == base_subj.id
                        and s.variant_kind == pe.variant_kind
                    ),
                    None,
                )
        if not subj:
            _add_pending(
                issue_type="unmatched_subject",
                raw_cell=pe.raw_cell,
                weekday=pe.weekday,
                period_id=period.id,
                class_id=cls.id,
                class_name_raw=pe.class_name,
                subject_raw=pe.subject_raw,
                teacher_raw=pe.teacher_raw,
                details=f"Không khớp môn '{pe.subject_raw}'",
            )
            continue

        # Match teacher (if teacher_raw provided)
        teacher: Teacher | None = None
        if pe.teacher_raw:
            t_key = _norm_key(pe.teacher_raw)
            candidates = teachers_by_code.get(t_key) or aliases_by_key.get(t_key) or []
            unique_candidates = {c.id: c for c in candidates}
            if len(unique_candidates) == 1:
                teacher = next(iter(unique_candidates.values()))
            elif len(unique_candidates) > 1:
                _add_pending(
                    issue_type="unmatched_teacher",
                    raw_cell=pe.raw_cell,
                    weekday=pe.weekday,
                    period_id=period.id,
                    class_id=cls.id,
                    class_name_raw=pe.class_name,
                    subject_raw=pe.subject_raw,
                    teacher_raw=pe.teacher_raw,
                    details=f"Alias GV '{pe.teacher_raw}' bị trùng nhiều GV",
                )
                continue
            else:
                _add_pending(
                    issue_type="unmatched_teacher",
                    raw_cell=pe.raw_cell,
                    weekday=pe.weekday,
                    period_id=period.id,
                    class_id=cls.id,
                    class_name_raw=pe.class_name,
                    subject_raw=pe.subject_raw,
                    teacher_raw=pe.teacher_raw,
                    details=f"Không tìm thấy GV '{pe.teacher_raw}'",
                )
                continue
        else:
            _add_pending(
                issue_type="unmatched_teacher",
                raw_cell=pe.raw_cell,
                weekday=pe.weekday,
                period_id=period.id,
                class_id=cls.id,
                class_name_raw=pe.class_name,
                subject_raw=pe.subject_raw,
                teacher_raw=None,
                details="Thiếu mã giáo viên trong ô",
            )
            continue

        # Handle group entry
        if pe.is_group:
            g_key = (
                pe.weekday,
                period.id,
                pe.group_label or pe.subject_raw,
                _norm_key(pe.teacher_raw),
            )
            if g_key in seen_group_keys:
                continue
            seen_group_keys.add(g_key)

            target_classes: list[SchoolClass] = []
            for g_cls_name in pe.group_classes:
                gc = classes_by_norm.get(normalize_class_name(g_cls_name))
                if gc and gc not in target_classes:
                    target_classes.append(gc)
            if not target_classes:
                target_classes = [cls]

            if not dry_run:
                lg_kind = "hsg" if (pe.subject_raw or "").upper().startswith("HSG") else (
                    "makeup" if pe.variant_kind == "bu" else "normal"
                )
                lg = LessonGroup(
                    school_week_id=school_week_id,
                    weekday=pe.weekday,
                    period_id=period.id,
                    subject_id=subj.id,
                    teacher_id=teacher.id,
                    kind=lg_kind,
                )
                db.add(lg)
                db.flush()
                for tc in target_classes:
                    db.add(LessonGroupClass(group_id=lg.id, class_id=tc.id))
                    db.add(
                        TimetableEntry(
                            school_week_id=school_week_id,
                            class_id=tc.id,
                            subject_id=subj.id,
                            teacher_id=teacher.id,
                            weekday=pe.weekday,
                            period_id=period.id,
                            lesson_group_id=lg.id,
                        )
                    )
                    entries_created += 1
                lesson_groups_created += 1
            else:
                lesson_groups_created += 1
                entries_created += len(target_classes)
            continue

        # Track multi-teacher (class, subject) conflict
        cs_key = (cls.id, subj.id)
        seen_t = class_subject_teachers.setdefault(cs_key, set())
        if seen_t and teacher.id not in seen_t:
            conflict_info = {
                "class_id": cls.id,
                "class_name": cls.name,
                "subject_id": subj.id,
                "subject_name": subj.name,
                "teacher_ids": sorted(seen_t | {teacher.id}),
            }
            multi_teacher_conflicts.append(conflict_info)
            _add_pending(
                issue_type="multi_teacher_conflict",
                raw_cell=pe.raw_cell,
                weekday=pe.weekday,
                period_id=period.id,
                class_id=cls.id,
                class_name_raw=pe.class_name,
                subject_raw=pe.subject_raw,
                teacher_raw=pe.teacher_raw,
                details=f"Lớp {cls.name} môn {subj.name} có nhiều hơn 1 GV",
            )
        seen_t.add(teacher.id)

        if not dry_run:
            db.add(
                TimetableEntry(
                    school_week_id=school_week_id,
                    class_id=cls.id,
                    subject_id=subj.id,
                    teacher_id=teacher.id,
                    weekday=pe.weekday,
                    period_id=period.id,
                )
            )
        entries_created += 1

    if not dry_run:
        db.commit()
        for item in pending_items:
            db.refresh(item)
        out_pending = [ImportPendingItemOut.model_validate(i) for i in pending_items]
    else:
        now = datetime.utcnow()
        out_pending = [
            ImportPendingItemOut(
                id=idx + 1,
                school_week_id=i.school_week_id,
                session_code=i.session_code,
                weekday=i.weekday,
                period_id=i.period_id,
                class_id=i.class_id,
                class_name_raw=i.class_name_raw,
                raw_cell=i.raw_cell,
                issue_type=i.issue_type,
                subject_raw=i.subject_raw,
                teacher_raw=i.teacher_raw,
                details=i.details,
                status=i.status,
                resolved_subject_id=i.resolved_subject_id,
                resolved_teacher_id=i.resolved_teacher_id,
                created_at=now,
            )
            for idx, i in enumerate(pending_items)
        ]

    return GridImportResponse(
        school_week_id=school_week_id,
        session_code=session_code,
        dry_run=dry_run,
        parsed_classes=parsed.classes,
        entries_created=entries_created,
        lesson_groups_created=lesson_groups_created,
        blocked_slots_created=blocked_slots_created,
        events_created=events_created,
        pending_items_created=len(pending_items),
        multi_teacher_conflicts=multi_teacher_conflicts,
        pending_items=out_pending,
    )


@router.get("/import-pending", response_model=list[ImportPendingItemOut])
def list_import_pending(
    school_week_id: int | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> list[ImportPendingItem]:
    """Liệt kê hàng chờ duyệt các mục import chưa khớp."""
    stmt = select(ImportPendingItem).order_by(ImportPendingItem.id.desc())
    if school_week_id is not None:
        stmt = stmt.where(ImportPendingItem.school_week_id == school_week_id)
    if status_filter is not None:
        stmt = stmt.where(ImportPendingItem.status == status_filter)
    return list(db.scalars(stmt).all())


@router.patch("/import-pending/{item_id}", response_model=ImportPendingItemOut)
def resolve_import_pending(
    item_id: int,
    payload: ResolvePendingItemRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> ImportPendingItem:
    """Duyệt hoặc bỏ qua một mục trong hàng chờ import."""
    item = db.get(ImportPendingItem, item_id)
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy mục hàng chờ",
        )
    if payload.status not in {"pending", "resolved", "ignored"}:
        raise HTTPException(status_code=400, detail="Trạng thái không hợp lệ")
    item.status = payload.status
    item.resolved_subject_id = payload.resolved_subject_id
    item.resolved_teacher_id = payload.resolved_teacher_id
    db.commit()
    db.refresh(item)
    return item

