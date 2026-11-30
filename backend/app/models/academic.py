from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class CurriculumGroup(Base):
    """Nhóm chương trình học (ví dụ: Khối 10 chuẩn, Khối 10 chọn, Ban A, Ban B)."""

    __tablename__ = "curriculum_groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    grade: Mapped[str | None] = mapped_column(String(50), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1", nullable=False)


class CurriculumGroupRequirement(Base):
    """Số tiết yêu cầu mỗi tuần của một môn thuộc một nhóm chương trình."""

    __tablename__ = "curriculum_group_requirements"
    __table_args__ = (
        CheckConstraint(
            "periods_per_week >= 0",
            name="ck_curriculum_group_req_periods_non_negative",
        ),
    )

    curriculum_group_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("curriculum_groups.id", ondelete="CASCADE"),
        primary_key=True,
    )
    subject_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("subjects.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    periods_per_week: Mapped[int] = mapped_column(Integer, nullable=False)


class Subject(Base):
    """Môn học (môn biến thể như CĐ, cn, TT, Bù là bản ghi riêng, không tự gộp với môn gốc)."""

    __tablename__ = "subjects"
    __table_args__ = (
        CheckConstraint(
            "variant_kind IN ('normal', 'chuyen_de', 'cn', 'tt', 'bu')",
            name="ck_subjects_variant_kind",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    requires_special_room: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    special_room_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    is_heavy: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    variant_kind: Mapped[str] = mapped_column(
        String(20),
        default="normal",
        server_default="normal",
        nullable=False,
    )
    base_subject_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("subjects.id", ondelete="SET NULL"),
        nullable=True,
    )
    auto_schedule: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="1", nullable=False
    )
    allow_multi_class_same_slot: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0", nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1", nullable=False)


class SchoolClass(Base):
    """Lớp học."""

    __tablename__ = "classes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    grade: Mapped[str | None] = mapped_column(String(50), nullable=True)
    homeroom_teacher_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("teachers.id", ondelete="SET NULL"),
        nullable=True,
    )
    default_room_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("rooms.id", ondelete="SET NULL"),
        nullable=True,
    )
    curriculum_group_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("curriculum_groups.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    homeroom_teacher = relationship("Teacher", foreign_keys=[homeroom_teacher_id])
    default_room = relationship("Room", foreign_keys=[default_room_id])
    curriculum_group = relationship("CurriculumGroup", foreign_keys=[curriculum_group_id])


class TeacherSubject(Base):
    """Quan hệ giáo viên có thể dạy những môn nào."""

    __tablename__ = "teacher_subjects"
    __table_args__ = (Index("ix_teacher_subjects_subject_id", "subject_id"),)

    teacher_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("teachers.id", ondelete="CASCADE"),
        primary_key=True,
    )
    subject_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("subjects.id", ondelete="CASCADE"),
        primary_key=True,
    )


class ClassSubjectRequirement(Base):
    """Số tiết yêu cầu mỗi tuần của một môn cho một lớp."""

    __tablename__ = "class_subject_requirements"
    __table_args__ = (
        CheckConstraint(
            "periods_per_week >= 0",
            name="ck_class_subject_req_periods_non_negative",
        ),
    )

    class_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("classes.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    subject_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("subjects.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    periods_per_week: Mapped[int] = mapped_column(Integer, nullable=False)


class Assignment(Base):
    """Phân công giảng dạy: một cặp (lớp, môn) chỉ có một giáo viên dạy."""

    __tablename__ = "assignments"
    __table_args__ = (
        UniqueConstraint("class_id", "subject_id", name="uq_assignment_class_subject"),
        Index("ix_assignments_teacher_id", "teacher_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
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

    school_class = relationship("SchoolClass")
    subject = relationship("Subject")
    teacher = relationship("Teacher")
    room = relationship("Room")


class AssignmentRequest(Base):
    """Yêu cầu thay đổi phân công giảng dạy có tuần hiệu lực và quy trình duyệt."""

    __tablename__ = "assignment_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_assignment_requests_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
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
    from_teacher_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("teachers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    to_teacher_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("teachers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    requested_by: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    effective_week_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("school_weeks.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    decided_by: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class AssignmentTeacherSplit(Base):
    """Phân công nhiều GV cho cùng (lớp, môn) trong tuần kèm số tiết từng GV (ví dụ GDĐP)."""

    __tablename__ = "assignment_teacher_splits"
    __table_args__ = (
        UniqueConstraint(
            "school_week_id",
            "class_id",
            "subject_id",
            "teacher_id",
            name="uq_assign_splits_week_cls_subj_tch",
        ),
        CheckConstraint("periods_per_week >= 0", name="ck_assign_splits_periods_non_neg"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_week_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("school_weeks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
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
    periods_per_week: Mapped[int] = mapped_column(Integer, nullable=False)

