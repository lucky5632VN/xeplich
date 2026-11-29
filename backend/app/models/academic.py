from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class Subject(Base):
    """Môn học."""

    __tablename__ = "subjects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    requires_special_room: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    special_room_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    is_heavy: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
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
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    homeroom_teacher = relationship("Teacher", foreign_keys=[homeroom_teacher_id])
    default_room = relationship("Room", foreign_keys=[default_room_id])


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

