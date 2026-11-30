from app.scheduler.cpsat import (
    SolverAssignment,
    SolverClass,
    SolverInput,
    SolverPeriod,
    SolverRequirement,
    SolverSubject,
    SolverTeacher,
    SolverUnavailability,
    solve_timetable_cpsat,
)


def _morning_periods(count: int = 5) -> list[SolverPeriod]:
    return [
        SolverPeriod(id=p, session_id=1, session_order=1, index_in_session=p, block_size=1)
        for p in range(1, count + 1)
    ]


def test_t6_exact_periods_satisfied_and_no_teacher_or_class_duplicates():
    # 2 classes, 2 days x 2 periods = 4 slots each
    inp = SolverInput(
        teachers=[
            SolverTeacher(1, "GV01", 10, 4, True),
            SolverTeacher(2, "GV02", 10, 4, True),
        ],
        classes=[
            SolverClass(1, "10A1", None, True),
            SolverClass(2, "10A2", None, True),
        ],
        subjects=[
            SolverSubject(1, "Toán học", True, True),
            SolverSubject(2, "Văn học", False, True),
        ],
        periods=_morning_periods(2),
        requirements=[
            SolverRequirement(1, 1, 2),
            SolverRequirement(1, 2, 2),
            SolverRequirement(2, 1, 2),
            SolverRequirement(2, 2, 2),
        ],
        assignments=[
            SolverAssignment(1, 1, 1, None),
            SolverAssignment(1, 2, 2, None),
            SolverAssignment(2, 1, 1, None),
            SolverAssignment(2, 2, 2, None),
        ],
        teacher_subject_pairs={(1, 1), (2, 2)},
        locked_entries=[],
        unavailabilities=[],
        active_weekdays=[2, 3],
        enable_rooms=False,
        max_consecutive_periods=3,
        morning_session_id=1,
        require_morning_full_grid=True,
    )
    out = solve_timetable_cpsat(inp)
    assert out.status in {"OPTIMAL", "FEASIBLE"}
    assert len(out.entries) == 8

    # No duplicate (teacher, weekday, period)
    t_slots = [(e.teacher_id, e.weekday, e.period_id) for e in out.entries]
    assert len(t_slots) == len(set(t_slots))

    # No duplicate (class, weekday, period)
    c_slots = [(e.class_id, e.weekday, e.period_id) for e in out.entries]
    assert len(c_slots) == len(set(c_slots))

    # Exact periods_per_week
    assert sum(1 for e in out.entries if e.class_id == 1 and e.subject_id == 1) == 2
    assert sum(1 for e in out.entries if e.class_id == 1 and e.subject_id == 2) == 2


def test_t6_unavailability_is_respected():
    inp = SolverInput(
        teachers=[
            SolverTeacher(1, "GV01", 10, 4, True),
            SolverTeacher(2, "GV02", 10, 4, True),
        ],
        classes=[SolverClass(1, "10A1", None, True)],
        subjects=[
            SolverSubject(1, "Toán học", True, True),
            SolverSubject(2, "Văn học", False, True),
        ],
        periods=_morning_periods(2),
        requirements=[
            SolverRequirement(1, 1, 1),
            SolverRequirement(1, 2, 1),
        ],
        assignments=[
            SolverAssignment(1, 1, 1, None),
            SolverAssignment(1, 2, 2, None),
        ],
        teacher_subject_pairs={(1, 1), (2, 2)},
        locked_entries=[],
        unavailabilities=[SolverUnavailability(teacher_id=1, weekday=2, period_id=1)],
        active_weekdays=[2],
        enable_rooms=False,
        max_consecutive_periods=3,
        morning_session_id=1,
        require_morning_full_grid=True,
    )
    out = solve_timetable_cpsat(inp)
    assert out.status in {"OPTIMAL", "FEASIBLE"}
    t1_entry = next(e for e in out.entries if e.teacher_id == 1)
    assert (t1_entry.weekday, t1_entry.period_id) == (2, 2)


def test_t6_class_total_not_30_reports_error_before_solving():
    # Grid capacity is 6 days x 5 periods = 30, requirement is 29 -> must report error before solving
    inp = SolverInput(
        teachers=[SolverTeacher(1, "GV01", 30, 5, True)],
        classes=[SolverClass(1, "10A1", None, True)],
        subjects=[SolverSubject(1, "Toán học", True, True)],
        periods=_morning_periods(5),
        requirements=[SolverRequirement(1, 1, 29)],
        assignments=[SolverAssignment(1, 1, 1, None)],
        teacher_subject_pairs={(1, 1)},
        locked_entries=[],
        unavailabilities=[],
        active_weekdays=[2, 3, 4, 5, 6, 7],
        enable_rooms=False,
        max_consecutive_periods=3,
        morning_session_id=1,
        require_morning_full_grid=True,
    )
    out = solve_timetable_cpsat(inp)
    assert out.status == "INFEASIBLE"
    assert any("không khớp sức chứa lưới sáng" in c for c in out.conflicts)


def test_t6_infeasible_teacher_overload_reports_clear_reason():
    inp = SolverInput(
        teachers=[SolverTeacher(1, "GV01", 1, 1, True)],
        classes=[SolverClass(1, "10A1", None, True)],
        subjects=[SolverSubject(1, "Toán học", True, True)],
        periods=_morning_periods(2),
        requirements=[SolverRequirement(1, 1, 2)],
        assignments=[SolverAssignment(1, 1, 1, None)],
        teacher_subject_pairs={(1, 1)},
        locked_entries=[],
        unavailabilities=[],
        active_weekdays=[2],
        enable_rooms=False,
        max_consecutive_periods=3,
        morning_session_id=1,
        require_morning_full_grid=True,
    )
    out = solve_timetable_cpsat(inp)
    assert out.status == "INFEASIBLE"
    assert any("vượt định mức" in c or "vượt giới hạn" in c for c in out.conflicts)

