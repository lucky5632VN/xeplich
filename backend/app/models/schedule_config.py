from datetime import date, time

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Integer, JSON, String, Text, Time, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class SystemSetting(Base):
    """Cấu hình toàn cục của hệ thống (không hard-code)."""

    __tablename__ = "system_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    value: Mapped[dict | list | int | float | bool | str | None] = mapped_column(JSON, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)


class ScheduleSession(Base):
    """Buổi học trong ngày (ví dụ: Sáng, Chiều)."""

    __tablename__ = "schedule_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    order_index: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)

    periods: Mapped[list["Period"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="Period.index_in_session",
    )


class Period(Base):
    """Tiết học hoặc khối tiết thuộc một buổi học (block_size = 1 hoặc 2)."""

    __tablename__ = "periods"
    __table_args__ = (
        UniqueConstraint("session_id", "index_in_session", name="uq_period_session_index"),
        CheckConstraint("block_size IN (1, 2)", name="ck_periods_block_size"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("schedule_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    index_in_session: Mapped[int] = mapped_column(Integer, nullable=False)
    block_size: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    start_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    end_time: Mapped[time | None] = mapped_column(Time, nullable=True)

    session: Mapped["ScheduleSession"] = relationship(back_populates="periods")


class SchoolSessionWeekday(Base):
    """Thứ học được bật theo từng buổi (sáng và chiều có thể khác nhau)."""

    __tablename__ = "school_sessions_weekdays"
    __table_args__ = (
        UniqueConstraint("session_id", "weekday", name="uq_session_weekday"),
        CheckConstraint("weekday BETWEEN 2 AND 8", name="ck_session_weekdays_range"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("schedule_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    weekday: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1", nullable=False)


class SchoolWeek(Base):
    """Tuần học theo năm học."""

    __tablename__ = "school_weeks"
    __table_args__ = (UniqueConstraint("year", "week_number", name="uq_school_week_year_number"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    week_number: Mapped[int] = mapped_column(Integer, nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)

