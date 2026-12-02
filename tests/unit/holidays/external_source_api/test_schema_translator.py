from datetime import date

import pytest
from pydantic import ValidationError

from schedule_manager.unit.holidays.external_source_api import (
    NagerDateHolidayDTO,
    nager_date_holiday_from_json,
    nager_date_holidays_from_json,
)


def _holiday_payload() -> dict[str, object]:
    return {
        "date": "2026-07-04",
        "name": "Independence Day",
        "countryCode": "US",
        "nationalHoliday": True,
        "subdivisionCodes": ["US-CA"],
        "holidayTypes": ["Public", "Bank"],
    }


def test_convert_single_holiday_json_to_dto() -> None:
    holiday = nager_date_holiday_from_json(_holiday_payload())

    assert holiday == NagerDateHolidayDTO(
        date=date(2026, 7, 4),
        name="Independence Day",
        countryCode="US",
        nationalHoliday=True,
        subdivisionCodes=["US-CA"],
        holidayTypes=["Public", "Bank"],
    )


def test_convert_holiday_list_json_and_preserve_null_subdivisions() -> None:
    payload = [
        _holiday_payload(),
        {
            "date": "2026-12-25",
            "name": "Christmas Day",
            "countryCode": "US",
            "nationalHoliday": True,
            "subdivisionCodes": None,
            "holidayTypes": ["Public"],
        },
    ]

    holidays = nager_date_holidays_from_json(payload)

    assert [holiday.date for holiday in holidays] == [
        date(2026, 7, 4),
        date(2026, 12, 25),
    ]
    assert holidays[1].subdivision_codes is None


def test_reject_unknown_provider_fields_instead_of_dropping_them() -> None:
    payload = {**_holiday_payload(), "providerAddedField": "new"}

    with pytest.raises(ValidationError):
        nager_date_holiday_from_json(payload)
