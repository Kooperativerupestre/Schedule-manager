import asyncio
from collections.abc import AsyncIterator
from threading import Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm.session import SessionTransaction
from sqlalchemy.pool import NullPool
from starlette.types import Message, Receive, Scope, Send

from schedule_manager.base_model import Base
from schedule_manager.database.connection import get_session
from schedule_manager.main import app
from schedule_manager.settings import settings


def test_commit_failure_is_returned_instead_of_a_success_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test the real request commit boundary, not the rollback-isolated fixture.

    The shared ``test_session`` fixture uses an outer transaction and savepoints,
    so committing its session does not commit the outer transaction. This test
    uses a standalone session against ``POSTGRES_TEST_DB`` and injects a failure
    into the root transaction commit to check the HTTP response itself. A
    function-scoped session dependency must fail before ``http.response.start``;
    otherwise the client can receive a success response before the commit fails.
    """
    engine = create_async_engine(
        settings.database_url.set(database=settings.postgres_test_db),
        poolclass=NullPool,
    )
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def session_override() -> AsyncIterator[AsyncSession]:
        async with engine.begin() as connection:
            await connection.exec_driver_sql(
                "CREATE EXTENSION IF NOT EXISTS btree_gist"
            )
            await connection.run_sync(Base.metadata.create_all)
        async with session_factory() as session, session.begin():
            yield session

    response_started = Event()
    commit_attempts: list[bool] = []
    original_commit = SessionTransaction.commit

    def fail_commit(self: SessionTransaction, _to_root: bool = False) -> None:
        if self._parent is not None:
            # SQLAlchemy also commits internal child transactions while flushing.
            original_commit(self, _to_root=_to_root)
            return
        commit_attempts.append(response_started.is_set())
        raise RuntimeError("Injected transaction commit failure.")

    async def track_response_start(scope: Scope, receive: Receive, send: Send) -> None:
        async def send_with_tracking(message: Message) -> None:
            if message["type"] == "http.response.start":
                response_started.set()
            await send(message)

        await app(scope, receive, send_with_tracking)

    monkeypatch.setitem(app.dependency_overrides, get_session, session_override)
    monkeypatch.setattr(SessionTransaction, "commit", fail_commit)

    try:
        with TestClient(track_response_start, raise_server_exceptions=False) as client:
            response = client.post(
                "/users",
                json={
                    "name": "Commit test user",
                    "email": f"{uuid4()}@example.com",
                },
            )
    finally:
        asyncio.run(engine.dispose())

    assert response.status_code == 500
    assert commit_attempts == [False]
