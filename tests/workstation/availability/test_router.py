from collections.abc import Generator
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from schedule_manager.auth.dependencies import get_current_user
from schedule_manager.core.weekly_recurrence import WeeklyTimeRange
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
