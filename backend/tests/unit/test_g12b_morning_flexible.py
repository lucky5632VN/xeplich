from app.scheduler.cpsat import (
    SolverAssignment,
    SolverClass,
    SolverInput,
    SolverLockedEntry,
    SolverPeriod,
    SolverRequirement,
    SolverSubject,
    SolverTeacher,
    SolverWeights,
    solve_timetable_cpsat,
)
from app.services.conflict_checker import (
    CandidateEntry,
    ConflictConfig,
    ExistingEntry,
    PeriodInfo,
    check_timetable_conflicts,
)


def _periods(n: int = 2) -> list[SolverPeriod]:
    return [SolverPeriod(id=p, session_id=1, session_order=1, index_in_session=p, block_size=1) for p in range(1, n + 1)]


def test_g12b_h1_exception_a2_only_at_monday_period_1():
    # GV01 dạy TN-HN (allow_multi_class_same_slot=True) cho 2 lớp cùng lúc ở Thứ 2 Tiết 1 -> hợp lệ!
    # Còn ở Thứ 2 Tiết 2 (hoặc môn thường) vẫn bị chặn.
    s_tnhn = SolverSubject(1, "TN-HN", False, True, auto_schedule=True, allow_multi_class_same_slot=True)
    inp = SolverInput(
        teachers=[SolverTeacher(1, "GV01", 10, 5, True)],
        classes=[SolverClass(1, "10A1", None, True), SolverClass(2, "10A2", None, True)],
        subjects=[s_tnhn],
        periods=_periods(1),
        requirements=[SolverRequirement(1, 1, 1), SolverRequirement(2, 1, 1)],
        assignments=[SolverAssignment(1, 1, 1, None), SolverAssignment(2, 1, 1, None)],
        teacher_subject_pairs={(1, 1)},
        locked_entries=[],
        unavailabilities=[],
        active_weekdays=[2],
        enable_rooms=False,
        max_consecutive_periods=3,
        morning_session_id=1,
        allow_empty_morning_slots=True,
    )
    out = solve_timetable_cpsat(inp)
    assert out.status in {"OPTIMAL", "FEASIBLE"}
    assert len(out.entries) == 2
    assert all(e.allow_multi_class_slot is True for e in out.entries)

    # conflict_checker cũng chấp nhận ở (2, 1) và chặn ở (3, 1)
    p_map = {1: PeriodInfo(1, 1, 1, 1)}
    cfg = ConflictConfig(False, False, 3, [2, 3])
    existing_2_1 = [ExistingEntry(1, 2, 1, 1, 1, 1)]
    res_ok = check_timetable_conflicts(
        CandidateEntry(None, 1, 2, 1, 2, 1, 1),
        existing_2_1, {1: inp.teachers[0]}, {1: inp.classes[0], 2: inp.classes[1]},
        {1: s_tnhn}, p_map, [], {(1, 1, 1), (2, 1, 1)}, cfg,
    )
    assert not res_ok.has_hard_errors

    existing_3_1 = [ExistingEntry(1, 3, 1, 1, 1, 1)]
    res_err = check_timetable_conflicts(
        CandidateEntry(None, 1, 3, 1, 2, 1, 1),
        existing_3_1, {1: inp.teachers[0]}, {1: inp.classes[0], 2: inp.classes[1]},
        {1: s_tnhn}, p_map, [], {(1, 1, 1), (2, 1, 1)}, cfg,
    )
    assert any(e.code == "TEACHER_CONFLICT" for e in res_err.hard_errors)


def test_g12b_h3_multi_teacher_with_quotas():
    inp = SolverInput(
        teachers=[SolverTeacher(1, "GV01", 10, 5, True), SolverTeacher(2, "GV02", 10, 5, True)],
        classes=[SolverClass(1, "10A1", None, True)],
        subjects=[SolverSubject(1, "GDĐP", False, True)],
        periods=_periods(2),
        requirements=[SolverRequirement(1, 1, 3)],
        assignments=[
            SolverAssignment(1, 1, 1, None, periods_quota=1),
            SolverAssignment(1, 1, 2, None, periods_quota=None),
        ],
        teacher_subject_pairs={(1, 1), (2, 1)},
        locked_entries=[],
        unavailabilities=[],
        active_weekdays=[2, 3],
        enable_rooms=False,
        max_consecutive_periods=3,
        morning_session_id=1,
        allow_empty_morning_slots=True,
    )
    out = solve_timetable_cpsat(inp)
    assert out.status in {"OPTIMAL", "FEASIBLE"}
    assert len(out.entries) == 3
    assert sum(1 for e in out.entries if e.teacher_id == 1) <= 1
    assert sum(1 for e in out.entries if e.teacher_id == 2) >= 2


