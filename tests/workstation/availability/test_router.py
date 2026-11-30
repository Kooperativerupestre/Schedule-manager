from collections.abc import Generator
from datetime import time
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from schedule_manager.auth.dependencies import get_current_user
from schedule_manager.core.weekly_recurrence import Weekday, WeeklyTimeRange
from schedule_manager.database.connection import get_session
from schedule_manager.main import app
from schedule_manager.workstation.availability.schemas import (
    WorkstationAvailabilityResponse,
)
from schedule_manager.workstation.availability.service import (
    WorkstationAvailabilityService,
)

WORKSTATION_ID = UUID("00000000-0000-0000-0000-000000000001")
AVAILABILITY_ID = UUID("00000000-0000-0000-0000-000000000002")
USER_ID = UUID("00000000-0000-0000-0000-000000000003")


@pytest.fixture
def availability_client(
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient]:
    async def current_user() -> SimpleNamespace:
        return SimpleNamespace(id=USER_ID)

    async def session() -> None:
        return None

    monkeypatch.setitem(app.dependency_overrides, get_current_user, current_user)
    monkeypatch.setitem(app.dependency_overrides, get_session, session)
    with TestClient(app) as client:
        yield client


def test_create_availability_endpoint_returns_created_weekly_interval(
    availability_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def create(
        session: object,
        workstation_id: UUID,
        weekly_range: WeeklyTimeRange,
        requester_id: UUID,
    ) -> WorkstationAvailabilityResponse:
        assert workstation_id == WORKSTATION_ID
        assert requester_id == USER_ID
        return WorkstationAvailabilityResponse(
            id=AVAILABILITY_ID,
            workstation_id=workstation_id,
            weekday=weekly_range.weekday,
            start_time=weekly_range.start_time,
            end_time=weekly_range.end_time,
        )

    monkeypatch.setattr(
        WorkstationAvailabilityService,
        "create",
        staticmethod(create),
    )

    response = availability_client.post(
        f"/workstations/{WORKSTATION_ID}/availability",
        json={
            "weekday": "monday",
            "start_time": "09:00",
            "end_time": "17:00",
        },
    )

    assert response.status_code == 201
    assert response.json() == {
        "id": str(AVAILABILITY_ID),
        "workstation_id": str(WORKSTATION_ID),
        "weekday": "monday",
        "start_time": "09:00:00",
        "end_time": "17:00:00",
    }


def test_read_update_and_delete_availability_endpoints(
    availability_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    weekly_range = WeeklyTimeRange(
        weekday=Weekday.MONDAY,
        start_time=time(9),
        end_time=time(17),
    )
    entry = WorkstationAvailabilityResponse(
        id=AVAILABILITY_ID,
        workstation_id=WORKSTATION_ID,
        **weekly_range.model_dump(),
    )
    calls: list[tuple[str, UUID, UUID]] = []

    async def get_all(
        session: object,
        workstation_id: UUID,
        requester_id: UUID,
    ) -> list[WorkstationAvailabilityResponse]:
        calls.append(("get_all", workstation_id, requester_id))
        return [entry]

    async def get(
        session: object,
        workstation_id: UUID,
        availability_id: UUID,
        requester_id: UUID,
    ) -> WorkstationAvailabilityResponse:
        calls.append(("get", availability_id, requester_id))
        return entry

    async def update(
        session: object,
        workstation_id: UUID,
        availability_id: UUID,
        request: WeeklyTimeRange,
        requester_id: UUID,
    ) -> WorkstationAvailabilityResponse:
        calls.append(("update", availability_id, requester_id))
        return entry

    async def delete(
        session: object,
        workstation_id: UUID,
        availability_id: UUID,
        requester_id: UUID,
    ) -> None:
        calls.append(("delete", availability_id, requester_id))

    monkeypatch.setattr(WorkstationAvailabilityService, "get_all", staticmethod(get_all))
    monkeypatch.setattr(WorkstationAvailabilityService, "get", staticmethod(get))
    monkeypatch.setattr(WorkstationAvailabilityService, "update", staticmethod(update))
    monkeypatch.setattr(WorkstationAvailabilityService, "delete", staticmethod(delete))
    base_url = f"/workstations/{WORKSTATION_ID}/availability"

    listed = availability_client.get(base_url)
    retrieved = availability_client.get(f"{base_url}/{AVAILABILITY_ID}")
    updated = availability_client.put(
        f"{base_url}/{AVAILABILITY_ID}",
        json={
            "weekday": "monday",
            "start_time": "09:00",
            "end_time": "17:00",
        },
    )
    deleted = availability_client.delete(f"{base_url}/{AVAILABILITY_ID}")

    assert listed.status_code == 200
    assert listed.json() == [entry.model_dump(mode="json")]
    assert retrieved.status_code == 200
    assert retrieved.json() == entry.model_dump(mode="json")
    assert updated.status_code == 200
    assert updated.json() == entry.model_dump(mode="json")
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert [call[0] for call in calls] == ["get_all", "get", "update", "delete"]
    assert all(call[2] == USER_ID for call in calls)
