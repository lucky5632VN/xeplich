from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class LessonGroup(Base):
    """Buổi học nhóm liên lớp: một tiết, một GV, nhiều lớp."""

    __tablename__ = "lesson_groups"
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 2 AND 8", name="ck_lesson_groups_weekday_range"),
        CheckConstraint(
            "kind IN ('normal', 'makeup', 'hsg', 'support', 'exam_prep', 'gdqp')",
            name="ck_lesson_groups_kind",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_week_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("school_weeks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    weekday: Mapped[int] = mapped_column(Integer, nullable=False)
    period_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("periods.id", ondelete="CASCADE"),
        nullable=False,
    )
    teacher_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("teachers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    subject_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("subjects.id", ondelete="RESTRICT"),
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(String(20), default="normal", nullable=False)


class LessonGroupClass(Base):
    """Danh sách các lớp tham gia trong một buổi học nhóm liên lớp."""

    __tablename__ = "lesson_group_classes"

    group_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("lesson_groups.id", ondelete="CASCADE"),
        primary_key=True,
    )
    class_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("classes.id", ondelete="RESTRICT"),
        primary_key=True,
    )


class TimetableEntry(Base):
    """Một tiết được xếp trong thời khoá biểu của một tuần."""

    __tablename__ = "timetable_entries"
    __table_args__ = (
        Index(
            "uq_timetable_week_day_period_teacher_single",
            "school_week_id",
            "weekday",
            "period_id",
            "teacher_id",
            unique=True,
            sqlite_where=text("lesson_group_id IS NULL AND allow_multi_class_slot = 0"),
            postgresql_where=text("lesson_group_id IS NULL AND allow_multi_class_slot = false"),
        ),
        UniqueConstraint(
            "school_week_id",
            "weekday",
            "period_id",
            "class_id",
            name="uq_timetable_week_day_period_class",
        ),
        Index(
            "uq_timetable_week_day_period_room_not_null",
            "school_week_id",
            "weekday",
            "period_id",
            "room_id",
            unique=True,
            sqlite_where=text("room_id IS NOT NULL"),
            postgresql_where=text("room_id IS NOT NULL"),
        ),
        Index("ix_timetable_week_teacher", "school_week_id", "teacher_id"),
        Index("ix_timetable_week_class", "school_week_id", "class_id"),
        Index("ix_timetable_week_room", "school_week_id", "room_id"),
        Index("ix_timetable_week_day_period", "school_week_id", "weekday", "period_id"),
        CheckConstraint("weekday BETWEEN 2 AND 8", name="ck_timetable_entries_weekday_range"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_week_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("school_weeks.id", ondelete="CASCADE"),
        nullable=False,
    )
    weekday: Mapped[int] = mapped_column(Integer, nullable=False)  # 2..7, 8=Chủ Nhật
    period_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("periods.id", ondelete="CASCADE"),
        nullable=False,
    )
    class_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("classes.id", ondelete="RESTRICT"),
        nullable=False,
    )
    subject_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("subjects.id", ondelete="RESTRICT"),
        nullable=False,
    )
    teacher_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("teachers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    room_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("rooms.id", ondelete="SET NULL"),
        nullable=True,
    )
    lesson_group_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("lesson_groups.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    allow_multi_class_slot: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0", nullable=False
    )
    is_locked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


class TeacherUnavailability(Base):
    """Lịch bận của giáo viên (theo thứ, có thể chỉ định tiết hoặc cả ngày nếu period_id NULL)."""

    __tablename__ = "teacher_unavailability"
    __table_args__ = (
        CheckConstraint(
            "weekday BETWEEN 2 AND 8",
            name="ck_teacher_unavailability_weekday_range",
        ),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_teacher_unavailability_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    teacher_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("teachers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    school_week_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("school_weeks.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    session_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("schedule_sessions.id", ondelete="CASCADE"),
        nullable=True,
    )
    weekday: Mapped[int] = mapped_column(Integer, nullable=False)
    period_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("periods.id", ondelete="CASCADE"),
        nullable=True,
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20),
        default="approved",
        nullable=False,
    )  # 'pending' | 'approved' | 'rejected'


class TimetableChangeLog(Base):
    """Lịch sử thay đổi thời khoá biểu theo tuần."""

    __tablename__ = "timetable_change_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_week_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("school_weeks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    action: Mapped[str] = mapped_column(String(50), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    before_data: Mapped[dict | list | None] = mapped_column(JSON, nullable=True)
    after_data: Mapped[dict | list | None] = mapped_column(JSON, nullable=True)


class SchoolEvent(Base):
    """Sự kiện toàn trường hoặc theo lớp (ví dụ: Họp CB chặn mọi lớp và GV)."""

    __tablename__ = "school_events"
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 2 AND 8", name="ck_school_events_weekday_range"),
        CheckConstraint("scope IN ('school', 'class')", name="ck_school_events_scope"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_week_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("school_weeks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    weekday: Mapped[int] = mapped_column(Integer, nullable=False)
    period_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("periods.id", ondelete="CASCADE"),
        nullable=False,
    )
    scope: Mapped[str] = mapped_column(String(20), nullable=False)  # 'school' | 'class'
    class_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("classes.id", ondelete="CASCADE"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    is_blocking: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1", nullable=False)
    block_auto: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1", nullable=False)


class ClassBlockedSlot(Base):
    """Ô chặn ('x') của từng lớp (không xếp học vào ô này)."""

    __tablename__ = "class_blocked_slots"
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 2 AND 8", name="ck_class_blocked_slots_weekday_range"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_week_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("school_weeks.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    class_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("classes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    weekday: Mapped[int] = mapped_column(Integer, nullable=False)
    period_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("periods.id", ondelete="CASCADE"),
        nullable=False,
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class TimetableVersion(Base):
    """Phiên bản thời khoá biểu theo tuần (nháp hoặc đã công bố)."""

    __tablename__ = "timetable_versions"
    __table_args__ = (
        UniqueConstraint("school_week_id", "version_number", name="uq_timetable_versions_week_num"),
        CheckConstraint("status IN ('draft', 'published')", name="ck_timetable_versions_status"),
        Index(
            "uq_timetable_versions_week_published",
            "school_week_id",
            unique=True,
            sqlite_where=text("status = 'published'"),
            postgresql_where=text("status = 'published'"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_week_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("school_weeks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)
    created_by: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

