from http import HTTPStatus

import httpx
import pytest

from schedule_manager.core.countries import Country
from schedule_manager.unit.holidays.external_source_api import (
    NagerDateClient,
    NagerDateHealthStatus,
)
from schedule_manager.unit.holidays.external_source_api.client import (
    NagerDateResponseError,
)


@pytest.mark.anyio
async def test_get_health_returns_ok_for_successful_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(HTTPStatus.OK)

    async with NagerDateClient(transport=httpx.MockTransport(handler)) as client:
        assert await client.get_health() is NagerDateHealthStatus.OK


@pytest.mark.anyio
@pytest.mark.parametrize(
    "status_code",
    [HTTPStatus.INTERNAL_SERVER_ERROR, HTTPStatus.SERVICE_UNAVAILABLE],
)
async def test_get_health_returns_external_server_error_for_5xx(
    status_code: HTTPStatus,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code)

    async with NagerDateClient(transport=httpx.MockTransport(handler)) as client:
        assert await client.get_health() is NagerDateHealthStatus.EXTERNAL_SERVER_ERROR


@pytest.mark.anyio
async def test_get_health_returns_unavailable_for_request_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Provider unavailable", request=request)

    async with NagerDateClient(transport=httpx.MockTransport(handler)) as client:
        assert await client.get_health() is NagerDateHealthStatus.UNAVAILABLE


@pytest.mark.anyio
async def test_get_health_propagates_client_http_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(HTTPStatus.NOT_FOUND, request=request)

    async with NagerDateClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(httpx.HTTPStatusError):
            await client.get_health()


@pytest.mark.anyio
async def test_supports_country_maps_country_and_returns_true_for_200() -> None:
    requested_paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_paths.append(request.url.path)
        return httpx.Response(HTTPStatus.OK, json={"countryCode": "BR"})

    async with NagerDateClient(transport=httpx.MockTransport(handler)) as client:
        assert await client.supports_country(Country.BRAZIL)

    assert requested_paths == ["/api/v4/Countries/BR"]


@pytest.mark.anyio
async def test_supports_country_returns_false_for_404() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(HTTPStatus.NOT_FOUND, request=request)

    async with NagerDateClient(transport=httpx.MockTransport(handler)) as client:
        assert not await client.supports_country(Country.GERMANY)


@pytest.mark.anyio
async def test_supports_country_propagates_unexpected_http_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(HTTPStatus.INTERNAL_SERVER_ERROR, request=request)

    async with NagerDateClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(httpx.HTTPStatusError):
            await client.supports_country(Country.UNITED_STATES)


@pytest.mark.anyio
async def test_get_holidays_requests_country_and_year_and_parses_response() -> None:
    requested_paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_paths.append(request.url.path)
        return httpx.Response(
            HTTPStatus.OK,
            json=[
                {
                    "date": "2028-01-01",
                    "name": "New Year's Day",
                    "countryCode": "BR",
                    "nationalHoliday": True,
                    "subdivisionCodes": None,
                    "holidayTypes": ["Public"],
                }
            ],
        )

    async with NagerDateClient(transport=httpx.MockTransport(handler)) as client:
        holidays = await client.get_holidays(Country.BRAZIL, 2028)

    assert requested_paths == ["/api/v4/Holidays/BR/2028"]
    assert len(holidays) == 1
    assert holidays[0].name == "New Year's Day"


@pytest.mark.anyio
async def test_get_holidays_rejects_malformed_provider_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(HTTPStatus.OK, json={"not": "a list"})

    async with NagerDateClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(NagerDateResponseError):
            await client.get_holidays(Country.BRAZIL, 2028)


@pytest.mark.anyio
async def test_get_holidays_propagates_http_status_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(HTTPStatus.BAD_REQUEST, request=request)

    async with NagerDateClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(httpx.HTTPStatusError):
            await client.get_holidays(Country.BRAZIL, 2028)
