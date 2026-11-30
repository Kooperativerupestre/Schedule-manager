from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.dialects.postgresql import Range as PostgresRange

from schedule_manager.core.weekly_recurrence import Weekday, WeeklyTimeRange
from schedule_manager.workstation.availability.model import WorkstationAvailability
from schedule_manager.workstation.availability.schemas import (
    WorkstationAvailabilityResponse,
)


class WorkstationAvailabilitySchemaTranslator:
    @staticmethod
    def to_period(weekly_range: WeeklyTimeRange) -> PostgresRange[datetime]:
        start, end = weekly_range.to_utc_interval()
        return PostgresRange(start, end, bounds="[)")

    @staticmethod
    def to_model(
        workstation_id: UUID,
        weekly_range: WeeklyTimeRange,
    ) -> WorkstationAvailability:
        return WorkstationAvailability(
            workstation_id=workstation_id,
            period=WorkstationAvailabilitySchemaTranslator.to_period(weekly_range),
        )

    @staticmethod
    def to_response(
        availability: WorkstationAvailability,
    ) -> WorkstationAvailabilityResponse:
        start = availability.period.lower
        end = availability.period.upper
        if start is None or end is None:
            raise ValueError(
                "Persisted weekly availability must be finite."
            )

        start = start.astimezone(UTC)
        end = end.astimezone(UTC)
        if start.date() != end.date():
            raise ValueError(
                "Persisted weekly availability must stay within one day."
            )
        return WorkstationAvailabilityResponse(
            id=availability.id,
            workstation_id=availability.workstation_id,
            weekday=tuple(Weekday)[start.weekday()],
            start_time=start.timetz().replace(tzinfo=None),
            end_time=end.timetz().replace(tzinfo=None),
        )
