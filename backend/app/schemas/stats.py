from datetime import date

from pydantic import BaseModel, ConfigDict, Field


class TeacherStatsResponse(BaseModel):
    teacher_id: int
    as_of_date: date
    taught_sessions_to_date: int
    taught_periods_to_date: int
    remaining_periods_current_week: int
    current_week_id: int | None = None


class UnavailabilityCreate(BaseModel):
    weekday: int = Field(..., ge=2, le=8)
    period_id: int | None = None
    school_week_id: int | None = None
    session_id: int | None = None
    reason: str | None = None


class UnavailabilityStatusUpdate(BaseModel):
    status: str = Field(..., pattern="^(pending|approved|rejected)$")


class UnavailabilityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    teacher_id: int
    weekday: int
    period_id: int | None = None
    school_week_id: int | None = None
    session_id: int | None = None
    reason: str | None = None
    status: str

