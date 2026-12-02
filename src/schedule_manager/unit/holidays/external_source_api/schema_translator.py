from collections.abc import Mapping, Sequence

from pydantic import TypeAdapter

from schedule_manager.unit.holidays.external_source_api.schemas import (
    NagerDateHolidayDTO,
)

_NAGER_DATE_HOLIDAYS_ADAPTER = TypeAdapter(list[NagerDateHolidayDTO])


def nager_date_holiday_from_json(
    payload: Mapping[str, object],
) -> NagerDateHolidayDTO:
    return NagerDateHolidayDTO.model_validate(payload)


def nager_date_holidays_from_json(
    payload: Sequence[Mapping[str, object]],
) -> list[NagerDateHolidayDTO]:
    return _NAGER_DATE_HOLIDAYS_ADAPTER.validate_python(payload)
