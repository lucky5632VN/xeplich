from datetime import date, time
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


# --- Schedule Sessions ---
class ScheduleSessionCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    order_index: int = Field(..., ge=1)


class ScheduleSessionUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    order_index: int | None = Field(default=None, ge=1)


class ScheduleSessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    order_index: int


# --- Periods ---
class PeriodCreate(BaseModel):
    session_id: int
    index_in_session: int = Field(..., ge=1)
    block_size: int = Field(default=1, ge=1, le=2)
    start_time: time | None = None
    end_time: time | None = None


class PeriodUpdate(BaseModel):
    session_id: int | None = None
    index_in_session: int | None = Field(default=None, ge=1)
    block_size: int | None = Field(default=None, ge=1, le=2)
    start_time: time | None = None
    end_time: time | None = None


class PeriodResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    session_id: int
    index_in_session: int
    block_size: int
    start_time: time | None = None
    end_time: time | None = None


# --- Session Weekdays ---
class SessionWeekdayUpsert(BaseModel):
    session_id: int
    weekday: int = Field(..., ge=2, le=8)
    is_active: bool = True


class SessionWeekdayResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    session_id: int
    weekday: int
    is_active: bool


# --- School Events ---
class SchoolEventCreate(BaseModel):
    school_week_id: int
    weekday: int = Field(..., ge=2, le=8)
    period_id: int
    scope: str = Field(..., pattern="^(school|class)$")
    class_id: int | None = None
    title: str = Field(..., min_length=1, max_length=200)
    is_blocking: bool = True


class SchoolEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    school_week_id: int
    weekday: int
    period_id: int
    scope: str
    class_id: int | None = None
    title: str
    is_blocking: bool


# --- Class Blocked Slots ---
class ClassBlockedSlotCreate(BaseModel):
    school_week_id: int | None = None
    class_id: int
    weekday: int = Field(..., ge=2, le=8)
    period_id: int
    reason: str | None = None


class ClassBlockedSlotResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    school_week_id: int | None = None
    class_id: int
    weekday: int
    period_id: int
    reason: str | None = None


# --- School Weeks ---
class SchoolWeekCreate(BaseModel):
    year: int = Field(..., ge=2000, le=2100)
    week_number: int = Field(..., ge=1, le=53)
    start_date: date
    end_date: date


class SchoolWeekUpdate(BaseModel):
    year: int | None = Field(default=None, ge=2000, le=2100)
    week_number: int | None = Field(default=None, ge=1, le=53)
    start_date: date | None = None
    end_date: date | None = None


class SchoolWeekResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    year: int
    week_number: int
    start_date: date
    end_date: date


# --- Rooms ---
class RoomCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    capacity: int | None = Field(default=None, ge=1)
    room_type: str | None = Field(default=None, max_length=50)
    is_active: bool = True


class RoomUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    capacity: int | None = Field(default=None, ge=1)
    room_type: str | None = Field(default=None, max_length=50)
    is_active: bool | None = None


class RoomResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    capacity: int | None = None
    room_type: str | None = None
    is_active: bool


# --- System Settings ---
class SystemSettingsResponse(BaseModel):
    active_weekdays: list[int]
    max_consecutive_periods: int
    enable_rooms: bool
    require_unavailability_approval: bool
    solver_timeout_seconds: int
    extra: dict[str, Any] = Field(default_factory=dict)


class SystemSettingsUpdate(BaseModel):
    active_weekdays: list[int] | None = None
    max_consecutive_periods: int | None = Field(default=None, ge=1)
    enable_rooms: bool | None = None
    require_unavailability_approval: bool | None = None
    solver_timeout_seconds: int | None = Field(default=None, ge=1, le=600)

