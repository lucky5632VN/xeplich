from datetime import date, timedelta

MIN_WEEKDAY = 2  # Thứ 2
MAX_WEEKDAY = 8  # Chủ Nhật


def get_date_for_weekday(week_start_date: date, weekday: int) -> date:
    """Tính ngày dương lịch cụ thể từ ngày bắt đầu tuần (Thứ 2) và mã thứ (2..8).

    Quy ước:
    - week_start_date bắt buộc phải là Thứ 2 (week_start_date.weekday() == 0).
    - weekday: 2 = Thứ 2, ..., 7 = Thứ 7, 8 = Chủ Nhật.
    """
    if week_start_date.weekday() != 0:
        raise ValueError(
            f"Ngày bắt đầu tuần ({week_start_date.isoformat()}) phải là Thứ 2."
        )
    if weekday < MIN_WEEKDAY or weekday > MAX_WEEKDAY:
        raise ValueError(
            f"Mã thứ trong tuần không hợp lệ: {weekday}. Giá trị hợp lệ từ 2 (Thứ 2) đến 8 (Chủ Nhật)."
        )
    return week_start_date + timedelta(days=weekday - MIN_WEEKDAY)

