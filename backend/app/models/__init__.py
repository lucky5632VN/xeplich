from app.core.database import Base
from app.models.academic import (
    Assignment,
    AssignmentRequest,
    AssignmentTeacherSplit,
    ClassSubjectRequirement,
    CurriculumGroup,
    CurriculumGroupRequirement,
    SchoolClass,
    Subject,
    TeacherSubject,
)
from app.models.import_queue import ImportPendingItem
from app.models.room import Room
from app.models.schedule_config import (
    Period,
    ScheduleSession,
    SchoolSessionWeekday,
    SchoolWeek,
    SystemSetting,
)
from app.models.teacher import PendingTeacherAlias, Teacher, TeacherAlias
from app.models.timetable import (
    ClassBlockedSlot,
    LessonGroup,
    LessonGroupClass,
    SchoolEvent,
    TeacherUnavailability,
    TimetableChangeLog,
    TimetableEntry,
    TimetableVersion,
)
from app.models.user import User
from app.models.weekly_config import (
    AfternoonRequest,
    SchoolWeekAssignment,
    SchoolWeekClassRequirement,
    SchoolWeekRule,
    TeacherWeekRule,
)

__all__ = [
    "Base",
    "Assignment",
    "AssignmentRequest",
    "AssignmentTeacherSplit",
    "ClassSubjectRequirement",
    "ClassBlockedSlot",
    "CurriculumGroup",
    "CurriculumGroupRequirement",
    "ImportPendingItem",
    "LessonGroup",
    "LessonGroupClass",
    "Period",
    "Room",
    "ScheduleSession",
    "SchoolClass",
    "SchoolEvent",
    "SchoolSessionWeekday",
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
    "TimetableVersion",
    "AfternoonRequest",
    "SchoolWeekAssignment",
    "SchoolWeekClassRequirement",
    "SchoolWeekRule",
    "TeacherWeekRule",
    "User",
]

