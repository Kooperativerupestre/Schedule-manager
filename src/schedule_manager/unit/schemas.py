from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from schedule_manager.core.countries import Country
from schedule_manager.core.timezones import get_timezone


class UnitAdd(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    business_id: UUID
    timezone: str
    country_code: Country

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        get_timezone(value)
        return value


class UnitOwnerAssign(BaseModel):
    owner_id: UUID


class UnitResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    business_id: UUID
    timezone: str
    country_code: Country

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        get_timezone(value)
        return value
