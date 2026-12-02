from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def get_timezone(timezone_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(timezone_name)
    except (ValueError, ZoneInfoNotFoundError) as error:
        raise ValueError(f"Unknown IANA timezone: {timezone_name}") from error


def convert_utc_to_timezone(
    utc_datetime: datetime,
    timezone_name: str,
) -> datetime:
    if utc_datetime.tzinfo is None or utc_datetime.utcoffset() is None:
        raise ValueError("Datetime values must include a UTC timezone.")
    return utc_datetime.astimezone(UTC).astimezone(get_timezone(timezone_name))
