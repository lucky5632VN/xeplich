from pydantic import BaseModel, Field

from app.schemas.timetable import ConflictIssueSchema, TimetableEntryResponse


class AutoScheduleRequest(BaseModel):
    scope: str = Field(default="both", pattern="^(morning|afternoon|both)$")
    timeout_seconds: int | None = Field(default=None, ge=1, le=300)
    mode: str = Field(default="full", pattern="^(full|repair)$")
    require_morning_full_grid: bool = False


class AutoScheduleResponse(BaseModel):
    status: str  # OPTIMAL | FEASIBLE | INFEASIBLE
    solve_time_seconds: float
    created_count: int
    kept_locked_count: int
    conflicts: list[str] = Field(default_factory=list)
    soft_warnings: list[ConflictIssueSchema] = Field(default_factory=list)
    entries: list[TimetableEntryResponse] = Field(default_factory=list)
    diff: list[dict] = Field(default_factory=list)

