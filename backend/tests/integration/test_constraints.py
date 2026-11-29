from collections.abc import Generator
from datetime import date, time
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.database import _build_engine
from app.models import (
    Base,
    ClassSubjectRequirement,
    Period,
    Room,
    ScheduleSession,
    SchoolClass,
    SchoolWeek,
    Subject,
    Teacher,
    TeacherUnavailability,
    TimetableEntry,
    User,
)


@pytest.fixture()
def db_session(tmp_path: Path) -> Generator[Session, None, None]:
    """Tạo SQLite DB tạm với PRAGMA foreign_keys=ON cho mỗi test tích hợp."""
    db_file = tmp_path / "test_constraints.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_connection: object, _connection_record: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _seed_base_entities(db: Session) -> dict[str, object]:
    """Tạo dữ liệu nền tối thiểu để test các ràng buộc trên timetable_entries."""
    morning = ScheduleSession(name="Sáng", order_index=1)
    afternoon = ScheduleSession(name="Chiều", order_index=2)
    db.add_all([morning, afternoon])
    db.flush()

    p_morning_1 = Period(
        session_id=morning.id,
        index_in_session=1,
        start_time=time(7, 0),
        end_time=time(7, 45),
    )
    p_afternoon_1 = Period(
        session_id=afternoon.id,
        index_in_session=1,
        start_time=time(13, 30),
        end_time=time(14, 15),
    )
    db.add_all([p_morning_1, p_afternoon_1])

    week = SchoolWeek(
        year=2026,
        week_number=1,
        start_date=date(2026, 11, 23),
        end_date=date(2026, 11, 29),
    )
    db.add(week)

    t1 = Teacher(code="GV01", full_name="Nguyễn Văn A", max_periods_per_week=20, max_periods_per_day=5)
    t2 = Teacher(code="GV02", full_name="Trần Thị B", max_periods_per_week=20, max_periods_per_day=5)
    db.add_all([t1, t2])

    s1 = Subject(code="TOAN", name="Toán")
    s2 = Subject(code="VAN", name="Ngữ văn")
    db.add_all([s1, s2])

    c1 = SchoolClass(name="6A1", grade="6")
    c2 = SchoolClass(name="6A2", grade="6")
    db.add_all([c1, c2])

    r1 = Room(name="P101", capacity=40)
    db.add(r1)

    db.commit()
    return {
        "week": week,
        "p_morning_1": p_morning_1,
        "p_afternoon_1": p_afternoon_1,
        "t1": t1,
        "t2": t2,
        "s1": s1,
        "s2": s2,
        "c1": c1,
        "c2": c2,
        "r1": r1,
    }


