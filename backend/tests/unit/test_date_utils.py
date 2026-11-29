from datetime import date

import pytest

from app.utils.date_utils import get_date_for_weekday


def test_get_date_for_monday() -> None:
    monday = date(2026, 11, 23)  # Thứ 2
    assert get_date_for_weekday(monday, 2) == date(2026, 11, 23)


def test_get_date_for_saturday() -> None:
    monday = date(2026, 11, 23)  # Thứ 2
    assert get_date_for_weekday(monday, 7) == date(2026, 11, 28)


def test_get_date_for_sunday() -> None:
    monday = date(2026, 11, 23)  # Thứ 2
    assert get_date_for_weekday(monday, 8) == date(2026, 11, 29)


@pytest.mark.parametrize(
    "invalid_start",
    [
        date(2026, 11, 24),  # Thứ 3
        date(2026, 11, 28),  # Thứ 7
        date(2026, 11, 29),  # Chủ Nhật
    ],
)
def test_get_date_raises_when_start_date_not_monday(invalid_start: date) -> None:
    with pytest.raises(ValueError, match="Thứ 2"):
        get_date_for_weekday(invalid_start, 2)


@pytest.mark.parametrize("invalid_weekday", [0, 1, 9, -1])
def test_get_date_raises_for_invalid_weekday(invalid_weekday: int) -> None:
    monday = date(2026, 11, 23)
    with pytest.raises(ValueError, match="không hợp lệ"):
        get_date_for_weekday(monday, invalid_weekday)

