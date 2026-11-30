from datetime import time
from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from schedule_manager.core.weekly_recurrence import Weekday, WeeklyTimeRange
from schedule_manager.workstation.availability.errors import (
    WorkstationAvailabilityConflictError,
)
from schedule_manager.workstation.availability.model import (
    WorkstationAvailability,
)
from schedule_manager.workstation.availability.service import (
    WorkstationAvailabilityService,
)
from schedule_manager.workstation.errors import WorkstationForbiddenError
from schedule_manager.workstation.schemas import WorkstationAdd
from schedule_manager.workstation.service import WorkstationService

from ..conftest import WorkstationContext


def _weekly_range(start_hour: int, end_hour: int) -> WeeklyTimeRange:
    return WeeklyTimeRange(
        weekday=Weekday.MONDAY,
        start_time=time(start_hour),
        end_time=time(end_hour),
    )


@pytest.mark.anyio
async def test_overlapping_weekly_intervals_for_workstation_are_rejected(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
) -> None:
    await WorkstationAvailabilityService.create(
        test_session,
        workstation_id,
        _weekly_range(9, 12),
        unit_context.creator.id,
    )

    with pytest.raises(WorkstationAvailabilityConflictError):
        await WorkstationAvailabilityService.create(
            test_session,
            workstation_id,
            WeeklyTimeRange(
                weekday=Weekday.MONDAY,
                start_time=time(11),
                end_time=time(13),
            ),
            unit_context.creator.id,
        )

    count = await test_session.scalar(
        select(func.count())
        .select_from(WorkstationAvailability)
        .where(WorkstationAvailability.workstation_id == workstation_id)
    )
    assert count == 1


@pytest.mark.anyio
async def test_adjacent_weekly_intervals_are_allowed(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
) -> None:
    await WorkstationAvailabilityService.create(
        test_session,
        workstation_id,
        _weekly_range(9, 12),
        unit_context.creator.id,
    )

    adjacent = await WorkstationAvailabilityService.create(
        test_session,
        workstation_id,
        _weekly_range(12, 13),
        unit_context.creator.id,
    )

    assert adjacent.workstation_id == workstation_id
    assert adjacent.weekday == Weekday.MONDAY
    assert adjacent.start_time == time(12)
    assert adjacent.end_time == time(13)


@pytest.mark.anyio
async def test_overlapping_intervals_are_independent_between_workstations(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
) -> None:
    other_workstation_id = await WorkstationService.create(
        test_session,
        WorkstationAdd(
            name="Other workstation",
            unit_id=unit_context.unit_id,
        ),
        unit_context.creator.id,
    )
    first = await WorkstationAvailabilityService.create(
        test_session,
        workstation_id,
        _weekly_range(9, 12),
        unit_context.creator.id,
    )

    other = await WorkstationAvailabilityService.create(
        test_session,
        other_workstation_id,
        _weekly_range(9, 12),
        unit_context.creator.id,
    )

    assert first.workstation_id == workstation_id
    assert other.workstation_id == other_workstation_id


@pytest.mark.anyio
@pytest.mark.parametrize("requester_role", ["member", "outsider"])
async def test_only_unit_owner_can_create_workstation_availability(
    requester_role: str,
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
) -> None:
    requester_id = {
        "member": unit_context.member.id,
        "outsider": unit_context.outsider.id,
    }[requester_role]

    with pytest.raises(WorkstationForbiddenError):
        await WorkstationAvailabilityService.create(
            test_session,
            workstation_id,
            _weekly_range(9, 12),
            requester_id,
        )

    count = await test_session.scalar(
        select(func.count())
        .select_from(WorkstationAvailability)
        .where(WorkstationAvailability.workstation_id == workstation_id)
    )
    assert count == 0
