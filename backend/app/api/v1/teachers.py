import re
import unicodedata

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.core.security import hash_password
from app.models.academic import Assignment, SchoolClass, TeacherSubject
from app.models.schedule_config import SchoolWeek
from app.models.teacher import Teacher
from app.models.timetable import TeacherUnavailability, TimetableEntry
from app.models.user import User
from app.models.weekly_config import SchoolWeekAssignment
from app.schemas.academic import TeacherCreate, TeacherResponse, TeacherUpdate
from app.schemas.stats import UnavailabilityResponse

router = APIRouter(prefix="/teachers", tags=["teachers"])


@router.get("/unavailability/pending", response_model=list[UnavailabilityResponse])
def list_pending_unavailability(
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[TeacherUnavailability]:
    """Danh sách toàn bộ yêu cầu lịch bận đang chờ Admin duyệt."""
    return list(
        db.scalars(
            select(TeacherUnavailability)
            .where(TeacherUnavailability.status == "pending")
            .order_by(TeacherUnavailability.teacher_id, TeacherUnavailability.weekday)
        ).all()
    )


class TeacherAccountItem(BaseModel):
    teacher_id: int
    username: str


@router.get("/accounts", response_model=list[TeacherAccountItem])
def list_teacher_accounts(
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[TeacherAccountItem]:
    """Liệt kê các tài khoản đăng nhập đã gắn với giáo viên."""
    rows = db.scalars(
        select(User).where(User.role == "teacher", User.teacher_id.is_not(None))
    ).all()
    return [TeacherAccountItem(teacher_id=u.teacher_id, username=u.username) for u in rows if u.teacher_id is not None]


def _normalize_username(raw: str, fallback_id: int) -> str:
    s = raw.replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii").lower()
    s = re.sub(r"[^a-z0-9]+", "", s)
    return s or f"gv{fallback_id}"


class BulkTeacherAccountsRequest(BaseModel):
    default_password: str = Field(..., min_length=4, max_length=128)
    cleanup_orphan_teacher_users: bool = True


class BulkCreatedAccountItem(BaseModel):
    teacher_id: int
    code: str
    full_name: str
    username: str


class BulkTeacherAccountsResponse(BaseModel):
    created_count: int
    cleaned_orphans: int
    accounts: list[BulkCreatedAccountItem]


@router.post("/bulk-accounts", response_model=BulkTeacherAccountsResponse)
def bulk_create_teacher_accounts(
    payload: BulkTeacherAccountsRequest,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> BulkTeacherAccountsResponse:
    """Cấp tài khoản đăng nhập hàng loạt cho toàn bộ giáo viên chưa có tài khoản."""
    cleaned_orphans = 0
    if payload.cleanup_orphan_teacher_users:
        orphans = db.scalars(
            select(User).where(User.role == "teacher", User.teacher_id.is_(None))
        ).all()
        for o in orphans:
            db.delete(o)
            cleaned_orphans += 1
        db.flush()

    existing_teacher_ids = {
        u.teacher_id
        for u in db.scalars(select(User).where(User.teacher_id.is_not(None))).all()
        if u.teacher_id is not None
    }
    used_usernames = {u.username.lower() for u in db.scalars(select(User)).all()}
    pwd_hash = hash_password(payload.default_password)

    created: list[BulkCreatedAccountItem] = []
    for t in db.scalars(select(Teacher).order_by(Teacher.id)).all():
        if t.id in existing_teacher_ids:
            continue
        base = _normalize_username(t.code, t.id)
        uname = base
        suffix = 2
        while uname.lower() in used_usernames:
            uname = f"{base}{suffix}"
            suffix += 1
        used_usernames.add(uname.lower())
        db.add(
            User(
                username=uname,
                password_hash=pwd_hash,
                role="teacher",
                teacher_id=t.id,
                is_active=True,
            )
        )
        created.append(
            BulkCreatedAccountItem(
                teacher_id=t.id,
                code=t.code,
                full_name=t.full_name,
                username=uname,
            )
        )

    db.commit()
    return BulkTeacherAccountsResponse(
        created_count=len(created),
        cleaned_orphans=cleaned_orphans,
        accounts=created,
    )


class TeacherPreferencesUpdate(BaseModel):
    avoid_first_period: bool
    avoid_morning_last_and_afternoon_first: bool


@router.patch("/me/preferences", response_model=TeacherResponse)
def update_my_preferences(
    payload: TeacherPreferencesUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Teacher:
    """Giáo viên tự cập nhật nguyện vọng xếp lịch nhẹ của chính mình."""
    if current_user.teacher_id is None:
        raise HTTPException(status_code=403, detail="Tài khoản chưa gắn với giáo viên nào.")
    teacher = db.get(Teacher, current_user.teacher_id)
    if teacher is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ giáo viên.")
    teacher.avoid_first_period = payload.avoid_first_period
    teacher.avoid_morning_last_and_afternoon_first = payload.avoid_morning_last_and_afternoon_first
    db.commit()
    db.refresh(teacher)
    return teacher


@router.get("", response_model=list[TeacherResponse])
def list_teachers(
    is_active: bool | None = Query(default=None),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Teacher]:
    stmt = select(Teacher).order_by(Teacher.code)
    if is_active is not None:
        stmt = stmt.where(Teacher.is_active == is_active)
    return list(db.execute(stmt).scalars().all())


@router.get("/{teacher_id}", response_model=TeacherResponse)
def get_teacher(
    teacher_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Teacher:
    teacher = db.get(Teacher, teacher_id)
    if teacher is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy giáo viên.")
    return teacher


@router.post("", response_model=TeacherResponse, status_code=status.HTTP_201_CREATED)
def create_teacher(
    payload: TeacherCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Teacher:
    existing = db.execute(select(Teacher).where(Teacher.code == payload.code)).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Mã giáo viên '{payload.code}' đã tồn tại.",
        )
    teacher = Teacher(**payload.model_dump())
    db.add(teacher)
    db.commit()
    db.refresh(teacher)
    return teacher


@router.patch("/{teacher_id}", response_model=TeacherResponse)
def update_teacher(
    teacher_id: int,
    payload: TeacherUpdate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Teacher:
    teacher = db.get(Teacher, teacher_id)
    if teacher is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy giáo viên.")

    updates = payload.model_dump(exclude_unset=True)
    if "code" in updates and updates["code"] != teacher.code:
        dup = db.execute(select(Teacher).where(Teacher.code == updates["code"])).scalar_one_or_none()
        if dup is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Mã giáo viên '{updates['code']}' đã tồn tại.",
            )

    for key, value in updates.items():
        setattr(teacher, key, value)
    db.commit()
    db.refresh(teacher)
    return teacher


@router.delete("/{teacher_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_teacher(
    teacher_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    teacher = db.get(Teacher, teacher_id)
    if teacher is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy giáo viên.")

    refs: list[str] = []
    if db.execute(select(func.count()).select_from(TimetableEntry).where(TimetableEntry.teacher_id == teacher_id)).scalar_one() > 0:
        refs.append("timetable_entries (thời khoá biểu)")
    if db.execute(select(func.count()).select_from(Assignment).where(Assignment.teacher_id == teacher_id)).scalar_one() > 0:
        refs.append("assignments (phân công giảng dạy)")
    if db.execute(select(func.count()).select_from(SchoolClass).where(SchoolClass.homeroom_teacher_id == teacher_id)).scalar_one() > 0:
        refs.append("classes (giáo viên chủ nhiệm)")
    if db.execute(select(func.count()).select_from(TeacherUnavailability).where(TeacherUnavailability.teacher_id == teacher_id)).scalar_one() > 0:
        refs.append("teacher_unavailability (lịch bận)")
    if db.execute(select(func.count()).select_from(TeacherSubject).where(TeacherSubject.teacher_id == teacher_id)).scalar_one() > 0:
        refs.append("teacher_subjects (môn giảng dạy)")
    if db.execute(select(func.count()).select_from(User).where(User.teacher_id == teacher_id)).scalar_one() > 0:
        refs.append("users (tài khoản đăng nhập)")

    if refs:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Không thể xoá giáo viên vì còn dữ liệu tham chiếu tại: {', '.join(refs)}. Hãy dùng chức năng Ngừng hoạt động.",
        )

    try:
        db.delete(teacher)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Không thể xoá giáo viên vì còn dữ liệu tham chiếu trong hệ thống.",
        )


class SubstituteTeacherRequest(BaseModel):
    substitute_teacher_id: int
    school_week_id: int | None = None
    from_week_id: int | None = None
    to_week_id: int | None = None
    class_ids: list[int] | None = None
    deactivate_original: bool = True


@router.post("/{teacher_id}/substitute")
def assign_substitute_teacher(
    teacher_id: int,
    payload: SubstituteTeacherRequest,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Chuyển phân công giảng dạy từ GV tạm nghỉ sang GV dạy thay (toàn năm, 1 tuần, hoặc khoảng tuần)."""
    orig = db.get(Teacher, teacher_id)
    sub = db.get(Teacher, payload.substitute_teacher_id)
    if orig is None or sub is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy giáo viên gốc hoặc giáo viên dạy thay.")
    if orig.id == sub.id:
        raise HTTPException(status_code=400, detail="Giáo viên dạy thay phải khác giáo viên hiện tại.")

    target_class_set = set(payload.class_ids) if payload.class_ids else None
    updated_count = 0

    target_week_ids: list[int] = []
    if payload.from_week_id is not None and payload.to_week_id is not None:
        w_from = db.get(SchoolWeek, payload.from_week_id)
        w_to = db.get(SchoolWeek, payload.to_week_id)
        if w_from is None or w_to is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy tuần học bắt đầu hoặc kết thúc.")
        lo, hi = sorted([(w_from.academic_year, w_from.week_number), (w_to.academic_year, w_to.week_number)])
        all_weeks = db.scalars(select(SchoolWeek).order_by(SchoolWeek.academic_year, SchoolWeek.week_number)).all()
        target_week_ids = [
            w.id for w in all_weeks if lo <= (w.academic_year, w.week_number) <= hi
        ]
    elif payload.school_week_id is not None:
        target_week_ids = [payload.school_week_id]

    if not target_week_ids:
        rows = db.scalars(select(Assignment).where(Assignment.teacher_id == teacher_id)).all()
        for a in rows:
            if target_class_set is not None and a.class_id not in target_class_set:
                continue
            a.teacher_id = sub.id
            updated_count += 1
        subj_ids = {a.subject_id for a in rows if target_class_set is None or a.class_id in target_class_set}
        for sid in subj_ids:
            exists_ts = db.scalar(
                select(TeacherSubject).where(
                    TeacherSubject.teacher_id == sub.id,
                    TeacherSubject.subject_id == sid,
                )
            )
            if not exists_ts:
                db.add(TeacherSubject(teacher_id=sub.id, subject_id=sid))
    else:
        base_rows = db.scalars(select(Assignment).where(Assignment.teacher_id == teacher_id)).all()
        for wid in target_week_ids:
            week_rows = db.scalars(
                select(SchoolWeekAssignment).where(
                    SchoolWeekAssignment.school_week_id == wid,
                    SchoolWeekAssignment.teacher_id == teacher_id,
                )
            ).all()
            if week_rows:
                for wa in week_rows:
                    if target_class_set is not None and wa.class_id not in target_class_set:
                        continue
                    wa.teacher_id = sub.id
                    updated_count += 1
            else:
                for a in base_rows:
                    if target_class_set is not None and a.class_id not in target_class_set:
                        continue
                    existing_wa = db.scalar(
                        select(SchoolWeekAssignment).where(
                            SchoolWeekAssignment.school_week_id == wid,
                            SchoolWeekAssignment.class_id == a.class_id,
                            SchoolWeekAssignment.subject_id == a.subject_id,
                        )
                    )
                    if existing_wa:
                        existing_wa.teacher_id = sub.id
                    else:
                        db.add(
                            SchoolWeekAssignment(
                                school_week_id=wid,
                                class_id=a.class_id,
                                subject_id=a.subject_id,
                                teacher_id=sub.id,
                            )
                        )
                    updated_count += 1

    if payload.deactivate_original:
        orig.is_active = False

    db.commit()
    return {"updated_assignments": updated_count}


class SyncTeacherSubjectsRequest(BaseModel):
    subject_ids: list[int]


@router.put("/{teacher_id}/subjects")
def sync_teacher_subjects(
    teacher_id: int,
    payload: SyncTeacherSubjectsRequest,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Cập nhật danh sách môn học chuyên môn mà giáo viên có thể dạy."""
    if db.get(Teacher, teacher_id) is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy giáo viên.")
    old_links = db.scalars(select(TeacherSubject).where(TeacherSubject.teacher_id == teacher_id)).all()
    for l in old_links:
        db.delete(l)
    db.flush()
    unique_sids = list(dict.fromkeys(payload.subject_ids))
    for sid in unique_sids:
        db.add(TeacherSubject(teacher_id=teacher_id, subject_id=sid))
    db.commit()
    return {"subject_count": len(unique_sids)}


class TeacherAccountResponse(BaseModel):
    has_account: bool
    username: str | None = None


class TeacherAccountUpsert(BaseModel):
    username: str = Field(..., min_length=2, max_length=100)
    password: str = Field(..., min_length=4, max_length=128)


@router.get("/{teacher_id}/account", response_model=TeacherAccountResponse)
def get_teacher_account(
    teacher_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> TeacherAccountResponse:
    if db.get(Teacher, teacher_id) is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy giáo viên.")
    user = db.scalar(select(User).where(User.teacher_id == teacher_id))
    return TeacherAccountResponse(has_account=user is not None, username=user.username if user else None)


@router.post("/{teacher_id}/account", response_model=TeacherAccountResponse)
def upsert_teacher_account(
    teacher_id: int,
    payload: TeacherAccountUpsert,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> TeacherAccountResponse:
    """Cấp mới tài khoản hoặc đặt lại mật khẩu đăng nhập cho giáo viên."""
    if db.get(Teacher, teacher_id) is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy giáo viên.")
    user = db.scalar(select(User).where(User.teacher_id == teacher_id))
    uname = payload.username.strip()
    dup = db.scalar(select(User).where(User.username == uname))
    if dup is not None and (user is None or dup.id != user.id):
        raise HTTPException(status_code=409, detail=f"Tên đăng nhập '{uname}' đã được sử dụng.")
    if user is None:
        user = User(
            username=uname,
            password_hash=hash_password(payload.password),
            role="teacher",
            teacher_id=teacher_id,
            is_active=True,
        )
        db.add(user)
    else:
        user.username = uname
        user.password_hash = hash_password(payload.password)
        user.is_active = True
    db.commit()
    return TeacherAccountResponse(has_account=True, username=user.username)

