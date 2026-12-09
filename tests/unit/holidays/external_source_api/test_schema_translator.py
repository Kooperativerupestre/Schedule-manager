from datetime import UTC, date, datetime, timedelta

import pytest
from pydantic import ValidationError

from schedule_manager.unit.holidays.external_source_api import (
    NagerDateHolidayDTO,
    nager_date_holiday_from_json,
    nager_date_holiday_to_input,
    nager_date_holidays_from_json,
    nager_date_holidays_to_inputs,
)
from schedule_manager.unit.holidays.schemas import HolidayInput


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


def test_translate_provider_holiday_to_unit_local_day_interval() -> None:
    holiday = nager_date_holiday_from_json(_holiday_payload())

    translated = nager_date_holiday_to_input(
        holiday,
        "America/Sao_Paulo",
    )

    assert translated is not None
    assert translated == HolidayInput(
        name="Independence Day",
        begin_at=datetime(2026, 7, 4, 3, tzinfo=UTC),
        end_at=datetime(2026, 7, 5, 3, tzinfo=UTC),
    )


def test_translate_provider_holiday_respects_daylight_saving_transition() -> None:
    payload = {
        **_holiday_payload(),
        "date": "2026-03-08",
    }
    holiday = nager_date_holiday_from_json(payload)

    translated = nager_date_holiday_to_input(
        holiday,
        "America/New_York",
    )

    assert translated is not None
    assert translated.begin_at == datetime(2026, 3, 8, 5, tzinfo=UTC)
    assert translated.end_at == datetime(2026, 3, 9, 4, tzinfo=UTC)
    assert translated.end_at - translated.begin_at == timedelta(hours=23)


def test_translate_provider_holiday_list() -> None:
    holidays = nager_date_holidays_from_json(
        [
            _holiday_payload(),
            {
                **_holiday_payload(),
                "date": "2026-12-25",
                "nationalHoliday": False,
            },
        ]
    )

    translated = nager_date_holidays_to_inputs(
        holidays,
        "UTC",
    )

    assert len(translated) == 1
    assert translated[0].name == "Independence Day"
    assert translated[0].begin_at == datetime(2026, 7, 4, tzinfo=UTC)


def test_translate_provider_regional_holiday_as_excluded() -> None:
    holiday = nager_date_holiday_from_json(
        {**_holiday_payload(), "nationalHoliday": False}
    )

    assert nager_date_holiday_to_input(holiday, "UTC") is None


def test_translation_rejects_unknown_unit_timezone() -> None:
    holiday = nager_date_holiday_from_json(_holiday_payload())

    with pytest.raises(ValueError, match="Unknown IANA timezone"):
        nager_date_holiday_to_input(holiday, "Not/A_Timezone")


def test_translation_validates_application_holiday_name() -> None:
    payload = {**_holiday_payload(), "name": " "}
    holiday = nager_date_holiday_from_json(payload)

    with pytest.raises(ValidationError):
        nager_date_holiday_to_input(holiday, "UTC")
