from datetime import UTC, date, datetime, time, timedelta
from enum import Enum

from pydantic import BaseModel, field_validator, model_validator

WEEKLY_RECURRENCE_ANCHOR_YEAR = 2000
WEEKLY_RECURRENCE_ANCHOR_MONTH = 1
WEEKLY_RECURRENCE_ANCHOR_ISO_WEEK = 1
WEEKLY_RECURRENCE_FIRST_WEEK_START = date.fromisocalendar(
    WEEKLY_RECURRENCE_ANCHOR_YEAR,
    WEEKLY_RECURRENCE_ANCHOR_ISO_WEEK,
    1,
)


class Weekday(str, Enum):
    MONDAY = "monday"
    TUESDAY = "tuesday"
    WEDNESDAY = "wednesday"
    THURSDAY = "thursday"
    FRIDAY = "friday"
    SATURDAY = "saturday"
    SUNDAY = "sunday"


class WeeklyTimeRange(BaseModel):
    """A timezone-neutral input interval persisted as UTC on one weekday."""

    weekday: Weekday
    start_time: time
    end_time: time

    @field_validator("start_time", "end_time")
    @classmethod
    def require_timezone_neutral_time(cls, value: time) -> time:
        if value.tzinfo is not None:
            raise ValueError("Weekly recurrence times must not include a timezone.")
        return value

    @model_validator(mode="after")
    def validate_same_day_range(self) -> WeeklyTimeRange:
        if self.end_time <= self.start_time:
            # TODO: Define how recurring ranges that cross midnight are represented.
            raise ValueError(
                "Weekly recurrence must end after it starts on the same day."
            )
        return self

    def to_utc_interval(self) -> tuple[datetime, datetime]:
        weekday_offset = tuple(Weekday).index(self.weekday)
        recurrence_date = WEEKLY_RECURRENCE_FIRST_WEEK_START + timedelta(
            days=weekday_offset
        )
        start = datetime.combine(recurrence_date, self.start_time).replace(tzinfo=UTC)
        end = datetime.combine(recurrence_date, self.end_time).replace(tzinfo=UTC)
        return start, end
