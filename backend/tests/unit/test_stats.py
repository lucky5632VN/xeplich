from datetime import date

from app.services.stats import StatEntryItem, compute_teacher_stats


def test_compute_teacher_stats_to_date_and_remaining_in_week() -> None:
    today = date(2026, 11, 25)  # Thứ 4 của tuần 2
    items = [
        # Tuần 1 (đã qua): 2 tiết sáng Thứ 2 -> tính là 1 buổi, 2 tiết
        StatEntryItem(school_week_id=1, entry_date=date(2026, 11, 16), session_id=1),
        StatEntryItem(school_week_id=1, entry_date=date(2026, 11, 16), session_id=1),
        # Tuần 2 (hiện tại):
        # - Thứ 2 (23/11 <= today): 1 tiết sáng + 1 tiết chiều -> 2 buổi, 2 tiết
        StatEntryItem(school_week_id=2, entry_date=date(2026, 11, 23), session_id=1),
        StatEntryItem(school_week_id=2, entry_date=date(2026, 11, 23), session_id=2),
        # - Thứ 4 (25/11 == today): 1 tiết sáng -> tính đến hết hôm nay -> 1 buổi, 1 tiết
        StatEntryItem(school_week_id=2, entry_date=date(2026, 11, 25), session_id=1),
        # - Thứ 6 (27/11 > today): 2 tiết -> tính vào remaining_periods_current_week
        StatEntryItem(school_week_id=2, entry_date=date(2026, 11, 27), session_id=1),
        StatEntryItem(school_week_id=2, entry_date=date(2026, 11, 27), session_id=2),
        # Tuần 3 (tương lai > today): không tính vào đã dạy và không tính vào tuần hiện tại
        StatEntryItem(school_week_id=3, entry_date=date(2026, 12, 1), session_id=1),
    ]

    summary = compute_teacher_stats(items, today=today, current_week_id=2)
    assert summary.taught_periods_to_date == 5
    assert summary.taught_sessions_to_date == 4
    assert summary.remaining_periods_current_week == 2
    assert summary.current_week_id == 2


def test_compute_teacher_stats_lesson_group_counts_once_and_block_size_2() -> None:
    today = date(2026, 11, 25)
    # Một buổi nhóm liên lớp gồm 3 lớp (cùng lesson_group_id=99) ở khối 2 tiết (block_size=2)
    items = [
        StatEntryItem(school_week_id=1, entry_date=date(2026, 11, 23), session_id=2, period_id=10, block_size=2, lesson_group_id=99),
        StatEntryItem(school_week_id=1, entry_date=date(2026, 11, 23), session_id=2, period_id=10, block_size=2, lesson_group_id=99),
        StatEntryItem(school_week_id=1, entry_date=date(2026, 11, 23), session_id=2, period_id=10, block_size=2, lesson_group_id=99),
    ]
    summary_with_block = compute_teacher_stats(items, today=today, current_week_id=1, count_block_size=True)
    assert summary_with_block.taught_sessions_to_date == 1
    assert summary_with_block.taught_periods_to_date == 2

    summary_without_block = compute_teacher_stats(items, today=today, current_week_id=1, count_block_size=False)
    assert summary_without_block.taught_periods_to_date == 1

