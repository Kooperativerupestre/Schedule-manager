from datetime import time
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from schedule_manager.core.weekly_recurrence import Weekday, WeeklyTimeRange
from schedule_manager.unit.repository import UnitRepository
from schedule_manager.workstation.availability.service import (
    WorkstationAvailabilityService,
)
from schedule_manager.workstation.workers.service import WorkerService

from ..conftest import WorkstationContext


@pytest.fixture
async def appointment_worker_id(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
) -> UUID:
    unit = await UnitRepository.get(test_session, unit_context.unit_id)
    assert unit is not None
    unit.timezone = "UTC"
    await test_session.flush()

    worker_id = await WorkerService.hire(
        test_session,
        workstation_id,
        unit_context.invitee.id,
        unit_context.creator.id,
    )
    assert worker_id is not None
    for weekday in (Weekday.TUESDAY, Weekday.WEDNESDAY):
        await WorkstationAvailabilityService.create(
            test_session,
            workstation_id,
            WeeklyTimeRange(
                weekday=weekday,
                start_time=time(8),
                end_time=time(20),
            ),
            unit_context.creator.id,
        )
    return worker_id
