from app.scheduler.afternoon import (
    AfternoonRequestItem,
    AfternoonSolverInput,
    solve_afternoon_requests_cpsat,
)
from app.scheduler.cpsat import (
    SolverClass,
    SolverLockedEntry,
    SolverPeriod,
    SolverSubject,
    SolverTeacher,
)


def test_g12d_afternoon_block_2_and_bu_plus_them_and_morning_day_limit():
    # GV01 đã dạy 3 tiết buổi sáng Thứ 2 (max_periods_per_day=4) -> không thể xếp 2 tiết buổi chiều vào Thứ 2,
    # phải tự động chọn Thứ 4 hoặc Thứ 6!
    # Lớp 10A1 có 2 yêu cầu riêng: "bù 2" (id=1) và "thêm 2" (id=2).
    inp = AfternoonSolverInput(
        teachers=[SolverTeacher(1, "GV01", 20, 4, True)],
        classes=[SolverClass(1, "10A1", None, True)],
        subjects=[SolverSubject(1, "Toán", True, True)],
        afternoon_periods=[
            SolverPeriod(10, session_id=2, session_order=2, index_in_session=1, block_size=2),
            SolverPeriod(11, session_id=2, session_order=2, index_in_session=2, block_size=2),
        ],
        requests=[
            AfternoonRequestItem(id=1, class_id=1, subject_id=1, teacher_id=1, periods=2, block_size=2, kind="makeup"),
            AfternoonRequestItem(id=2, class_id=1, subject_id=1, teacher_id=1, periods=2, block_size=2, kind="extra"),
        ],
        existing_entries=[
            SolverLockedEntry(2, 1, 1, 1, 1, None),
            SolverLockedEntry(2, 2, 1, 1, 1, None),
            SolverLockedEntry(2, 3, 1, 1, 1, None),
        ],
        existing_period_block_sizes={1: 1, 2: 1, 3: 1, 10: 2, 11: 2},
        afternoon_weekdays=[2, 4, 6],
    )
    out = solve_afternoon_requests_cpsat(inp)
    assert out.status in {"OPTIMAL", "FEASIBLE"}
    assert out.placed_request_ids == [1, 2]
    assert out.unplaced_request_ids == []
    assert len(out.entries) == 2
    assert all(e.weekday != 2 for e in out.entries)


def test_g12d_afternoon_consecutive_1_period_blocks_and_unplaced_reporting():
    # Buổi chiều có 2 tiết đơn (block_size=1) ở Thứ 2 -> chỉ đặt được 1 yêu cầu block_size=2, yêu cầu thứ 2 vào unplaced!
    inp = AfternoonSolverInput(
        teachers=[SolverTeacher(1, "GV01", 20, 4, True)],
        classes=[SolverClass(1, "10A1", None, True)],
        subjects=[SolverSubject(1, "Toán", True, True)],
        afternoon_periods=[
            SolverPeriod(10, session_id=2, session_order=2, index_in_session=1, block_size=1),
            SolverPeriod(11, session_id=2, session_order=2, index_in_session=2, block_size=1),
        ],
        requests=[
            AfternoonRequestItem(id=1, class_id=1, subject_id=1, teacher_id=1, periods=2, block_size=2, kind="makeup"),
            AfternoonRequestItem(id=2, class_id=1, subject_id=1, teacher_id=1, periods=2, block_size=2, kind="extra"),
        ],
        existing_entries=[],
        afternoon_weekdays=[2],
    )
    out = solve_afternoon_requests_cpsat(inp)
    assert out.status in {"OPTIMAL", "FEASIBLE"}
    assert len(out.placed_request_ids) == 1
    assert len(out.unplaced_request_ids) == 1
    assert sorted(e.period_id for e in out.entries) == [10, 11]


def test_afternoon_reports_max_requests_per_class():
    # Lớp 1 có 3 yêu cầu, lớp 2 có 1 yêu cầu -> max_requests_per_class == 3
    inp = AfternoonSolverInput(
        teachers=[SolverTeacher(1, "GV01", 30, 6, True)],
        classes=[SolverClass(1, "10A1", None, True), SolverClass(2, "10A2", None, True)],
        subjects=[SolverSubject(1, "Toán", True, True)],
        afternoon_periods=[
            SolverPeriod(10, session_id=2, session_order=2, index_in_session=1, block_size=1),
            SolverPeriod(11, session_id=2, session_order=2, index_in_session=2, block_size=1),
        ],
        requests=[
            AfternoonRequestItem(id=1, class_id=1, subject_id=1, teacher_id=1, periods=2, block_size=2, kind="makeup"),
            AfternoonRequestItem(id=2, class_id=1, subject_id=1, teacher_id=1, periods=2, block_size=2, kind="extra"),
            AfternoonRequestItem(id=3, class_id=1, subject_id=1, teacher_id=1, periods=2, block_size=2, kind="review"),
            AfternoonRequestItem(id=4, class_id=2, subject_id=1, teacher_id=1, periods=2, block_size=2, kind="extra"),
        ],
        existing_entries=[],
        afternoon_weekdays=[2, 3, 4, 5],
    )
    out = solve_afternoon_requests_cpsat(inp)
    assert out.status in {"OPTIMAL", "FEASIBLE"}
    assert out.max_requests_per_class == 3
    assert len(out.placed_request_ids) == 4


