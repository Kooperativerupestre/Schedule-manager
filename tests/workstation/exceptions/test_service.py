from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from schedule_manager.unit.memberships.repository import (
    UnitMembershipRepository,
)
from schedule_manager.workstation.errors import WorkstationForbiddenError
from schedule_manager.workstation.exceptions.errors import (
    WorkstationExceptionConflictError,
    WorkstationExceptionNotFoundError,
)
from schedule_manager.workstation.exceptions.model import (
    WorkstationException,
    WorkstationExceptionStatus,
)
from schedule_manager.workstation.exceptions.schemas import (
    WorkstationExceptionInput,
)
from schedule_manager.workstation.exceptions.service import (
    WorkstationExceptionService,
)
from schedule_manager.workstation.schemas import WorkstationAdd
from schedule_manager.workstation.service import WorkstationService

from ..conftest import WorkstationContext


def _exception(
    begin_at: datetime,
    end_at: datetime,
    status: WorkstationExceptionStatus = WorkstationExceptionStatus.OPEN,
) -> WorkstationExceptionInput:
    return WorkstationExceptionInput(
        begin_at=begin_at,
        end_at=end_at,
        status=status,
    )


@pytest.mark.anyio
async def test_overlapping_exceptions_are_rejected_but_adjacent_are_allowed(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
) -> None:
    start = datetime(2025, 1, 1, 9, tzinfo=UTC)
    await WorkstationExceptionService.create(
        test_session,
        workstation_id,
        _exception(start, start + timedelta(hours=2)),
        unit_context.creator.id,
    )

    with pytest.raises(WorkstationExceptionConflictError):
        await WorkstationExceptionService.create(
            test_session,
            workstation_id,
            _exception(
                start + timedelta(hours=1),
                start + timedelta(hours=3),
                WorkstationExceptionStatus.CLOSED,
            ),
            unit_context.creator.id,
        )

    adjacent = await WorkstationExceptionService.create(
        test_session,
        workstation_id,
        _exception(start + timedelta(hours=2), start + timedelta(hours=3)),
        unit_context.creator.id,
    )
    count = await test_session.scalar(
        select(func.count())
        .select_from(WorkstationException)
        .where(WorkstationException.workstation_id == workstation_id)
    )

    assert adjacent.begin_at == start + timedelta(hours=2)
    assert count == 2


@pytest.mark.anyio
async def test_exceptions_are_absolute_and_scoped_to_their_workstation(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
) -> None:
    second_workstation_id = await WorkstationService.create(
        test_session,
        WorkstationAdd(name="Second workstation", unit_id=unit_context.unit_id),
        unit_context.creator.id,
    )
    first_period_start = datetime(2025, 1, 1, 9, tzinfo=UTC)
    first = await WorkstationExceptionService.create(
        test_session,
        workstation_id,
        _exception(first_period_start, first_period_start + timedelta(hours=1)),
        unit_context.creator.id,
    )
    next_year = datetime(2026, 1, 1, 9, tzinfo=UTC)
    next_year_exception = await WorkstationExceptionService.create(
        test_session,
        workstation_id,
        _exception(next_year, next_year + timedelta(hours=1)),
        unit_context.creator.id,
    )
    same_period_other_workstation = await WorkstationExceptionService.create(
        test_session,
        second_workstation_id,
        _exception(first_period_start, first_period_start + timedelta(hours=1)),
        unit_context.creator.id,
    )

    assert first.workstation_id == workstation_id
    assert next_year_exception.begin_at.year == 2026
    assert same_period_other_workstation.workstation_id == second_workstation_id


