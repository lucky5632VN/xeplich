from app.scheduler.cpsat import (
    SolverAssignment,
    SolverClass,
    SolverInput,
    SolverLockedEntry,
    SolverPeriod,
    SolverRequirement,
    SolverSubject,
    SolverTeacher,
    SolverUnavailability,
    solve_timetable_cpsat,
)


def test_cpsat_solves_small_instance_without_conflicts() -> None:
    solver_input = SolverInput(
        teachers=[
            SolverTeacher(1, "GV 1", max_periods_per_week=10, max_periods_per_day=3, is_active=True),
            SolverTeacher(2, "GV 2", max_periods_per_week=10, max_periods_per_day=3, is_active=True),
        ],
        classes=[
            SolverClass(1, "6A1", default_room_id=None, is_active=True),
            SolverClass(2, "6A2", default_room_id=None, is_active=True),
        ],
        subjects=[
            SolverSubject(1, "Toán", is_heavy=True, is_active=True),
            SolverSubject(2, "Văn", is_heavy=False, is_active=True),
        ],
        periods=[
            SolverPeriod(1, session_id=1, session_order=1, index_in_session=1),
            SolverPeriod(2, session_id=1, session_order=1, index_in_session=2),
            SolverPeriod(3, session_id=2, session_order=2, index_in_session=1),
        ],
        requirements=[
            SolverRequirement(1, 1, 2),
            SolverRequirement(1, 2, 2),
            SolverRequirement(2, 1, 2),
            SolverRequirement(2, 2, 2),
        ],
        assignments=[
            SolverAssignment(1, 1, 1, None),
            SolverAssignment(2, 1, 1, None),
            SolverAssignment(1, 2, 2, None),
            SolverAssignment(2, 2, 2, None),
        ],
        teacher_subject_pairs={(1, 1), (2, 2)},
        locked_entries=[
            SolverLockedEntry(weekday=2, period_id=1, class_id=1, subject_id=1, teacher_id=1, room_id=None),
        ],
        unavailabilities=[
            SolverUnavailability(teacher_id=2, weekday=2, period_id=1),
        ],
        active_weekdays=[2, 3, 4],
        enable_rooms=False,
        max_consecutive_periods=2,
        timeout_seconds=10,
    )

    out = solve_timetable_cpsat(solver_input)
    assert out.status in ("OPTIMAL", "FEASIBLE")
    assert out.conflicts == []
    # Tổng 8 tiết yêu cầu - 1 ô đã khoá = 7 tiết được sinh mới
    assert len(out.entries) == 7

    # Không trùng giáo viên hay lớp cùng slot, không đụng ô khoá hay lịch bận
    teacher_slots = {(2, 1, 1)}
    class_slots = {(1, 2, 1)}
    for e in out.entries:
        assert (e.teacher_id, e.weekday, e.period_id) not in teacher_slots
        assert (e.class_id, e.weekday, e.period_id) not in class_slots
        assert not (e.teacher_id == 2 and e.weekday == 2 and e.period_id == 1)
        teacher_slots.add((e.teacher_id, e.weekday, e.period_id))
        class_slots.add((e.class_id, e.weekday, e.period_id))


def test_cpsat_returns_infeasible_with_clear_reason() -> None:
    solver_input = SolverInput(
        teachers=[
            SolverTeacher(1, "GV Quá Tải", max_periods_per_week=2, max_periods_per_day=2, is_active=True),
        ],
        classes=[
            SolverClass(1, "6A1", default_room_id=None, is_active=True),
        ],
        subjects=[
            SolverSubject(1, "Toán", is_heavy=True, is_active=True),
        ],
        periods=[
            SolverPeriod(1, session_id=1, session_order=1, index_in_session=1),
            SolverPeriod(2, session_id=1, session_order=1, index_in_session=2),
        ],
        requirements=[
            SolverRequirement(1, 1, 4),  # Cần 4 tiết nhưng GV chỉ có định mức 2 tiết
        ],
        assignments=[
            SolverAssignment(1, 1, 1, None),
        ],
        teacher_subject_pairs={(1, 1)},
        locked_entries=[],
        unavailabilities=[],
        active_weekdays=[2, 3],
        enable_rooms=False,
        max_consecutive_periods=2,
        timeout_seconds=5,
    )

    out = solve_timetable_cpsat(solver_input)
    assert out.status == "INFEASIBLE"
    assert out.entries == []
    assert len(out.conflicts) >= 1
    assert any("GV Quá Tải" in msg for msg in out.conflicts)

