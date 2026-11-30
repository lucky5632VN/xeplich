from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.academic import (
    Assignment,
    AssignmentRequest,
    SchoolClass,
    Subject,
    TeacherSubject,
)
from app.models.schedule_config import SchoolWeek
from app.models.teacher import Teacher
from app.models.user import User
from app.schemas.assignment_request import (
    AssignmentRequestCreate,
    AssignmentRequestDecide,
    AssignmentRequestResponse,
)
from app.services.history import log_timetable_change

router = APIRouter(prefix="/assignment-requests", tags=["assignment-requests"])


@router.get("", response_model=list[AssignmentRequestResponse])
def list_assignment_requests(
    status_filter: str | None = Query(default=None, alias="status"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AssignmentRequest]:
    stmt = select(AssignmentRequest).order_by(AssignmentRequest.id.desc())
    if status_filter is not None:
        stmt = stmt.where(AssignmentRequest.status == status_filter)
    if current_user.role != "admin":
        stmt = stmt.where(AssignmentRequest.requested_by == current_user.id)
    return list(db.execute(stmt).scalars().all())


@router.post("", response_model=AssignmentRequestResponse, status_code=status.HTTP_201_CREATED)
def create_assignment_request(
    payload: AssignmentRequestCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AssignmentRequest:
    if db.get(SchoolClass, payload.class_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy lớp học.")
    if db.get(Subject, payload.subject_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy môn học.")
    if db.get(Teacher, payload.to_teacher_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy giáo viên mới.")
    if db.get(SchoolWeek, payload.effective_week_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tuần hiệu lực.")

    if db.get(TeacherSubject, (payload.to_teacher_id, payload.subject_id)) is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Giáo viên thay thế chưa được khai báo dạy môn học này.",
        )

    current_assign = db.execute(
        select(Assignment).where(
            Assignment.class_id == payload.class_id,
            Assignment.subject_id == payload.subject_id,
        )
    ).scalar_one_or_none()
    if current_assign is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cặp lớp - môn này chưa có phân công hiện tại.",
        )

    req = AssignmentRequest(
        class_id=payload.class_id,
        subject_id=payload.subject_id,
        from_teacher_id=current_assign.teacher_id,
        to_teacher_id=payload.to_teacher_id,
        requested_by=current_user.id,
        reason=payload.reason,
        effective_week_id=payload.effective_week_id,
        status="pending",
    )
    db.add(req)
    db.commit()
    db.refresh(req)
    return req


@router.patch("/{request_id}", response_model=AssignmentRequestResponse)
def decide_assignment_request(
    request_id: int,
    payload: AssignmentRequestDecide,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AssignmentRequest:
    req = db.get(AssignmentRequest, request_id)
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy yêu cầu thay đổi phân công.",
        )
    if req.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Yêu cầu này đã được xử lý trước đó.",
        )

    req.status = payload.status
    req.decided_by = current_user.id
    req.decided_at = datetime.now(timezone.utc)

    if payload.status == "approved":
        current_assign = db.execute(
            select(Assignment).where(
                Assignment.class_id == req.class_id,
                Assignment.subject_id == req.subject_id,
            )
        ).scalar_one_or_none()
        old_teacher_id = current_assign.teacher_id if current_assign else req.from_teacher_id
        if current_assign is not None:
            current_assign.teacher_id = req.to_teacher_id

        log_timetable_change(
            db,
            school_week_id=req.effective_week_id,
            user_id=current_user.id,
            action="assignment_change_approved",
            summary=(
                f"Duyệt đổi phân công lớp #{req.class_id} môn #{req.subject_id} "
                f"từ GV #{old_teacher_id} sang GV #{req.to_teacher_id} từ tuần #{req.effective_week_id}."
            ),
            before_data={"teacher_id": old_teacher_id},
            after_data={"teacher_id": req.to_teacher_id, "effective_week_id": req.effective_week_id},
        )
    else:
        log_timetable_change(
            db,
            school_week_id=req.effective_week_id,
            user_id=current_user.id,
            action="assignment_change_rejected",
            summary=f"Từ chối yêu cầu đổi phân công #{req.id}.",
            before_data={"teacher_id": req.from_teacher_id},
            after_data={"status": "rejected"},
        )

    db.commit()
    db.refresh(req)
    return req