def test_duplicate_teacher_same_period_raises_integrity_error(db_session: Session) -> None:
    data = _seed_base_entities(db_session)
    week: SchoolWeek = data["week"]  # type: ignore[assignment]
    p1: Period = data["p_morning_1"]  # type: ignore[assignment]
    t1: Teacher = data["t1"]  # type: ignore[assignment]
    s1: Subject = data["s1"]  # type: ignore[assignment]
    c1: SchoolClass = data["c1"]  # type: ignore[assignment]
    c2: SchoolClass = data["c2"]  # type: ignore[assignment]

    db_session.add(
        TimetableEntry(
            school_week_id=week.id,
            weekday=2,
            period_id=p1.id,
            class_id=c1.id,
            subject_id=s1.id,
            teacher_id=t1.id,
        )
    )
    db_session.commit()

    db_session.add(
        TimetableEntry(
            school_week_id=week.id,
            weekday=2,
            period_id=p1.id,
            class_id=c2.id,
            subject_id=s1.id,
            teacher_id=t1.id,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_duplicate_class_same_period_raises_integrity_error(db_session: Session) -> None:
    data = _seed_base_entities(db_session)
    week: SchoolWeek = data["week"]  # type: ignore[assignment]
    p1: Period = data["p_morning_1"]  # type: ignore[assignment]
    t1: Teacher = data["t1"]  # type: ignore[assignment]
    t2: Teacher = data["t2"]  # type: ignore[assignment]
    s1: Subject = data["s1"]  # type: ignore[assignment]
    s2: Subject = data["s2"]  # type: ignore[assignment]
    c1: SchoolClass = data["c1"]  # type: ignore[assignment]

    db_session.add(
        TimetableEntry(
            school_week_id=week.id,
            weekday=2,
            period_id=p1.id,
            class_id=c1.id,
            subject_id=s1.id,
            teacher_id=t1.id,
        )
    )
    db_session.commit()

    db_session.add(
        TimetableEntry(
            school_week_id=week.id,
            weekday=2,
            period_id=p1.id,
            class_id=c1.id,
            subject_id=s2.id,
            teacher_id=t2.id,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_duplicate_room_when_room_id_present_raises_integrity_error(db_session: Session) -> None:
    data = _seed_base_entities(db_session)
    week: SchoolWeek = data["week"]  # type: ignore[assignment]
    p1: Period = data["p_morning_1"]  # type: ignore[assignment]
    t1: Teacher = data["t1"]  # type: ignore[assignment]
    t2: Teacher = data["t2"]  # type: ignore[assignment]
    s1: Subject = data["s1"]  # type: ignore[assignment]
    s2: Subject = data["s2"]  # type: ignore[assignment]
    c1: SchoolClass = data["c1"]  # type: ignore[assignment]
    c2: SchoolClass = data["c2"]  # type: ignore[assignment]
    r1: Room = data["r1"]  # type: ignore[assignment]

    db_session.add(
        TimetableEntry(
            school_week_id=week.id,
            weekday=2,
            period_id=p1.id,
            class_id=c1.id,
            subject_id=s1.id,
            teacher_id=t1.id,
            room_id=r1.id,
        )
    )
    db_session.commit()

    db_session.add(
        TimetableEntry(
            school_week_id=week.id,
            weekday=2,
            period_id=p1.id,
            class_id=c2.id,
            subject_id=s2.id,
            teacher_id=t2.id,
            room_id=r1.id,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_multiple_entries_with_null_room_id_allowed(db_session: Session) -> None:
    data = _seed_base_entities(db_session)
    week: SchoolWeek = data["week"]  # type: ignore[assignment]
    p1: Period = data["p_morning_1"]  # type: ignore[assignment]
    t1: Teacher = data["t1"]  # type: ignore[assignment]
    t2: Teacher = data["t2"]  # type: ignore[assignment]
    s1: Subject = data["s1"]  # type: ignore[assignment]
    s2: Subject = data["s2"]  # type: ignore[assignment]
    c1: SchoolClass = data["c1"]  # type: ignore[assignment]
    c2: SchoolClass = data["c2"]  # type: ignore[assignment]

    e1 = TimetableEntry(
        school_week_id=week.id,
        weekday=2,
        period_id=p1.id,
        class_id=c1.id,
        subject_id=s1.id,
        teacher_id=t1.id,
        room_id=None,
    )
    e2 = TimetableEntry(
        school_week_id=week.id,
        weekday=2,
        period_id=p1.id,
        class_id=c2.id,
        subject_id=s2.id,
        teacher_id=t2.id,
        room_id=None,
    )
    db_session.add_all([e1, e2])
    db_session.commit()

    assert e1.id is not None
    assert e2.id is not None


@pytest.mark.parametrize("invalid_weekday", [1, 9])
def test_weekday_out_of_range_raises_integrity_error(
    db_session: Session,
    invalid_weekday: int,
) -> None:
    data = _seed_base_entities(db_session)
    week: SchoolWeek = data["week"]  # type: ignore[assignment]
    p1: Period = data["p_morning_1"]  # type: ignore[assignment]
    t1: Teacher = data["t1"]  # type: ignore[assignment]
    s1: Subject = data["s1"]  # type: ignore[assignment]
    c1: SchoolClass = data["c1"]  # type: ignore[assignment]

    db_session.add(
        TimetableEntry(
            school_week_id=week.id,
            weekday=invalid_weekday,
            period_id=p1.id,
            class_id=c1.id,
            subject_id=s1.id,
            teacher_id=t1.id,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_delete_teacher_referenced_by_timetable_raises_integrity_error(
    db_session: Session,
) -> None:
    data = _seed_base_entities(db_session)
    week: SchoolWeek = data["week"]  # type: ignore[assignment]
    p1: Period = data["p_morning_1"]  # type: ignore[assignment]
    t1: Teacher = data["t1"]  # type: ignore[assignment]
    s1: Subject = data["s1"]  # type: ignore[assignment]
    c1: SchoolClass = data["c1"]  # type: ignore[assignment]

    db_session.add(
        TimetableEntry(
            school_week_id=week.id,
            weekday=2,
            period_id=p1.id,
            class_id=c1.id,
            subject_id=s1.id,
            teacher_id=t1.id,
        )
    )
    db_session.commit()

    db_session.delete(t1)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_same_teacher_morning_and_afternoon_same_day_allowed(db_session: Session) -> None:
    data = _seed_base_entities(db_session)
    week: SchoolWeek = data["week"]  # type: ignore[assignment]
    p_morning: Period = data["p_morning_1"]  # type: ignore[assignment]
    p_afternoon: Period = data["p_afternoon_1"]  # type: ignore[assignment]
    t1: Teacher = data["t1"]  # type: ignore[assignment]
    s1: Subject = data["s1"]  # type: ignore[assignment]
    c1: SchoolClass = data["c1"]  # type: ignore[assignment]
    c2: SchoolClass = data["c2"]  # type: ignore[assignment]

    e_morning = TimetableEntry(
        school_week_id=week.id,
        weekday=2,
        period_id=p_morning.id,
        class_id=c1.id,
        subject_id=s1.id,
        teacher_id=t1.id,
    )
    e_afternoon = TimetableEntry(
        school_week_id=week.id,
        weekday=2,
        period_id=p_afternoon.id,
        class_id=c2.id,
        subject_id=s1.id,
        teacher_id=t1.id,
    )
    db_session.add_all([e_morning, e_afternoon])
    db_session.commit()

    assert e_morning.id is not None
    assert e_afternoon.id is not None


@pytest.fixture()
def migrated_db_session(tmp_path: Path) -> Generator[Session, None, None]:
    """Tạo SQLite DB tạm chạy qua alembic upgrade head và dùng _build_engine thật của app."""
    db_file = tmp_path / "migrated.db"
    db_url = f"sqlite:///{db_file}"

    backend_dir = Path(__file__).resolve().parents[2]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    original_db_url = settings.database_url
    settings.database_url = db_url
    try:
        command.upgrade(alembic_cfg, "head")
    finally:
        settings.database_url = original_db_url

    engine = _build_engine(db_url)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_sqlite_pragma_foreign_keys_is_enforced_by_app_engine(
    migrated_db_session: Session,
) -> None:
    fk_status = migrated_db_session.execute(text("PRAGMA foreign_keys")).scalar_one()
    assert fk_status == 1

    # Chèn Period với session_id không tồn tại phải bị chặn bởi FK
    migrated_db_session.add(Period(session_id=999999, index_in_session=1))
    with pytest.raises(IntegrityError):
        migrated_db_session.commit()
    migrated_db_session.rollback()


def test_check_constraints_present_in_sqlite_master(migrated_db_session: Session) -> None:
    rows = migrated_db_session.execute(
        text(
            "SELECT name, sql FROM sqlite_master WHERE type = 'table' AND name IN "
            "('teachers', 'users', 'class_subject_requirements', 'teacher_unavailability', 'timetable_entries')"
        )
    ).fetchall()
    ddl_by_table = {row[0]: (row[1] or "") for row in rows}

    assert "ck_teachers_max_week_non_negative" in ddl_by_table["teachers"]
    assert "ck_teachers_max_day_non_negative" in ddl_by_table["teachers"]
    assert "ck_users_role" in ddl_by_table["users"]
    assert "ck_class_subject_req_periods_non_negative" in ddl_by_table["class_subject_requirements"]
    assert "ck_teacher_unavailability_weekday_range" in ddl_by_table["teacher_unavailability"]
    assert "ck_teacher_unavailability_status" in ddl_by_table["teacher_unavailability"]
    assert "ck_timetable_entries_weekday_range" in ddl_by_table["timetable_entries"]


def test_user_role_check_constraint_rejects_invalid_role(migrated_db_session: Session) -> None:
    migrated_db_session.add(
        User(username="bad_role_user", password_hash="hash", role="student")
    )
    with pytest.raises(IntegrityError):
        migrated_db_session.commit()
    migrated_db_session.rollback()


def test_teacher_unavailability_status_and_weekday_check_constraints(
    migrated_db_session: Session,
) -> None:
    teacher = Teacher(
        code="GV99",
        full_name="Giáo viên Test",
        max_periods_per_week=20,
        max_periods_per_day=5,
    )
    migrated_db_session.add(teacher)
    migrated_db_session.commit()

    migrated_db_session.add(
        TeacherUnavailability(teacher_id=teacher.id, weekday=2, status="unknown")
    )
    with pytest.raises(IntegrityError):
        migrated_db_session.commit()
    migrated_db_session.rollback()

    migrated_db_session.add(
        TeacherUnavailability(teacher_id=teacher.id, weekday=9, status="approved")
    )
    with pytest.raises(IntegrityError):
        migrated_db_session.commit()
    migrated_db_session.rollback()


def test_non_negative_periods_check_constraints(migrated_db_session: Session) -> None:
    migrated_db_session.add(
        Teacher(
            code="GV_NEG1",
            full_name="Test Âm Tuần",
            max_periods_per_week=-1,
            max_periods_per_day=4,
        )
    )
    with pytest.raises(IntegrityError):
        migrated_db_session.commit()
    migrated_db_session.rollback()

    migrated_db_session.add(
        Teacher(
            code="GV_NEG2",
            full_name="Test Âm Ngày",
            max_periods_per_week=15,
            max_periods_per_day=-1,
        )
    )
    with pytest.raises(IntegrityError):
        migrated_db_session.commit()
    migrated_db_session.rollback()

    school_class = SchoolClass(name="6A9", grade="6")
    subject = Subject(code="LY", name="Vật lý")
    migrated_db_session.add_all([school_class, subject])
    migrated_db_session.commit()

    migrated_db_session.add(
        ClassSubjectRequirement(
            class_id=school_class.id,
            subject_id=subject.id,
            periods_per_week=-1,
        )
    )
    with pytest.raises(IntegrityError):
        migrated_db_session.commit()
    migrated_db_session.rollback()


def test_indexes_and_unique_constraints_intact_after_upgrade_head(
    migrated_db_session: Session,
) -> None:
    def _get_indexes(table_name: str) -> dict[str, tuple[int, list[str]]]:
        index_rows = migrated_db_session.execute(
            text(f"PRAGMA index_list('{table_name}')")
        ).fetchall()
        result: dict[str, tuple[int, list[str]]] = {}
        for idx_row in index_rows:
            idx_name = idx_row[1]
            is_unique = idx_row[2]
            cols = [
                col_row[2]
                for col_row in migrated_db_session.execute(
                    text(f"PRAGMA index_info('{idx_name}')")
                ).fetchall()
            ]
            result[idx_name] = (is_unique, cols)
        return result

    tt_indexes = _get_indexes("timetable_entries")
    assert "ix_timetable_week_teacher" in tt_indexes
    assert "ix_timetable_week_class" in tt_indexes
    assert "ix_timetable_week_room" in tt_indexes
    assert "ix_timetable_week_day_period" in tt_indexes
    assert tt_indexes["uq_timetable_week_day_period_room_not_null"] == (
        1,
        ["school_week_id", "weekday", "period_id", "room_id"],
    )

    unique_col_sets = [cols for (is_unique, cols) in tt_indexes.values() if is_unique == 1]
    assert ["school_week_id", "weekday", "period_id", "teacher_id"] in unique_col_sets
    assert ["school_week_id", "weekday", "period_id", "class_id"] in unique_col_sets

    assign_indexes = _get_indexes("assignments")
    assert "ix_assignments_teacher_id" in assign_indexes
    assert any(
        is_unique == 1 and cols == ["class_id", "subject_id"]
        for (is_unique, cols) in assign_indexes.values()
    )

    ts_indexes = _get_indexes("teacher_subjects")
    assert "ix_teacher_subjects_subject_id" in ts_indexes


