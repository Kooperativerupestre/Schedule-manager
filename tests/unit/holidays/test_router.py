from collections.abc import Generator
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from schedule_manager.auth.dependencies import get_current_user
from schedule_manager.database.connection import get_session
from schedule_manager.main import app
from schedule_manager.unit.holidays.schemas import HolidayResponse
from schedule_manager.unit.holidays.service import HolidayService

UNIT_ID = UUID("00000000-0000-0000-0000-000000000001")
HOLIDAY_ID = UUID("00000000-0000-0000-0000-000000000002")
BEGIN_AT = datetime(2027, 1, 1, tzinfo=UTC)
END_AT = datetime(2027, 1, 2, tzinfo=UTC)


@pytest.fixture
def holiday_client(
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient]:
    async def session() -> None:
        return None

    monkeypatch.setitem(app.dependency_overrides, get_session, session)
    with TestClient(app) as client:
        yield client


def test_holiday_reads_require_authentication_but_not_unit_membership(
    holiday_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entry = HolidayResponse(
        id=HOLIDAY_ID,
        unit_id=UNIT_ID,
        name="New Year's Day",
        begin_at=BEGIN_AT,
        end_at=END_AT,
    )

    async def get_all(
        session: object,
        unit_id: UUID,
    ) -> list[HolidayResponse]:
        assert unit_id == UNIT_ID
        return [entry]

    async def get(
        session: object,
        unit_id: UUID,
        holiday_id: UUID,
    ) -> HolidayResponse:
        assert unit_id == UNIT_ID
        assert holiday_id == HOLIDAY_ID
        return entry

    async def current_user() -> SimpleNamespace:
        return SimpleNamespace(id=UUID("00000000-0000-0000-0000-000000000003"))

    monkeypatch.setattr(HolidayService, "get_all", staticmethod(get_all))
    monkeypatch.setattr(HolidayService, "get", staticmethod(get))

    base_url = f"/units/{UNIT_ID}/holidays"
    anonymous_list = holiday_client.get(base_url)
    anonymous_item = holiday_client.get(f"{base_url}/{HOLIDAY_ID}")
    monkeypatch.setitem(app.dependency_overrides, get_current_user, current_user)
    authenticated_list = holiday_client.get(base_url)
    authenticated_item = holiday_client.get(f"{base_url}/{HOLIDAY_ID}")

    assert anonymous_list.status_code == 401
    assert anonymous_item.status_code == 401
    assert authenticated_list.status_code == 200
    assert authenticated_list.json() == [entry.model_dump(mode="json")]
    assert authenticated_item.status_code == 200
    assert authenticated_item.json() == entry.model_dump(mode="json")


def test_holiday_import_requires_authentication_and_forwards_year_and_owner(
    holiday_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entry = HolidayResponse(
        id=HOLIDAY_ID,
        unit_id=UNIT_ID,
        name="New Year's Day",
        begin_at=BEGIN_AT,
        end_at=END_AT,
    )
    requester_id = UUID("00000000-0000-0000-0000-000000000003")
    calls: list[tuple[UUID, int, UUID]] = []

    async def import_year(
        session: object,
        unit_id: UUID,
        year: int,
        current_requester_id: UUID,
    ) -> list[HolidayResponse]:
        calls.append((unit_id, year, current_requester_id))
        return [entry]

    async def current_user() -> SimpleNamespace:
        return SimpleNamespace(id=requester_id)

    monkeypatch.setattr(HolidayService, "import_year", staticmethod(import_year))

    url = f"/units/{UNIT_ID}/holidays/import?year=2028"
    anonymous = holiday_client.post(url)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, current_user)
    authenticated = holiday_client.post(url)

    assert anonymous.status_code == 401
    assert authenticated.status_code == 200
    assert authenticated.json() == [entry.model_dump(mode="json")]
    assert calls == [(UNIT_ID, 2028, requester_id)]
