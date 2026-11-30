from app.services.conflict_checker import (
    CandidateEntry,
    ClassInfo,
    ConflictConfig,
    ExistingEntry,
    PeriodInfo,
    SubjectInfo,
    TeacherInfo,
    UnavailabilityInfo,
    check_timetable_conflicts,
)


def _base_fixtures() -> tuple[
    dict[int, TeacherInfo],
    dict[int, ClassInfo],
    dict[int, SubjectInfo],
    dict[int, PeriodInfo],
    set[tuple[int, int, int]],
    ConflictConfig,
]:
    teachers = {
        1: TeacherInfo(1, "Nguyễn Văn A", max_periods_per_week=10, max_periods_per_day=3, is_active=True),
        2: TeacherInfo(2, "Trần Thị B", max_periods_per_week=10, max_periods_per_day=3, is_active=True),
        3: TeacherInfo(3, "GV Nghỉ", max_periods_per_week=10, max_periods_per_day=3, is_active=False),
    }
    classes = {
        1: ClassInfo(1, "6A1", is_active=True),
        2: ClassInfo(2, "6A2", is_active=True),
        3: ClassInfo(3, "6A3", is_active=False),
    }
    subjects = {
        1: SubjectInfo(1, "Toán", is_active=True),
        2: SubjectInfo(2, "Ngữ văn", is_active=True),
    }
    periods = {
        1: PeriodInfo(1, session_id=1, index_in_session=1),
        2: PeriodInfo(2, session_id=1, index_in_session=2),
        3: PeriodInfo(3, session_id=1, index_in_session=3),
        4: PeriodInfo(4, session_id=1, index_in_session=4),
        10: PeriodInfo(10, session_id=2, index_in_session=1),
    }
    assigned = {(1, 1, 1), (2, 1, 1), (1, 2, 2), (2, 2, 2)}
    config = ConflictConfig(
        enable_rooms=True,
        require_unavailability_approval=True,
        max_consecutive_periods=2,
        active_weekdays=(2, 3, 4, 5, 6, 7),
    )
    return teachers, classes, subjects, periods, assigned, config


def test_hard_errors_teacher_class_room_unavailability_assignment_and_inactive() -> None:
    teachers, classes, subjects, periods, assigned, config = _base_fixtures()
    existing = [
        ExistingEntry(id=10, weekday=2, period_id=1, class_id=1, subject_id=1, teacher_id=1, room_id=100),
    ]
    unavail = [UnavailabilityInfo(teacher_id=2, weekday=3, period_id=1, status="approved")]

    # Trùng GV & trùng phòng
    res_teacher_room = check_timetable_conflicts(
        CandidateEntry(None, 1, weekday=2, period_id=1, class_id=2, subject_id=1, teacher_id=1, room_id=100),
        existing, teachers, classes, subjects, periods, unavail, assigned, config,
    )
    codes = {e.code for e in res_teacher_room.hard_errors}
    assert "TEACHER_CONFLICT" in codes
    assert "ROOM_CONFLICT" in codes

    # Trùng lớp
    res_class = check_timetable_conflicts(
        CandidateEntry(None, 1, weekday=2, period_id=1, class_id=1, subject_id=2, teacher_id=2, room_id=None),
        existing, teachers, classes, subjects, periods, unavail, assigned, config,
    )
    assert any(e.code == "CLASS_CONFLICT" for e in res_class.hard_errors)

    # GV báo bận
    res_unavail = check_timetable_conflicts(
        CandidateEntry(None, 1, weekday=3, period_id=1, class_id=1, subject_id=2, teacher_id=2),
        existing, teachers, classes, subjects, periods, unavail, assigned, config,
    )
    assert any(e.code == "TEACHER_UNAVAILABLE" for e in res_unavail.hard_errors)

    # Không thuộc phân công
    res_not_assigned = check_timetable_conflicts(
        CandidateEntry(None, 1, weekday=4, period_id=1, class_id=1, subject_id=2, teacher_id=1),
        existing, teachers, classes, subjects, periods, unavail, assigned, config,
    )
    assert any(e.code == "NOT_ASSIGNED" for e in res_not_assigned.hard_errors)

    # GV hoặc lớp inactive
    res_inactive = check_timetable_conflicts(
        CandidateEntry(None, 1, weekday=4, period_id=1, class_id=3, subject_id=1, teacher_id=3),
        existing, teachers, classes, subjects, periods, unavail, assigned, config,
    )
    inactive_codes = {e.code for e in res_inactive.hard_errors}
    assert "TEACHER_INACTIVE" in inactive_codes
    assert "CLASS_INACTIVE" in inactive_codes


def test_soft_warnings_day_week_consecutive_and_same_session() -> None:
    teachers, classes, subjects, periods, assigned, config = _base_fixtures()
    # GV 1 có max_periods_per_day=3, max_consecutive_periods=2, max_periods_per_week=10
    teachers[1] = TeacherInfo(1, "Nguyễn Văn A", max_periods_per_week=3, max_periods_per_day=2, is_active=True)
    existing = [
        ExistingEntry(id=1, weekday=2, period_id=1, class_id=1, subject_id=1, teacher_id=1),
        ExistingEntry(id=2, weekday=2, period_id=2, class_id=2, subject_id=1, teacher_id=1),
        ExistingEntry(id=3, weekday=3, period_id=1, class_id=1, subject_id=1, teacher_id=1),
    ]
    # Thêm tiết 3 cùng buổi sáng thứ 2 cho lớp 1 -> vượt ngày (3>2), vượt tuần (4>3), vượt liên tiếp (3>2), và lớp 1 chỉ có 2 tiết Toán trong ngày (không vượt quá 2)
    res = check_timetable_conflicts(
        CandidateEntry(None, 1, weekday=2, period_id=3, class_id=1, subject_id=1, teacher_id=1),
        existing, teachers, classes, subjects, periods, [], assigned, config,
    )
    assert not res.has_hard_errors
    warn_codes = {w.code for w in res.soft_warnings}
    assert "EXCEEDS_MAX_PERIODS_PER_DAY" in warn_codes
    assert "EXCEEDS_MAX_PERIODS_PER_WEEK" in warn_codes
    assert "EXCEEDS_MAX_CONSECUTIVE_PERIODS" in warn_codes
    assert "EXCEEDS_2_PERIODS_SAME_SUBJECT_PER_DAY" not in warn_codes


def test_exceeds_2_periods_same_subject_per_day_warning() -> None:
    teachers, classes, subjects, periods, assigned, config = _base_fixtures()
    # Lớp 1 có 2 tiết Toán buổi sáng (period 1, 2) và thêm 1 tiết Toán buổi chiều (period 10) -> tổng 3 tiết/ngày > 2 -> cảnh báo
    existing = [
        ExistingEntry(id=1, weekday=2, period_id=1, class_id=1, subject_id=1, teacher_id=1),
        ExistingEntry(id=2, weekday=2, period_id=2, class_id=1, subject_id=1, teacher_id=1),
    ]
    res = check_timetable_conflicts(
        CandidateEntry(None, 1, weekday=2, period_id=10, class_id=1, subject_id=1, teacher_id=1),
        existing, teachers, classes, subjects, periods, [], assigned, config,
    )
    assert not res.has_hard_errors
    assert any(w.code == "EXCEEDS_2_PERIODS_SAME_SUBJECT_PER_DAY" for w in res.soft_warnings)

