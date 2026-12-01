from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Teacher(Base):
    """Giáo viên (chỉ lưu thông tin phục vụ xếp lịch, không lưu thông tin nhạy cảm)."""

    __tablename__ = "teachers"
    __table_args__ = (
        CheckConstraint("max_periods_per_week >= 0", name="ck_teachers_max_week_non_negative"),
        CheckConstraint("max_periods_per_day >= 0", name="ck_teachers_max_day_non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    max_periods_per_week: Mapped[int] = mapped_column(Integer, nullable=False)
    max_periods_per_day: Mapped[int] = mapped_column(Integer, nullable=False)
    concurrent_role: Mapped[str | None] = mapped_column(String(100), nullable=True)
    reduction_periods: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    avoid_first_period: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    avoid_morning_last_and_afternoon_first: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0", nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class TeacherAlias(Base):
    """Tên viết tắt / bí danh duy nhất ánh xạ tới đúng một giáo viên."""

    __tablename__ = "teacher_aliases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    alias: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    teacher_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("teachers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )


class PendingTeacherAlias(Base):
    """Hàng chờ duyệt khi alias không khớp duy nhất một giáo viên (ví dụ HươngL/HươngT)."""

    __tablename__ = "pending_teacher_aliases"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_pending_teacher_alias_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    alias: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    candidate_teacher_ids: Mapped[list[int] | None] = mapped_column(JSON, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    resolved_teacher_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("teachers.id", ondelete="SET NULL"),
        nullable=True,
    )

