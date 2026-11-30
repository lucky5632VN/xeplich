from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class AssignmentRequestCreate(BaseModel):
    class_id: int
    subject_id: int
    to_teacher_id: int
    effective_week_id: int
    reason: str | None = None


class AssignmentRequestDecide(BaseModel):
    status: str = Field(..., pattern="^(approved|rejected)$")


class AssignmentRequestResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    class_id: int
    subject_id: int
    from_teacher_id: int
    to_teacher_id: int
    requested_by: int
    reason: str | None = None
    effective_week_id: int
    status: str
    decided_by: int | None = None
    decided_at: datetime | None = None
    created_at: datetime

