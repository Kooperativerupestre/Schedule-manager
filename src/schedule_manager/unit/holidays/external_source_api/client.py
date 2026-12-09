from http import HTTPStatus
from json import JSONDecodeError
from types import TracebackType
from typing import Self

import httpx
from pydantic import ValidationError

from schedule_manager.core.countries import Country
from schedule_manager.settings import settings
from schedule_manager.unit.holidays.external_source_api.results import (
    NagerDateHealthStatus,
)
from schedule_manager.unit.holidays.external_source_api.schema_translator import (
    nager_date_holidays_from_json,
)
from schedule_manager.unit.holidays.external_source_api.schemas import (
    NagerDateHolidayDTO,
)

_AVAILABLE_COUNTRIES_ENDPOINT = "Countries/Available"
_COUNTRY_ENDPOINT = "Countries/{country_code}"
_HOLIDAYS_ENDPOINT = "Holidays/{country_code}/{year}"


class NagerDateResponseError(Exception):
    pass


class NagerDateClient:
    def __init__(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=settings.nager_date_base_url,
            timeout=settings.nager_date_timeout_seconds,
            transport=transport,
        )

    async def get_health(self) -> NagerDateHealthStatus:
        try:
            response = await self._client.get(_AVAILABLE_COUNTRIES_ENDPOINT)
        except httpx.RequestError:
            return NagerDateHealthStatus.UNAVAILABLE

        if response.is_success:
            return NagerDateHealthStatus.OK
        if response.is_server_error:
            return NagerDateHealthStatus.EXTERNAL_SERVER_ERROR
        response.raise_for_status()
        return NagerDateHealthStatus.UNAVAILABLE

    async def supports_country(self, country: Country) -> bool:
        response = await self._client.get(
            _COUNTRY_ENDPOINT.format(country_code=country.value)
        )
        if response.status_code == HTTPStatus.NOT_FOUND:
            return False
        response.raise_for_status()
        return response.is_success

    async def get_holidays(
        self,
        country: Country,
        year: int,
    ) -> list[NagerDateHolidayDTO]:
        response = await self._client.get(
            _HOLIDAYS_ENDPOINT.format(
                country_code=country.value,
                year=year,
            )
        )
        response.raise_for_status()
        try:
            return nager_date_holidays_from_json(response.json())
        except (JSONDecodeError, ValidationError) as error:
            raise NagerDateResponseError(
                "Nager.Date returned an invalid holiday response."
            ) from error

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()