@pytest.mark.anyio
async def test_owner_can_read_update_and_delete_exception(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
) -> None:
    start = datetime(2025, 3, 5, 9, tzinfo=UTC)
    created = await WorkstationExceptionService.create(
        test_session,
        workstation_id,
        _exception(start, start + timedelta(hours=1)),
        unit_context.creator.id,
    )
    replacement_start = start + timedelta(days=1)
    replacement = await WorkstationExceptionService.update(
        test_session,
        workstation_id,
        created.id,
        _exception(
            replacement_start,
            replacement_start + timedelta(hours=2),
            WorkstationExceptionStatus.CLOSED,
        ),
        unit_context.creator.id,
    )

    assert replacement.id == created.id
    assert replacement.status == WorkstationExceptionStatus.CLOSED
    assert await WorkstationExceptionService.get(
        test_session,
        workstation_id,
        created.id,
        unit_context.creator.id,
    ) == replacement
    assert await WorkstationExceptionService.get_all(
        test_session,
        workstation_id,
        unit_context.creator.id,
    ) == [replacement]

    await WorkstationExceptionService.delete(
        test_session,
        workstation_id,
        created.id,
        unit_context.creator.id,
    )
    with pytest.raises(WorkstationExceptionNotFoundError):
        await WorkstationExceptionService.get(
            test_session,
            workstation_id,
            created.id,
            unit_context.creator.id,
        )


@pytest.mark.anyio
async def test_update_rejects_overlap_and_preserves_existing_exception(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
) -> None:
    first_start = datetime(2025, 6, 1, 9, tzinfo=UTC)
    first = await WorkstationExceptionService.create(
        test_session,
        workstation_id,
        _exception(first_start, first_start + timedelta(hours=1)),
        unit_context.creator.id,
    )
    second_start = first_start + timedelta(hours=2)
    await WorkstationExceptionService.create(
        test_session,
        workstation_id,
        _exception(second_start, second_start + timedelta(hours=1)),
        unit_context.creator.id,
    )

    with pytest.raises(WorkstationExceptionConflictError):
        await WorkstationExceptionService.update(
            test_session,
            workstation_id,
            first.id,
            _exception(
                second_start,
                second_start + timedelta(minutes=30),
                WorkstationExceptionStatus.CLOSED,
            ),
            unit_context.creator.id,
        )

    persisted = await WorkstationExceptionService.get(
        test_session,
        workstation_id,
        first.id,
        unit_context.creator.id,
    )
    assert persisted.begin_at == first_start
    assert persisted.end_at == first_start + timedelta(hours=1)
    assert persisted.status == WorkstationExceptionStatus.OPEN


@pytest.mark.anyio
async def test_members_can_read_but_cannot_manage_exceptions(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
) -> None:
    await UnitMembershipRepository.add(
        test_session,
        unit_context.unit_id,
        unit_context.member.id,
    )
    start = datetime(2025, 5, 1, 9, tzinfo=UTC)
    created = await WorkstationExceptionService.create(
        test_session,
        workstation_id,
        _exception(start, start + timedelta(hours=1)),
        unit_context.creator.id,
    )

    assert await WorkstationExceptionService.get_all(
        test_session,
        workstation_id,
        unit_context.member.id,
    ) == [created]
    with pytest.raises(WorkstationForbiddenError):
        await WorkstationExceptionService.update(
            test_session,
            workstation_id,
            created.id,
            _exception(start, start + timedelta(hours=2)),
            unit_context.member.id,
        )
    with pytest.raises(WorkstationForbiddenError):
        await WorkstationExceptionService.delete(
            test_session,
            workstation_id,
            created.id,
            unit_context.member.id,
        )


def test_exception_input_requires_aware_ordered_datetimes() -> None:
    with pytest.raises(ValidationError):
        WorkstationExceptionInput(
            begin_at=datetime(2025, 1, 1, 9),
            end_at=datetime(2025, 1, 1, 10),
            status=WorkstationExceptionStatus.OPEN,
        )
    with pytest.raises(ValidationError):
        WorkstationExceptionInput(
            begin_at=datetime(2025, 1, 1, 10, tzinfo=UTC),
            end_at=datetime(2025, 1, 1, 9, tzinfo=UTC),
            status=WorkstationExceptionStatus.OPEN,
        )
