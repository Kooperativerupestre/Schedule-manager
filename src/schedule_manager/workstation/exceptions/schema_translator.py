from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.dialects.postgresql import Range

from schedule_manager.workstation.exceptions.model import WorkstationException
from schedule_manager.workstation.exceptions.schemas import (
    WorkstationExceptionInput,
    WorkstationExceptionResponse,
)


class WorkstationExceptionSchemaTranslator:
    @staticmethod
    def to_period(
        exception: WorkstationExceptionInput,
    ) -> Range[datetime]:
        return Range(exception.begin_at, exception.end_at, bounds="[)")

    @staticmethod
    def to_model(
        workstation_id: UUID,
        exception: WorkstationExceptionInput,
    ) -> WorkstationException:
        return WorkstationException(
            workstation_id=workstation_id,
            period=WorkstationExceptionSchemaTranslator.to_period(exception),
            status=exception.status,
        )

    @staticmethod
    def to_response(
        exception: WorkstationException,
    ) -> WorkstationExceptionResponse:
        begin_at = exception.period.lower
        end_at = exception.period.upper
        if begin_at is None or end_at is None:
            raise ValueError("Persisted exception periods must be finite.")
        return WorkstationExceptionResponse(
            id=exception.id,
            workstation_id=exception.workstation_id,
            begin_at=begin_at.astimezone(UTC),
            end_at=end_at.astimezone(UTC),
            status=exception.status,
        )
