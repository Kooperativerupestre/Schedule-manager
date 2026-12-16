from datetime import UTC, datetime, time

import pytest
from pydantic import ValidationError

from schedule_manager.core.weekly_recurrence import Weekday, WeeklyTimeRange


def test_weekly_recurrence_uses_first_iso_week_of_2000_without_timezone() -> None:
    weekly_range = WeeklyTimeRange(
        weekday=Weekday.MONDAY,
        start_time=time(9),
        end_time=time(17),
    )

    start, end = weekly_range.to_anchored_interval()

    assert start == datetime(2000, 1, 3, 9)
    assert end == datetime(2000, 1, 3, 17)


def test_weekly_recurrence_rejects_timezone_and_overnight_times() -> None:
    with pytest.raises(ValidationError):
        WeeklyTimeRange(
            weekday=Weekday.MONDAY,
            start_time=time(9, tzinfo=UTC),
            end_time=time(17),
        )

    with pytest.raises(ValidationError):
        WeeklyTimeRange(
            weekday=Weekday.MONDAY,
            start_time=time(22),
            end_time=time(2),
        )
