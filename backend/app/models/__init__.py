from app.core.database import Base
from app.models.academic import (
    Assignment,
    AssignmentRequest,
    ClassSubjectRequirement,
    CurriculumGroup,
    CurriculumGroupRequirement,
    SchoolClass,
    Subject,
    TeacherSubject,
)
from app.models.room import Room
from app.models.schedule_config import Period, ScheduleSession, SchoolWeek, SystemSetting
from app.models.teacher import PendingTeacherAlias, Teacher, TeacherAlias
from app.models.timetable import TeacherUnavailability, TimetableChangeLog, TimetableEntry
from app.models.user import User

__all__ = [
    "Base",
    "Assignment",
    "AssignmentRequest",
    "ClassSubjectRequirement",
    "CurriculumGroup",
    "CurriculumGroupRequirement",
    "Period",
    "Room",
    "ScheduleSession",
    "SchoolClass",
    "SchoolWeek",
    "Subject",
    "SystemSetting",
    "PendingTeacherAlias",
    "Teacher",
    "TeacherAlias",
    "TeacherSubject",
    "TeacherUnavailability",
    "TimetableChangeLog",
    "TimetableEntry",
    "User",
]

