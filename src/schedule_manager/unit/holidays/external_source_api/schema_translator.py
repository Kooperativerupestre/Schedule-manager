from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, time, timedelta

from pydantic import TypeAdapter

from schedule_manager.core.timezones import get_timezone
from schedule_manager.unit.holidays.external_source_api.schemas import (
    NagerDateHolidayDTO,
)
from schedule_manager.unit.holidays.schemas import HolidayInput

_NAGER_DATE_HOLIDAYS_ADAPTER = TypeAdapter(list[NagerDateHolidayDTO])


def nager_date_holiday_from_json(
    payload: Mapping[str, object],
) -> NagerDateHolidayDTO:
    return NagerDateHolidayDTO.model_validate(payload)


def nager_date_holidays_from_json(
    payload: Sequence[Mapping[str, object]],
) -> list[NagerDateHolidayDTO]:
    return _NAGER_DATE_HOLIDAYS_ADAPTER.validate_python(payload)


def nager_date_holiday_to_input(
    holiday: NagerDateHolidayDTO,
    unit_timezone: str,
) -> HolidayInput | None:
    if not holiday.national_holiday:
        return None

    timezone = get_timezone(unit_timezone)
    begin_at = datetime.combine(holiday.date, time.min, tzinfo=timezone)
    end_at = datetime.combine(
        holiday.date + timedelta(days=1),
        time.min,
        tzinfo=timezone,
    )
    return HolidayInput(
        name=holiday.name,
        begin_at=begin_at.astimezone(UTC),
        end_at=end_at.astimezone(UTC),
    )


def nager_date_holidays_to_inputs(
    holidays: Sequence[NagerDateHolidayDTO],
    unit_timezone: str,
) -> list[HolidayInput]:
    translated_holidays = []
    for holiday in holidays:
        translated = nager_date_holiday_to_input(holiday, unit_timezone)
        if translated is not None:
            translated_holidays.append(translated)
    return translated_holidays
