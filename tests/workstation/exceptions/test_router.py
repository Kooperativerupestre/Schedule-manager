from collections.abc import Generator
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from schedule_manager.auth.dependencies import get_current_user
from schedule_manager.database.connection import get_session
from schedule_manager.main import app
from schedule_manager.workstation.exceptions.model import (
    WorkstationExceptionStatus,
)
from schedule_manager.workstation.exceptions.schemas import (
    WorkstationExceptionInput,
    WorkstationExceptionResponse,
)
from schedule_manager.workstation.exceptions.service import (
    WorkstationExceptionService,
)

WORKSTATION_ID = UUID("00000000-0000-0000-0000-000000000001")
EXCEPTION_ID = UUID("00000000-0000-0000-0000-000000000002")
USER_ID = UUID("00000000-0000-0000-0000-000000000003")
BEGIN_AT = datetime(2025, 1, 1, 9, tzinfo=UTC)
END_AT = datetime(2025, 1, 1, 10, tzinfo=UTC)


@pytest.fixture
def exception_client(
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


def test_exception_crud_endpoints(
    exception_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    response_model = WorkstationExceptionResponse(
        id=EXCEPTION_ID,
        workstation_id=WORKSTATION_ID,
        begin_at=BEGIN_AT,
        end_at=END_AT,
        status=WorkstationExceptionStatus.OPEN,
    )
    calls: list[str] = []

    async def create(
        session: object,
        workstation_id: UUID,
        exception_input: WorkstationExceptionInput,
        requester_id: UUID,
    ) -> WorkstationExceptionResponse:
        assert workstation_id == WORKSTATION_ID
        assert requester_id == USER_ID
        assert exception_input.begin_at == BEGIN_AT
        calls.append("create")
        return response_model

    async def get_all(
        session: object,
        workstation_id: UUID,
        requester_id: UUID,
    ) -> list[WorkstationExceptionResponse]:
        calls.append("get_all")
        return [response_model]

    async def get(
        session: object,
        workstation_id: UUID,
        exception_id: UUID,
        requester_id: UUID,
    ) -> WorkstationExceptionResponse:
        calls.append("get")
        return response_model

    async def update(
        session: object,
        workstation_id: UUID,
        exception_id: UUID,
        exception_input: WorkstationExceptionInput,
        requester_id: UUID,
    ) -> WorkstationExceptionResponse:
        calls.append("update")
        return response_model

    async def delete(
        session: object,
        workstation_id: UUID,
        exception_id: UUID,
        requester_id: UUID,
    ) -> None:
        calls.append("delete")

    monkeypatch.setattr(WorkstationExceptionService, "create", staticmethod(create))
    monkeypatch.setattr(
        WorkstationExceptionService,
        "get_all",
        staticmethod(get_all),
    )
    monkeypatch.setattr(WorkstationExceptionService, "get", staticmethod(get))
    monkeypatch.setattr(WorkstationExceptionService, "update", staticmethod(update))
    monkeypatch.setattr(WorkstationExceptionService, "delete", staticmethod(delete))

    base_url = f"/workstations/{WORKSTATION_ID}/exceptions"
    payload = {
        "begin_at": BEGIN_AT.isoformat(),
        "end_at": END_AT.isoformat(),
        "status": "open",
    }
    created = exception_client.post(base_url, json=payload)
    listed = exception_client.get(base_url)
    retrieved = exception_client.get(f"{base_url}/{EXCEPTION_ID}")
    updated = exception_client.put(f"{base_url}/{EXCEPTION_ID}", json=payload)
    deleted = exception_client.delete(f"{base_url}/{EXCEPTION_ID}")

    assert created.status_code == 201
    assert created.json() == response_model.model_dump(mode="json")
    assert listed.status_code == 200
    assert listed.json() == [response_model.model_dump(mode="json")]
    assert retrieved.status_code == 200
    assert updated.status_code == 200
    assert deleted.status_code == 204
    assert calls == ["create", "get_all", "get", "update", "delete"]
