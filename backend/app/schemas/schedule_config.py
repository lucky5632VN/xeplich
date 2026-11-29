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
    start_time: time | None = None
    end_time: time | None = None


class PeriodUpdate(BaseModel):
    session_id: int | None = None
    index_in_session: int | None = Field(default=None, ge=1)
    start_time: time | None = None
    end_time: time | None = None


class PeriodResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    session_id: int
    index_in_session: int
    start_time: time | None = None
    end_time: time | None = None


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

