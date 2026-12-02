from datetime import UTC, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator, model_validator


class HolidayInput(BaseModel):
    name: str
    begin_at: datetime
    end_at: datetime

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Holiday name must not be empty.")
        return value

    @field_validator("begin_at", "end_at")
    @classmethod
    def convert_to_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Datetime values must include a UTC timezone.")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def validate_period(self) -> HolidayInput:
        if self.end_at <= self.begin_at:
            raise ValueError("Holiday end must be after its start.")
        return self


class HolidayResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    unit_id: UUID
    name: str
    begin_at: datetime
    end_at: datetime

    @field_validator("begin_at", "end_at")
    @classmethod
    def convert_response_to_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Persisted holiday datetimes must be timezone-aware.")
        return value.astimezone(UTC)
