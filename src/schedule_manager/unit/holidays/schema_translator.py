from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.dialects.postgresql import Range

from schedule_manager.unit.holidays.model import Holiday
from schedule_manager.unit.holidays.schemas import HolidayInput, HolidayResponse


class HolidaySchemaTranslator:
    @staticmethod
    def to_period(holiday: HolidayInput) -> Range[datetime]:
        return Range(holiday.begin_at, holiday.end_at, bounds="[)")

    @staticmethod
    def to_model(unit_id: UUID, holiday: HolidayInput) -> Holiday:
        return Holiday(
            unit_id=unit_id,
            name=holiday.name,
            period=HolidaySchemaTranslator.to_period(holiday),
        )

    @staticmethod
    def to_response(holiday: Holiday) -> HolidayResponse:
        begin_at = holiday.period.lower
        end_at = holiday.period.upper
        if begin_at is None or end_at is None:
            raise ValueError("Persisted holiday periods must be finite.")
        return HolidayResponse(
            id=holiday.id,
            unit_id=holiday.unit_id,
            name=holiday.name,
            begin_at=begin_at.astimezone(UTC),
            end_at=end_at.astimezone(UTC),
        )
