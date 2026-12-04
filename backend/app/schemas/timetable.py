from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ConflictIssueSchema(BaseModel):
    code: str
    message: str


class TimetableEntryCreate(BaseModel):
    weekday: int = Field(..., ge=2, le=8)
    period_id: int
    class_id: int
    subject_id: int
    teacher_id: int
    room_id: int | None = None
    is_locked: bool = False
    note: str | None = None


class TimetableEntryUpdate(BaseModel):
    weekday: int | None = Field(default=None, ge=2, le=8)
    period_id: int | None = None
    subject_id: int | None = None
    teacher_id: int | None = None
    room_id: int | None = None
    is_locked: bool | None = None
    note: str | None = None


class TimetableEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    school_week_id: int
    weekday: int
    period_id: int
    class_id: int
    subject_id: int
    teacher_id: int
    room_id: int | None = None
    lesson_group_id: int | None = None
    is_locked: bool
    note: str | None = None


class LessonGroupCreate(BaseModel):
    school_week_id: int
    weekday: int = Field(..., ge=2, le=8)
    period_id: int
    teacher_id: int
    subject_id: int
    kind: str = Field(default="normal", pattern="^(normal|makeup|hsg|support|exam_prep|gdqp)$")
    class_ids: list[int] = Field(default_factory=list)


class LessonGroupResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    school_week_id: int
    weekday: int
    period_id: int
    teacher_id: int
    subject_id: int
    kind: str
    class_ids: list[int] = Field(default_factory=list)


class TimetableEntryMutationResponse(BaseModel):
    entry: TimetableEntryResponse
    soft_warnings: list[ConflictIssueSchema] = Field(default_factory=list)


class TimetableChangeLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    school_week_id: int
    user_id: int | None = None
    created_at: datetime
    action: str
    summary: str
    before_data: dict[str, Any] | list[Any] | None = None
    after_data: dict[str, Any] | list[Any] | None = None


class CopyWeekResponse(BaseModel):
    copied_count: int
    skipped_count: int
    skipped_reasons: list[str] = Field(default_factory=list)

