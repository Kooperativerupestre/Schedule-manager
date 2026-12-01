from datetime import UTC, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from schedule_manager.workstation.exceptions.model import (
    WorkstationExceptionStatus,
)


class WorkstationExceptionInput(BaseModel):
    begin_at: datetime
    end_at: datetime
    status: WorkstationExceptionStatus

    @field_validator("begin_at", "end_at")
    @classmethod
    def convert_to_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Datetime values must include a UTC timezone.")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def validate_period(self) -> WorkstationExceptionInput:
        if self.end_at <= self.begin_at:
            raise ValueError("Exception end must be after its start.")
        return self


class WorkstationExceptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workstation_id: UUID
    begin_at: datetime
    end_at: datetime
    status: WorkstationExceptionStatus

    @field_validator("begin_at", "end_at")
    @classmethod
    def convert_response_to_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Persisted exception datetimes must be timezone-aware.")
        return value.astimezone(UTC)
