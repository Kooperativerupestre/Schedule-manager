from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from schedule_manager.core.timezones import convert_utc_to_timezone


def test_converts_utc_instant_across_local_calendar_day() -> None:
    utc_datetime = datetime(2026, 1, 1, 2, tzinfo=UTC)

    local_datetime = convert_utc_to_timezone(
        utc_datetime,
        "America/Sao_Paulo",
    )

    assert local_datetime == datetime(
        2025,
        12,
        31,
        23,
        tzinfo=ZoneInfo("America/Sao_Paulo"),
    )


def test_uses_dst_rules_for_iana_timezone() -> None:
    before_dst_transition = convert_utc_to_timezone(
        datetime(2025, 3, 9, 6, 30, tzinfo=UTC),
        "America/New_York",
    )
    after_dst_transition = convert_utc_to_timezone(
        datetime(2025, 3, 9, 7, 30, tzinfo=UTC),
        "America/New_York",
    )

    assert before_dst_transition.hour == 1
    assert before_dst_transition.utcoffset() == -timedelta(hours=5)
    assert after_dst_transition.hour == 3
    assert after_dst_transition.utcoffset() == -timedelta(hours=4)


@pytest.mark.parametrize(
    ("utc_datetime", "timezone_name"),
    [
        (datetime(2026, 1, 1), "UTC"),
        (datetime(2026, 1, 1, tzinfo=UTC), "Not/A_Timezone"),
    ],
)
def test_rejects_naive_instants_and_unknown_timezones(
    utc_datetime: datetime,
    timezone_name: str,
) -> None:
    with pytest.raises(ValueError):
        convert_utc_to_timezone(utc_datetime, timezone_name)