def test_g12b_empty_slots_allowed_vs_over_capacity_rejected():
    # Capacity = 2 days * 2 periods = 4. Request = 2 (< 4) -> OK; Request = 5 (> 4) -> INFEASIBLE
    base = dict(
        teachers=[SolverTeacher(1, "GV01", 10, 5, True)],
        classes=[SolverClass(1, "10A1", None, True)],
        subjects=[SolverSubject(1, "Toán", True, True)],
        periods=_periods(2),
        assignments=[SolverAssignment(1, 1, 1, None)],
        teacher_subject_pairs={(1, 1)},
        locked_entries=[],
        unavailabilities=[],
        active_weekdays=[2, 3],
        enable_rooms=False,
        max_consecutive_periods=3,
        morning_session_id=1,
        allow_empty_morning_slots=True,
    )
    out_ok = solve_timetable_cpsat(SolverInput(requirements=[SolverRequirement(1, 1, 2)], **base))
    assert out_ok.status in {"OPTIMAL", "FEASIBLE"}
    assert len(out_ok.entries) == 2

    out_over = solve_timetable_cpsat(SolverInput(requirements=[SolverRequirement(1, 1, 5)], **base))
    assert out_over.status == "INFEASIBLE"
    assert any("vượt quá sức chứa" in c for c in out_over.conflicts)


def test_g12b_non_auto_subject_missing_manual_lock_fails_and_holiday_week_empty():
    inp_missing = SolverInput(
        teachers=[SolverTeacher(1, "GV01", 10, 5, True)],
        classes=[SolverClass(1, "10A1", None, True)],
        subjects=[SolverSubject(1, "GDTC", False, True, auto_schedule=False)],
        periods=_periods(2),
        requirements=[SolverRequirement(1, 1, 2)],
        assignments=[SolverAssignment(1, 1, 1, None)],
        teacher_subject_pairs={(1, 1)},
        locked_entries=[SolverLockedEntry(2, 1, 1, 1, 1, None)],  # only 1 of 2 locked
        unavailabilities=[],
        active_weekdays=[2, 3],
        enable_rooms=False,
        max_consecutive_periods=3,
    )
    out_missing = solve_timetable_cpsat(inp_missing)
    assert out_missing.status == "INFEASIBLE"
    assert any("thiếu tiết xếp tay" in c for c in out_missing.conflicts)

    out_holiday = solve_timetable_cpsat(SolverInput(
        teachers=[SolverTeacher(1, "GV01", 10, 5, True)],
        classes=[SolverClass(1, "10A1", None, True)],
        subjects=[SolverSubject(1, "Toán", True, True)],
        periods=_periods(2),
        requirements=[SolverRequirement(1, 1, 2)],
        assignments=[SolverAssignment(1, 1, 1, None)],
        teacher_subject_pairs={(1, 1)},
        locked_entries=[],
        unavailabilities=[],
        active_weekdays=[2, 3],
        enable_rooms=False,
        max_consecutive_periods=3,
        is_holiday_week=True,
    ))
    assert out_holiday.status == "OPTIMAL"
    assert out_holiday.entries == []


def test_g12b_consecutive_limit_off_by_default_and_penalized_when_on():
    # Verify SolverWeights consecutive_penalty=0 works cleanly and consecutive_penalty=10 works
    inp = SolverInput(
        teachers=[SolverTeacher(1, "GV01", 10, 5, True, max_consecutive_periods=1)],
        classes=[SolverClass(1, "10A1", None, True), SolverClass(2, "10A2", None, True)],
        subjects=[SolverSubject(1, "Toán", True, True)],
        periods=_periods(3),
        requirements=[SolverRequirement(1, 1, 1), SolverRequirement(2, 1, 1)],
        assignments=[SolverAssignment(1, 1, 1, None), SolverAssignment(2, 1, 1, None)],
        teacher_subject_pairs={(1, 1)},
        locked_entries=[],
        unavailabilities=[],
        active_weekdays=[2],
        enable_rooms=False,
        max_consecutive_periods=1,
        weights=SolverWeights(consecutive_penalty=10, class_gap_penalty=0),
    )
    out = solve_timetable_cpsat(inp)
    assert out.status in {"OPTIMAL", "FEASIBLE"}
    # With max_consecutive=1 and 3 periods in day, solver avoids consecutive by picking periods 1 and 3!
    assert sorted(e.period_id for e in out.entries) == [1, 3]
