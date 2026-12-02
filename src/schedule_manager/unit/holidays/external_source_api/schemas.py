from datetime import date

from pydantic import BaseModel, ConfigDict, Field


class NagerDateHolidayDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: date
    name: str
    country_code: str = Field(alias="countryCode")
    national_holiday: bool = Field(alias="nationalHoliday")
    subdivision_codes: list[str] | None = Field(alias="subdivisionCodes")
    holiday_types: list[str] = Field(alias="holidayTypes")
