from datetime import UTC, datetime
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from schedule_manager.workstation.appointments.model import AppointmentStatus
from schedule_manager.workstation.appointments.results import (
    AppointmentCreateResult,
)


class AppointmentTimeRange(BaseModel):
    begin_at: datetime
    end_at: datetime

    @field_validator("begin_at", "end_at")
    @classmethod
    def convert_to_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Datetime values must include a UTC timezone.")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def validate_period(self) -> AppointmentTimeRange:
        if self.end_at <= self.begin_at:
            raise ValueError("Appointment end must be after its start.")
        return self


class AppointmentAdd(AppointmentTimeRange):
    workstation_id: UUID
    worker_id: UUID
    maker_id: UUID


class AppointmentCreateRequest(AppointmentTimeRange):
    worker_id: UUID


class AppointmentCreateResponse(BaseModel):
    result: AppointmentCreateResult


class AppointmentAvailabilityResponse(BaseModel):
    can_schedule: bool


class AppointmentActionResult(str, Enum):
    CANCELLED = "Appointment cancelled successfully."
    COMPLETED = "Appointment completed successfully."
    NOT_FOUND = "Appointment not found."
    ALREADY_CANCELLED = "Appointment was already cancelled."
    ALREADY_COMPLETED = "Appointment was already completed."
    FORBIDDEN = "You are not allowed to perform this appointment action."


class AppointmentActionResponse(BaseModel):
    result: AppointmentActionResult


class AppointmentResponse(AppointmentTimeRange):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workstation_id: UUID
    worker_id: UUID | None
    maker_id: UUID
    made_at: datetime
    status: AppointmentStatus

    @field_validator("made_at")
    @classmethod
    def convert_made_at_to_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Datetime values must include a UTC timezone.")
        return value.astimezone(UTC)
