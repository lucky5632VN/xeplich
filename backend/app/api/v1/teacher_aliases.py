from collections import defaultdict
from io import BytesIO

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.teacher import PendingTeacherAlias, Teacher, TeacherAlias
from app.models.user import User
from app.schemas.teacher_alias import (
    DirectoryImportResponse,
    PendingTeacherAliasResolve,
    PendingTeacherAliasResponse,
    TeacherAliasCreate,
    TeacherAliasResponse,
)

router = APIRouter(prefix="/teacher-aliases", tags=["teacher-aliases"])


@router.get("", response_model=list[TeacherAliasResponse])
def list_aliases(
    teacher_id: int | None = Query(default=None),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TeacherAlias]:
    stmt = select(TeacherAlias).order_by(TeacherAlias.alias)
    if teacher_id is not None:
        stmt = stmt.where(TeacherAlias.teacher_id == teacher_id)
    return list(db.execute(stmt).scalars().all())


@router.post("", response_model=TeacherAliasResponse, status_code=status.HTTP_201_CREATED)
def create_alias(
    payload: TeacherAliasCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> TeacherAlias:
    if db.get(Teacher, payload.teacher_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy giáo viên.")
    alias_clean = payload.alias.strip()
    existing = db.execute(
        select(TeacherAlias).where(TeacherAlias.alias == alias_clean)
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Alias '{alias_clean}' đã được gán cho một giáo viên khác.",
        )
    item = TeacherAlias(alias=alias_clean, teacher_id=payload.teacher_id)
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.delete("/{alias_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_alias(
    alias_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    item = db.get(TeacherAlias, alias_id)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy alias.")
    db.delete(item)
    db.commit()


@router.post("/import-directory", response_model=DirectoryImportResponse)
async def import_teacher_directory(
    file: UploadFile = File(...),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> DirectoryImportResponse:
    """Import danh bạ GV từ Excel (Mã GV, Họ tên đầy đủ, Định mức tuần, Tối đa/ngày, Alias).

    Nếu một alias khớp nhiều hơn một GV hoặc trùng với GV khác (ví dụ HươngL/HươngT cùng có alias Hương),
    hệ thống KHÔNG tự gộp mà đưa vào hàng chờ duyệt (pending_teacher_aliases).
    """
    raw = await file.read()
    wb = load_workbook(filename=BytesIO(raw), data_only=True)
    ws = wb.active
    assert ws is not None

    rows = list(ws.iter_rows(values_only=True))
    if len(rows) <= 1:
        return DirectoryImportResponse(
            created_teachers=0, updated_teachers=0, created_aliases=0, pending_approvals=0
        )

    created_teachers = 0
    updated_teachers = 0
    alias_candidates: dict[str, set[int]] = defaultdict(set)

    for row in rows[1:]:
        code = str(row[0]).strip() if len(row) > 0 and row[0] is not None else ""
        full_name = str(row[1]).strip() if len(row) > 1 and row[1] is not None else ""
        if not code or not full_name:
            continue
        max_week = int(row[2]) if len(row) > 2 and row[2] is not None and str(row[2]).strip() else 20
        max_day = int(row[3]) if len(row) > 3 and row[3] is not None and str(row[3]).strip() else 5
        raw_aliases = str(row[4]).strip() if len(row) > 4 and row[4] is not None else ""

        teacher = db.execute(select(Teacher).where(Teacher.code == code)).scalar_one_or_none()
        if teacher is None:
            teacher = Teacher(
                code=code,
                full_name=full_name,
                max_periods_per_week=max_week,
                max_periods_per_day=max_day,
                is_active=True,
            )
            db.add(teacher)
            db.flush()
            created_teachers += 1
        else:
            teacher.full_name = full_name
            teacher.max_periods_per_week = max_week
            teacher.max_periods_per_day = max_day
            updated_teachers += 1

        # Mã GV cũng là một alias mặc định nếu chưa có; cộng thêm các alias khai báo
        alias_list = [code] + [a.strip() for a in raw_aliases.split(",") if a.strip()]
        for al in alias_list:
            alias_candidates[al].add(teacher.id)

    created_aliases = 0
    pending_approvals = 0

    for al, t_ids in alias_candidates.items():
        existing_alias = db.execute(
            select(TeacherAlias).where(TeacherAlias.alias == al)
        ).scalar_one_or_none()

        if len(t_ids) == 1:
            target_t_id = next(iter(t_ids))
            if existing_alias is None:
                db.add(TeacherAlias(alias=al, teacher_id=target_t_id))
                created_aliases += 1
            elif existing_alias.teacher_id != target_t_id:
                db.add(
                    PendingTeacherAlias(
                        alias=al,
                        candidate_teacher_ids=sorted({existing_alias.teacher_id, target_t_id}),
                        reason=f"Alias '{al}' xung đột với giáo viên đã gán trước đó.",
                        status="pending",
                    )
                )
                pending_approvals += 1
        else:
            all_candidates = set(t_ids)
            if existing_alias is not None:
                all_candidates.add(existing_alias.teacher_id)
            db.add(
                PendingTeacherAlias(
                    alias=al,
                    candidate_teacher_ids=sorted(all_candidates),
                    reason=f"Alias '{al}' khớp nhiều giáo viên trong file danh bạ, không tự gộp.",
                    status="pending",
                )
            )
            pending_approvals += 1

    db.commit()
    return DirectoryImportResponse(
        created_teachers=created_teachers,
        updated_teachers=updated_teachers,
        created_aliases=created_aliases,
        pending_approvals=pending_approvals,
    )


@router.get("/pending", response_model=list[PendingTeacherAliasResponse])
def list_pending_aliases(
    status_filter: str | None = Query(default="pending", alias="status"),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[PendingTeacherAlias]:
    stmt = select(PendingTeacherAlias).order_by(PendingTeacherAlias.id.desc())
    if status_filter is not None:
        stmt = stmt.where(PendingTeacherAlias.status == status_filter)
    return list(db.execute(stmt).scalars().all())


@router.patch("/pending/{pending_id}", response_model=PendingTeacherAliasResponse)
def resolve_pending_alias(
    pending_id: int,
    payload: PendingTeacherAliasResolve,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> PendingTeacherAlias:
    item = db.get(PendingTeacherAlias, pending_id)
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy yêu cầu duyệt alias.",
        )

    if payload.status == "approved":
        if payload.resolved_teacher_id is None or db.get(Teacher, payload.resolved_teacher_id) is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Phải chỉ định giáo viên hợp lệ khi duyệt alias.",
            )
        existing_alias = db.execute(
            select(TeacherAlias).where(TeacherAlias.alias == item.alias)
        ).scalar_one_or_none()
        if existing_alias is None:
            db.add(TeacherAlias(alias=item.alias, teacher_id=payload.resolved_teacher_id))
        else:
            existing_alias.teacher_id = payload.resolved_teacher_id
        item.resolved_teacher_id = payload.resolved_teacher_id

    item.status = payload.status
    db.commit()
    db.refresh(item)
    return item

