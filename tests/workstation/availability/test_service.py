from datetime import datetime, time
from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from schedule_manager.core.weekly_recurrence import Weekday, WeeklyTimeRange
from schedule_manager.unit.memberships.repository import (
    UnitMembershipRepository,
)
from schedule_manager.workstation.availability.errors import (
    WorkstationAvailabilityConflictError,
    WorkstationAvailabilityNotFoundError,
)
from schedule_manager.workstation.availability.model import (
    WorkstationAvailability,
)
from schedule_manager.workstation.availability.repository import (
    WorkstationAvailabilityRepository,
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
async def test_weekly_availability_is_persisted_without_timezone(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
) -> None:
    created = await WorkstationAvailabilityService.create(
        test_session,
        workstation_id,
        _weekly_range(9, 17),
        unit_context.creator.id,
    )
    persisted = await WorkstationAvailabilityRepository.get(
        test_session,
        workstation_id,
        created.id,
    )
    assert persisted is not None
    start = persisted.period.lower
    end = persisted.period.upper
    assert start is not None
    assert end is not None
    assert start == datetime(2000, 1, 3, 9)
    assert end == datetime(2000, 1, 3, 17)
    assert start.tzinfo is None
    assert end.tzinfo is None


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
async def test_availability_entries_are_scoped_to_their_workstation(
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
    created = await WorkstationAvailabilityService.create(
        test_session,
        workstation_id,
        _weekly_range(9, 12),
        unit_context.creator.id,
    )

    with pytest.raises(WorkstationAvailabilityNotFoundError):
        await WorkstationAvailabilityService.get(
            test_session,
            other_workstation_id,
            created.id,
            unit_context.creator.id,
        )
    with pytest.raises(WorkstationAvailabilityNotFoundError):
        await WorkstationAvailabilityService.update(
            test_session,
            other_workstation_id,
            created.id,
            _weekly_range(13, 16),
            unit_context.creator.id,
        )
    with pytest.raises(WorkstationAvailabilityNotFoundError):
        await WorkstationAvailabilityService.delete(
            test_session,
            other_workstation_id,
            created.id,
            unit_context.creator.id,
        )

    original = await WorkstationAvailabilityService.get(
        test_session,
        workstation_id,
        created.id,
        unit_context.creator.id,
    )
    assert original.start_time == time(9)
    assert original.end_time == time(12)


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


@pytest.mark.anyio
async def test_unit_member_can_list_and_get_workstation_availability(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
) -> None:
    await UnitMembershipRepository.add(
        test_session,
        unit_context.unit_id,
        unit_context.member.id,
    )
    created = await WorkstationAvailabilityService.create(
        test_session,
        workstation_id,
        _weekly_range(9, 12),
        unit_context.creator.id,
    )

    entries = await WorkstationAvailabilityService.get_all(
        test_session,
        workstation_id,
        unit_context.member.id,
    )
    entry = await WorkstationAvailabilityService.get(
        test_session,
        workstation_id,
        created.id,
        unit_context.member.id,
    )

    assert entries == [created]
    assert entry == created


@pytest.mark.anyio
async def test_nonmember_cannot_read_workstation_availability(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
) -> None:
    with pytest.raises(WorkstationForbiddenError):
        await WorkstationAvailabilityService.get_all(
            test_session,
            workstation_id,
            unit_context.outsider.id,
        )


@pytest.mark.anyio
async def test_unit_owner_can_replace_weekly_availability(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
) -> None:
    created = await WorkstationAvailabilityService.create(
        test_session,
        workstation_id,
        _weekly_range(9, 12),
        unit_context.creator.id,
    )
    replacement = WeeklyTimeRange(
        weekday=Weekday.TUESDAY,
        start_time=time(13),
        end_time=time(16),
    )

    updated = await WorkstationAvailabilityService.update(
        test_session,
        workstation_id,
        created.id,
        replacement,
        unit_context.creator.id,
    )

    assert updated.id == created.id
    assert updated.weekday == Weekday.TUESDAY
    assert updated.start_time == time(13)
    assert updated.end_time == time(16)


@pytest.mark.anyio
async def test_update_rejects_overlap_and_preserves_existing_interval(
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
    second = await WorkstationAvailabilityService.create(
        test_session,
        workstation_id,
        _weekly_range(13, 16),
        unit_context.creator.id,
    )

    with pytest.raises(WorkstationAvailabilityConflictError):
        await WorkstationAvailabilityService.update(
            test_session,
            workstation_id,
            second.id,
            _weekly_range(10, 11),
            unit_context.creator.id,
        )

    persisted = await WorkstationAvailabilityService.get(
        test_session,
        workstation_id,
        second.id,
        unit_context.creator.id,
    )
    assert persisted.start_time == time(13)
    assert persisted.end_time == time(16)


@pytest.mark.anyio
async def test_unit_owner_can_delete_availability(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
) -> None:
    created = await WorkstationAvailabilityService.create(
        test_session,
        workstation_id,
        _weekly_range(9, 12),
        unit_context.creator.id,
    )

    await WorkstationAvailabilityService.delete(
        test_session,
        workstation_id,
        created.id,
        unit_context.creator.id,
    )

    with pytest.raises(WorkstationAvailabilityNotFoundError):
        await WorkstationAvailabilityService.get(
            test_session,
            workstation_id,
            created.id,
            unit_context.creator.id,
        )


@pytest.mark.anyio
async def test_non_owner_cannot_update_or_delete_availability(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
) -> None:
    await UnitMembershipRepository.add(
        test_session,
        unit_context.unit_id,
        unit_context.member.id,
    )
    created = await WorkstationAvailabilityService.create(
        test_session,
        workstation_id,
        _weekly_range(9, 12),
        unit_context.creator.id,
    )

    with pytest.raises(WorkstationForbiddenError):
        await WorkstationAvailabilityService.update(
            test_session,
            workstation_id,
            created.id,
            _weekly_range(13, 16),
            unit_context.member.id,
        )
    with pytest.raises(WorkstationForbiddenError):
        await WorkstationAvailabilityService.delete(
            test_session,
            workstation_id,
            created.id,
            unit_context.member.id,
        )

    persisted = await WorkstationAvailabilityService.get(
        test_session,
        workstation_id,
        created.id,
        unit_context.member.id,
    )
    assert persisted.start_time == time(9)
    assert persisted.end_time == time(12)
