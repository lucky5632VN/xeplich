from pydantic import BaseModel, ConfigDict, Field


class TeacherAliasCreate(BaseModel):
    alias: str = Field(..., min_length=1, max_length=100)
    teacher_id: int


class TeacherAliasResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    alias: str
    teacher_id: int


class PendingTeacherAliasResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    alias: str
    candidate_teacher_ids: list[int] | None = None
    reason: str | None = None
    status: str
    resolved_teacher_id: int | None = None


class PendingTeacherAliasResolve(BaseModel):
    status: str = Field(..., pattern="^(approved|rejected)$")
    resolved_teacher_id: int | None = None


class DirectoryImportResponse(BaseModel):
    created_teachers: int
    updated_teachers: int
    created_aliases: int
    pending_approvals: int