def test_afternoon_over_capacity_returns_unplaced_with_clear_reason():
    # Lớp 10A1 có 3 yêu cầu x 2 tiết = 6 tiết chiều, nhưng buổi chiều chỉ có 2 ngày x 2 tiết = 4 ô khả dụng
    inp = AfternoonSolverInput(
        teachers=[SolverTeacher(1, "GV01", 30, 6, True)],
        classes=[SolverClass(1, "10A1", None, True)],
        subjects=[SolverSubject(1, "Toán", True, True)],
        afternoon_periods=[
            SolverPeriod(10, session_id=2, session_order=2, index_in_session=1, block_size=1),
            SolverPeriod(11, session_id=2, session_order=2, index_in_session=2, block_size=1),
        ],
        requests=[
            AfternoonRequestItem(id=1, class_id=1, subject_id=1, teacher_id=1, periods=2, block_size=2, kind="makeup"),
            AfternoonRequestItem(id=2, class_id=1, subject_id=1, teacher_id=1, periods=2, block_size=2, kind="extra"),
            AfternoonRequestItem(id=3, class_id=1, subject_id=1, teacher_id=1, periods=2, block_size=2, kind="review"),
        ],
        existing_entries=[],
        afternoon_weekdays=[2, 3],
    )
    out = solve_afternoon_requests_cpsat(inp)
    assert out.status in {"OPTIMAL", "FEASIBLE"}
    assert len(out.placed_request_ids) == 2
    assert len(out.unplaced_request_ids) == 1
    assert out.max_requests_per_class == 3
    assert any("vượt sức chứa" in c.lower() for c in out.conflicts)


def test_afternoon_p34_only_allowed_for_makeup_and_enabled_classes():
    # Chỉ có 1 ngày Thứ 2 với 2 kíp: Tiết 1,2 (id=10) và Tiết 3,4 (id=11)
    # - Lớp 1 (không bật p34) có 2 yêu cầu makeup -> chỉ xếp được 1 cái vào Tiết 1,2; cái thứ 2 unplaced.
    # - Lớp 2 (có bật p34) có 1 normal + 1 makeup -> không được xếp Tiết 3,4 vì Tiết 1,2 không phải makeup (chỉ đặt 1).
    # - Lớp 3 (có bật p34) có 2 makeup -> đặt được cả Tiết 1,2 và Tiết 3,4!
    inp = AfternoonSolverInput(
        teachers=[
            SolverTeacher(1, "GV01", 30, 8, True),
            SolverTeacher(2, "GV02", 30, 8, True),
            SolverTeacher(3, "GV03", 30, 8, True),
        ],
        classes=[
            SolverClass(1, "10A1", None, True),
            SolverClass(2, "10B4", None, True),
            SolverClass(3, "10B5", None, True),
        ],
        subjects=[SolverSubject(1, "Toán", True, True)],
        afternoon_periods=[
            SolverPeriod(10, session_id=2, session_order=2, index_in_session=1, block_size=2),
            SolverPeriod(11, session_id=2, session_order=2, index_in_session=2, block_size=2),
        ],
        requests=[
            AfternoonRequestItem(id=1, class_id=1, subject_id=1, teacher_id=1, periods=2, block_size=2, kind="makeup"),
            AfternoonRequestItem(id=2, class_id=1, subject_id=1, teacher_id=1, periods=2, block_size=2, kind="makeup"),
            AfternoonRequestItem(id=3, class_id=2, subject_id=1, teacher_id=2, periods=2, block_size=2, kind="normal"),
            AfternoonRequestItem(id=4, class_id=2, subject_id=1, teacher_id=2, periods=2, block_size=2, kind="makeup"),
            AfternoonRequestItem(id=5, class_id=3, subject_id=1, teacher_id=3, periods=2, block_size=2, kind="makeup"),
            AfternoonRequestItem(id=6, class_id=3, subject_id=1, teacher_id=3, periods=2, block_size=2, kind="makeup"),
        ],
        existing_entries=[],
        afternoon_weekdays=[2],
        allow_p34_class_ids={2, 3},
    )
    out = solve_afternoon_requests_cpsat(inp)
    assert out.status in {"OPTIMAL", "FEASIBLE"}
    # Lớp 1: 1 unplaced; Lớp 2: 1 unplaced (không ghép normal + makeup lên P34); Lớp 3: đặt đủ cả 2 kíp P12 + P34
    assert len(out.unplaced_request_ids) == 2
    c2_entries = sorted((e.period_id for e in out.entries if e.class_id == 2))
    assert c2_entries == [10]
    c3_entries = sorted((e.period_id for e in out.entries if e.class_id == 3))
    assert c3_entries == [10, 11]
