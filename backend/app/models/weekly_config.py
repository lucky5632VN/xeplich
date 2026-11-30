from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class SchoolWeekClassRequirement(Base):
    """Số tiết yêu cầu theo (tuần, lớp, môn, buổi, loại) — ghi đè cấu hình mặc định."""

    __tablename__ = "school_week_class_requirements"
    __table_args__ = (
        UniqueConstraint(
            "school_week_id",
            "class_id",
            "subject_id",
            "session",
            "kind",
            name="uq_week_cls_req",
        ),
        CheckConstraint("periods >= 0", name="ck_week_cls_req_periods"),
        CheckConstraint("block_size IN (1, 2)", name="ck_week_cls_req_block_size"),
        CheckConstraint("session IN ('morning', 'afternoon')", name="ck_week_cls_req_session"),
        CheckConstraint(
            "kind IN ('normal', 'makeup', 'extra', 'review')",
            name="ck_week_cls_req_kind",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_week_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("school_weeks.id", ondelete="CASCADE"), nullable=False, index=True
    )
    class_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("classes.id", ondelete="RESTRICT"), nullable=False
    )
    subject_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=False
    )
    periods: Mapped[int] = mapped_column(Integer, nullable=False)
    block_size: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    session: Mapped[str] = mapped_column(
        String(20), default="morning", server_default="morning", nullable=False
    )
    kind: Mapped[str] = mapped_column(
        String(20), default="normal", server_default="normal", nullable=False
    )


class SchoolWeekAssignment(Base):
    """Phân công GV theo (tuần, lớp, môn) — cho phép nhiều GV cùng dạy kèm hạn ngạch."""

    __tablename__ = "school_week_assignments"
    __table_args__ = (
        UniqueConstraint(
            "school_week_id",
            "class_id",
            "subject_id",
            "teacher_id",
            name="uq_week_assign_cls_subj_tch",
        ),
        CheckConstraint(
            "periods_quota IS NULL OR periods_quota >= 0",
            name="ck_week_assign_quota_non_neg",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_week_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("school_weeks.id", ondelete="CASCADE"), nullable=False, index=True
    )
    class_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("classes.id", ondelete="RESTRICT"), nullable=False
    )
    subject_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=False
    )
    teacher_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("teachers.id", ondelete="RESTRICT"), nullable=False
    )
    periods_quota: Mapped[int | None] = mapped_column(Integer, nullable=True)


class TeacherWeekRule(Base):
    """Quy tắc định mức theo tuần cho từng GV (NULL = dùng mặc định toàn cục)."""

    __tablename__ = "teacher_week_rules"
    __table_args__ = (
        UniqueConstraint("school_week_id", "teacher_id", name="uq_teacher_week_rule"),
        CheckConstraint(
            "max_per_day IS NULL OR max_per_day >= 0",
            name="ck_teacher_week_rule_day",
        ),
        CheckConstraint(
            "max_per_week IS NULL OR max_per_week >= 0",
            name="ck_teacher_week_rule_week",
        ),
        CheckConstraint(
            "max_consecutive IS NULL OR max_consecutive >= 1",
            name="ck_teacher_week_rule_consec",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_week_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("school_weeks.id", ondelete="CASCADE"), nullable=False, index=True
    )
    teacher_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("teachers.id", ondelete="CASCADE"), nullable=False
    )
    max_per_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_per_week: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_consecutive: Mapped[int | None] = mapped_column(Integer, nullable=True)


class SchoolWeekRule(Base):
    """Cấu hình ghi đè theo tuần theo phạm vi toàn trường / khối / lớp."""

    __tablename__ = "school_week_rules"
    __table_args__ = (
        CheckConstraint(
            "scope_type IN ('school', 'grade', 'class')",
            name="ck_school_week_rules_scope",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_week_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("school_weeks.id", ondelete="CASCADE"), nullable=False, index=True
    )
    rule_key: Mapped[str] = mapped_column(String(100), nullable=False)
    value: Mapped[dict | list | int | float | bool | str | None] = mapped_column(JSON, nullable=True)
    scope_type: Mapped[str] = mapped_column(
        String(20), default="school", server_default="school", nullable=False
    )
    grade: Mapped[str | None] = mapped_column(String(20), nullable=True)
    class_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("classes.id", ondelete="CASCADE"), nullable=True
    )


class AfternoonRequest(Base):
    """Danh sách yêu cầu buổi chiều theo tuần (đặt vào ô trống buổi chiều)."""

    __tablename__ = "afternoon_requests"
    __table_args__ = (
        CheckConstraint("periods > 0", name="ck_afternoon_req_periods"),
        CheckConstraint("block_size IN (1, 2)", name="ck_afternoon_req_block_size"),
        CheckConstraint(
            "kind IN ('normal', 'makeup', 'extra', 'review')",
            name="ck_afternoon_req_kind",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_week_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("school_weeks.id", ondelete="CASCADE"), nullable=False, index=True
    )
    class_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("classes.id", ondelete="RESTRICT"), nullable=False
    )
    subject_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=False
    )
    periods: Mapped[int] = mapped_column(Integer, nullable=False)
    block_size: Mapped[int] = mapped_column(Integer, default=2, server_default="2", nullable=False)
    kind: Mapped[str] = mapped_column(
        String(20), default="normal", server_default="normal", nullable=False
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

