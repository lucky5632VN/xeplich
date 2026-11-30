from app.scheduler.cpsat import (
    SolverAssignment,
    SolverBlockedSlot,
    SolverClass,
    SolverInput,
    SolverLessonGroup,
    SolverLockedEntry,
    SolverPeriod,
    SolverRequirement,
    SolverSchoolEvent,
    SolverSubject,
    SolverTeacher,
    solve_timetable_cpsat,
)


def test_morning_full_grid_mismatch_returns_infeasible():
    inp = SolverInput(
        teachers=[SolverTeacher(1, "GV01", 20, 5, True)],
        classes=[SolverClass(1, "10A1", None, True)],
        subjects=[SolverSubject(1, "Toán", True, True)],
        periods=[
            SolverPeriod(1, session_id=1, session_order=1, index_in_session=1, block_size=1),
            SolverPeriod(2, session_id=1, session_order=1, index_in_session=2, block_size=1),
        ],
        requirements=[SolverRequirement(1, 1, periods_per_week=3)],  # Grid is 2*2=4 slots != 3
        assignments=[SolverAssignment(1, 1, 1, None)],
        teacher_subject_pairs={(1, 1)},
        locked_entries=[],
        unavailabilities=[],
        active_weekdays=[2, 3],
        enable_rooms=False,
        max_consecutive_periods=3,
        morning_session_id=1,
        require_morning_full_grid=True,
    )
    out = solve_timetable_cpsat(inp)
    assert out.status == "INFEASIBLE"
    assert any("không khớp sức chứa lưới sáng" in c for c in out.conflicts)


def test_afternoon_lesson_group_blocked_event_and_session_weekdays():
    # Session 2 (afternoon) only on weekdays [2, 4], block_size=2
    inp = SolverInput(
        teachers=[
            SolverTeacher(1, "GV01", 20, 4, True),
            SolverTeacher(2, "GV02", 20, 4, True),
        ],
        classes=[
            SolverClass(1, "12A1", None, True),
            SolverClass(2, "12A2", None, True),
            SolverClass(3, "12A3", None, True),
        ],
        subjects=[
            SolverSubject(1, "Sinh", False, True),
            SolverSubject(2, "Toán", True, True),
        ],
        periods=[
            SolverPeriod(10, session_id=2, session_order=2, index_in_session=1, block_size=2),
            SolverPeriod(11, session_id=2, session_order=2, index_in_session=2, block_size=2),
        ],
        requirements=[
            SolverRequirement(1, 2, periods_per_week=1),  # 12A1 needs 1 afternoon block of Toán
        ],
        assignments=[
            SolverAssignment(1, 2, 2, None),
        ],
        teacher_subject_pairs={(1, 1), (2, 2)},
        locked_entries=[],
        unavailabilities=[],
        active_weekdays=[2, 3, 4, 5, 6, 7],
        session_weekdays={2: [2, 4]},
        blocked_slots=[SolverBlockedSlot(class_id=1, weekday=2, period_id=10)],
        school_events=[
            SolverSchoolEvent(weekday=4, period_id=11, scope="school", class_id=None, is_blocking=True)
        ],
        lesson_groups=[
            SolverLessonGroup(
                id=99,
                class_ids=(1, 2, 3),
                subject_id=1,
                teacher_id=1,
                periods_per_week=1,
                session_id=2,
            )
        ],
        enable_rooms=False,
        max_consecutive_periods=3,
    )
    out = solve_timetable_cpsat(inp)
    assert out.status in {"OPTIMAL", "FEASIBLE"}
    # Group 99 has 3 entries (12A1, 12A2, 12A3) + 1 Toán entry for 12A1 = 4 entries
    assert len(out.entries) == 4
    lg_entries = [e for e in out.entries if e.lesson_group_id == 99]
    assert len(lg_entries) == 3
    # Cannot be in (2, 10) because 12A1 is blocked, and cannot be in (4, 11) because school event!
    assert all((e.weekday, e.period_id) in {(2, 11), (4, 10)} for e in lg_entries)
    assert all(e.weekday in {2, 4} for e in out.entries)


def test_repair_mode_minimizes_changes_and_returns_diff():
    base = [
        SolverLockedEntry(weekday=2, period_id=1, class_id=1, subject_id=1, teacher_id=1, room_id=None),
        SolverLockedEntry(weekday=3, period_id=1, class_id=1, subject_id=2, teacher_id=2, room_id=None),
    ]
    inp = SolverInput(
        teachers=[
            SolverTeacher(1, "GV01", 20, 4, True),
            SolverTeacher(2, "GV02", 20, 4, True),
        ],
        classes=[SolverClass(1, "10A1", None, True)],
        subjects=[
            SolverSubject(1, "Toán", True, True),
            SolverSubject(2, "Văn", False, True),
        ],
        periods=[
            SolverPeriod(1, session_id=1, session_order=1, index_in_session=1, block_size=1),
            SolverPeriod(2, session_id=1, session_order=1, index_in_session=2, block_size=1),
        ],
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
        unavailabilities=[],
        active_weekdays=[2, 3],
        enable_rooms=False,
        max_consecutive_periods=3,
        mode="repair",
        base_entries=base,
    )
    out = solve_timetable_cpsat(inp)
    assert out.status in {"OPTIMAL", "FEASIBLE"}
    # Base entries are completely feasible, so repair mode should keep them with 0 diff!
    assert out.diff == []

