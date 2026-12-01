from pydantic import BaseModel, ConfigDict, Field


# --- Teachers ---
class TeacherCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=50)
    full_name: str = Field(..., min_length=1, max_length=150)
    max_periods_per_week: int = Field(..., ge=0)
    max_periods_per_day: int = Field(..., ge=0)
    concurrent_role: str | None = Field(default=None, max_length=100)
    reduction_periods: int = Field(default=0, ge=0, le=30)
    avoid_first_period: bool = False
    avoid_morning_last_and_afternoon_first: bool = False
    is_active: bool = True


class TeacherUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=50)
    full_name: str | None = Field(default=None, min_length=1, max_length=150)
    max_periods_per_week: int | None = Field(default=None, ge=0)
    max_periods_per_day: int | None = Field(default=None, ge=0)
    concurrent_role: str | None = Field(default=None, max_length=100)
    reduction_periods: int | None = Field(default=None, ge=0, le=30)
    avoid_first_period: bool | None = None
    avoid_morning_last_and_afternoon_first: bool | None = None
    is_active: bool | None = None


class TeacherResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    full_name: str
    max_periods_per_week: int
    max_periods_per_day: int
    concurrent_role: str | None = None
    reduction_periods: int = 0
    avoid_first_period: bool = False
    avoid_morning_last_and_afternoon_first: bool = False
    is_active: bool


# --- Subjects ---
class SubjectCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=50)
    name: str = Field(..., min_length=1, max_length=150)
    requires_special_room: bool = False
    special_room_type: str | None = Field(default=None, max_length=50)
    is_heavy: bool = False
    variant_kind: str = Field(default="normal", pattern="^(normal|chuyen_de|cn|tt|bu)$")
    base_subject_id: int | None = None
    auto_schedule: bool = True
    allow_multi_class_same_slot: bool = False
    is_active: bool = True


class SubjectUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=50)
    name: str | None = Field(default=None, min_length=1, max_length=150)
    requires_special_room: bool | None = None
    special_room_type: str | None = Field(default=None, max_length=50)
    is_heavy: bool | None = None
    variant_kind: str | None = Field(default=None, pattern="^(normal|chuyen_de|cn|tt|bu)$")
    base_subject_id: int | None = None
    auto_schedule: bool | None = None
    allow_multi_class_same_slot: bool | None = None
    is_active: bool | None = None


class SubjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    requires_special_room: bool
    special_room_type: str | None = None
    is_heavy: bool
    variant_kind: str
    base_subject_id: int | None = None
    auto_schedule: bool = True
    allow_multi_class_same_slot: bool = False
    is_active: bool


# --- Teacher Subjects ---
class TeacherSubjectCreate(BaseModel):
    teacher_id: int
    subject_id: int


class TeacherSubjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    teacher_id: int
    subject_id: int


# --- Classes ---
class SchoolClassCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    grade: str | None = Field(default=None, max_length=50)
    homeroom_teacher_id: int | None = None
    default_room_id: int | None = None
    curriculum_group_id: int | None = None
    is_active: bool = True


class SchoolClassUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    grade: str | None = Field(default=None, max_length=50)
    homeroom_teacher_id: int | None = None
    default_room_id: int | None = None
    curriculum_group_id: int | None = None
    is_active: bool | None = None


class SchoolClassResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    grade: str | None = None
    homeroom_teacher_id: int | None = None
    default_room_id: int | None = None
    curriculum_group_id: int | None = None
    is_active: bool


# --- Curriculum Groups ---
class CurriculumGroupCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=50)
    name: str = Field(..., min_length=1, max_length=150)
    grade: str | None = Field(default=None, max_length=50)
    description: str | None = None
    is_active: bool = True


class CurriculumGroupUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=50)
    name: str | None = Field(default=None, min_length=1, max_length=150)
    grade: str | None = Field(default=None, max_length=50)
    description: str | None = None
    is_active: bool | None = None


class CurriculumGroupResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    grade: str | None = None
    description: str | None = None
    is_active: bool


class CurriculumGroupRequirementItem(BaseModel):
    subject_id: int
    periods_per_week: int = Field(..., ge=0)


class CurriculumGroupRequirementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    curriculum_group_id: int
    subject_id: int
    periods_per_week: int


# --- Class Subject Requirements ---
class ClassSubjectRequirementCreate(BaseModel):
    class_id: int
    subject_id: int
    periods_per_week: int = Field(..., ge=0)


class ClassSubjectRequirementUpdate(BaseModel):
    periods_per_week: int = Field(..., ge=0)


class ClassSubjectRequirementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    class_id: int
    subject_id: int
    periods_per_week: int


# --- Assignments ---
class AssignmentCreate(BaseModel):
    class_id: int
    subject_id: int
    teacher_id: int
    room_id: int | None = None


class AssignmentUpdate(BaseModel):
    teacher_id: int | None = None
    room_id: int | None = None


class AssignmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    class_id: int
    subject_id: int
    teacher_id: int
    room_id: int | None = None

