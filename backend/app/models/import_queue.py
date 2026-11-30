from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ImportPendingItem(Base):
    """Hàng chờ duyệt các ô TKB import không khớp môn, GV hoặc trùng GV theo lớp-môn."""

    __tablename__ = "import_pending_items"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    school_week_id: Mapped[int | None] = mapped_column(
        ForeignKey("school_weeks.id", ondelete="CASCADE"), nullable=True, index=True
    )
    session_code: Mapped[str] = mapped_column(String(32), nullable=False)
    weekday: Mapped[int | None] = mapped_column(Integer, nullable=True)
    period_id: Mapped[int | None] = mapped_column(
        ForeignKey("periods.id", ondelete="SET NULL"), nullable=True
    )
    class_id: Mapped[int | None] = mapped_column(
        ForeignKey("classes.id", ondelete="SET NULL"), nullable=True
    )
    class_name_raw: Mapped[str | None] = mapped_column(String(64), nullable=True)
    raw_cell: Mapped[str] = mapped_column(Text, nullable=False)
    issue_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    subject_raw: Mapped[str | None] = mapped_column(String(128), nullable=True)
    teacher_raw: Mapped[str | None] = mapped_column(String(128), nullable=True)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending", index=True
    )
    resolved_subject_id: Mapped[int | None] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True
    )
    resolved_teacher_id: Mapped[int | None] = mapped_column(
        ForeignKey("teachers.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

