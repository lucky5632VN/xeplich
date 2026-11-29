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

