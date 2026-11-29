from sqlalchemy import Boolean, CheckConstraint, Integer, String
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
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

