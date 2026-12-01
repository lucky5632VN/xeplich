from app.scheduler.afternoon import (
    AfternoonRequestItem,
    AfternoonSolverInput,
    solve_afternoon_requests_cpsat,
)
from app.scheduler.cpsat import (
    SolverAssignment,
    SolverClass,
    SolverInput,
    SolverLockedEntry,
    SolverPeriod,
    SolverRequirement,
    SolverSubject,
    SolverTeacher,
    solve_timetable_cpsat,
)


def test_teacher_reduction_periods_enforced_in_morning_and_afternoon():
    # GV có max=4, reduction=2 => định mức thực tế = 2 tiết.
    # Khi xếp buổi chiều 1 yêu cầu 2 tiết và 1 yêu cầu 2 tiết -> chỉ xếp được 1 yêu cầu (2 tiết)!
    out = solve_afternoon_requests_cpsat(
        AfternoonSolverInput(
            teachers=[SolverTeacher(1, "GV01", max_periods_per_week=4, max_periods_per_day=4, is_active=True, reduction_periods=2)],
            classes=[SolverClass(1, "12A1", None, True)],
            subjects=[SolverSubject(1, "Toán", True, True)],
            afternoon_periods=[SolverPeriod(6, session_id=2, session_order=2, index_in_session=1, block_size=2)],
            requests=[
                AfternoonRequestItem(id=1, class_id=1, subject_id=1, teacher_id=1, periods=2, block_size=2, kind="extra"),
                AfternoonRequestItem(id=2, class_id=1, subject_id=1, teacher_id=1, periods=2, block_size=2, kind="extra"),
            ],
            existing_entries=[],
            afternoon_weekdays=[2, 3],
        )
    )
    assert out.status in {"OPTIMAL", "FEASIBLE"}
    assert len(out.placed_request_ids) == 1
    assert len(out.unplaced_request_ids) == 1


def test_avoid_first_period_morning_soft_preference():
    # 1 lớp, 1 tiết cần xếp, có 2 tiết sáng Thứ 2 (Tiết 1 và Tiết 2).
    # GV bật avoid_first_period=True -> solver phải chọn Tiết 2 (id=2) thay vì Tiết 1 (id=1).
    out = solve_timetable_cpsat(
        SolverInput(
            teachers=[SolverTeacher(1, "GV01", 20, 4, True, avoid_first_period=True)],
            classes=[SolverClass(1, "10A1", None, True)],
            subjects=[SolverSubject(1, "Toán", True, True)],
            periods=[
                SolverPeriod(1, session_id=1, session_order=1, index_in_session=1, block_size=1),
                SolverPeriod(2, session_id=1, session_order=1, index_in_session=2, block_size=1),
            ],
            requirements=[SolverRequirement(class_id=1, subject_id=1, periods_per_week=1)],
            assignments=[SolverAssignment(class_id=1, subject_id=1, teacher_id=1, room_id=None)],
            teacher_subject_pairs={(1, 1)},
            locked_entries=[],
            unavailabilities=[],
            active_weekdays=[2],
            enable_rooms=False,
            max_consecutive_periods=4,
        )
    )
    assert out.status in {"OPTIMAL", "FEASIBLE"}
    assert len(out.entries) == 1
    assert out.entries[0].period_id == 2


def test_avoid_morning_last_and_afternoon_first_soft_preference():
    # GV dạy Tiết 5 sáng Thứ 2 (existing_entries).
    # GV bật avoid_morning_last_and_afternoon_first=True.
    # Buổi chiều có Thứ 2 và Thứ 3 (cùng Tiết 1,2) -> solver phải chọn Thứ 3!
    out = solve_afternoon_requests_cpsat(
        AfternoonSolverInput(
            teachers=[
                SolverTeacher(
                    1,
                    "GV01",
                    max_periods_per_week=20,
                    max_periods_per_day=6,
                    is_active=True,
                    avoid_morning_last_and_afternoon_first=True,
                )
            ],
            classes=[SolverClass(1, "12A1", None, True)],
            subjects=[SolverSubject(1, "Toán", True, True)],
            afternoon_periods=[SolverPeriod(6, session_id=2, session_order=2, index_in_session=1, block_size=2)],
            requests=[
                AfternoonRequestItem(id=1, class_id=1, subject_id=1, teacher_id=1, periods=2, block_size=2, kind="extra")
            ],
            existing_entries=[SolverLockedEntry(weekday=2, period_id=5, class_id=1, subject_id=1, teacher_id=1, room_id=None)],
            morning_last_period_ids={5},
            afternoon_weekdays=[2, 3],
        )
    )
    assert out.status in {"OPTIMAL", "FEASIBLE"}
    assert len(out.entries) == 1
    assert out.entries[0].weekday == 3
