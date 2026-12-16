from datetime import UTC, datetime, time, timedelta, timezone
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.ext.asyncio import AsyncSession

from schedule_manager.core.weekly_recurrence import Weekday, WeeklyTimeRange
from schedule_manager.unit.holidays.schemas import HolidayInput
from schedule_manager.unit.holidays.service import HolidayService
from schedule_manager.unit.repository import UnitRepository
from schedule_manager.workstation.appointments.errors import (
    AppointmentNotFoundError,
)
from schedule_manager.workstation.appointments.model import (
    Appointment,
    AppointmentStatus,
)
from schedule_manager.workstation.appointments.repository import (
    AppointmentRepository,
)
from schedule_manager.workstation.appointments.results import (
    AppointmentCreateResult,
    AppointmentSchedulingConflict,
)
from schedule_manager.workstation.appointments.schema_translator import (
    AppointmentSchemaTranslator,
)
from schedule_manager.workstation.appointments.schemas import (
    AppointmentActionResult,
    AppointmentAdd,
)
from schedule_manager.workstation.appointments.service import AppointmentService
from schedule_manager.workstation.availability.service import (
    WorkstationAvailabilityService,
)
from schedule_manager.workstation.exceptions.model import (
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
from schedule_manager.workstation.workers.service import WorkerService

from ..conftest import WorkstationContext


def _appointment(
    workstation_id: UUID,
    worker_id: UUID,
    maker_id: UUID,
    begin_at: datetime,
    end_at: datetime,
) -> AppointmentAdd:
    return AppointmentAdd(
        workstation_id=workstation_id,
        worker_id=worker_id,
        maker_id=maker_id,
        begin_at=begin_at,
        end_at=end_at,
    )


@pytest.mark.anyio
async def test_can_schedule_rejects_overlap_but_allows_adjacent_period(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    begin_at = datetime(2030, 1, 1, 9, tzinfo=UTC)
    assert await AppointmentService.create(
        test_session,
        _appointment(
            workstation_id,
            appointment_worker_id,
            unit_context.creator.id,
            begin_at,
            begin_at + timedelta(hours=1),
        ),
    )

    assert not await WorkstationService.can_schedule(
        test_session,
        workstation_id,
        begin_at + timedelta(minutes=30),
        begin_at + timedelta(hours=2),
    )
    assert await WorkstationService.can_schedule(
        test_session,
        workstation_id,
        begin_at + timedelta(hours=1),
        begin_at + timedelta(hours=2),
    )


@pytest.mark.anyio
async def test_cancelled_appointment_does_not_block_scheduling(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    begin_at = datetime(2030, 1, 1, 9, tzinfo=UTC)
    cancelled = Appointment(
        workstation_id=workstation_id,
        worker_id=appointment_worker_id,
        maker_id=unit_context.creator.id,
        period=Range(begin_at, begin_at + timedelta(hours=1), bounds="[)"),
        status=AppointmentStatus.CANCELLED,
    )
    assert await AppointmentRepository.create(test_session, cancelled)

    assert await WorkstationService.can_schedule(
        test_session,
        workstation_id,
        begin_at,
        begin_at + timedelta(hours=1),
    )
    assert await AppointmentService.create(
        test_session,
        _appointment(
            workstation_id,
            appointment_worker_id,
            unit_context.creator.id,
            begin_at,
            begin_at + timedelta(hours=1),
        ),
    )
    assert not await WorkstationService.can_schedule(
        test_session,
        workstation_id,
        begin_at,
        begin_at + timedelta(hours=1),
    )


@pytest.mark.anyio
async def test_weekly_hours_follow_unit_timezone_across_dst(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
) -> None:
    unit = await UnitRepository.get(test_session, unit_context.unit_id)
    assert unit is not None
    unit.timezone = "Europe/Berlin"
    await test_session.flush()

    worker_id = await WorkerService.hire(
        test_session,
        workstation_id,
        unit_context.invitee.id,
        unit_context.creator.id,
    )
    assert worker_id is not None
    await WorkstationAvailabilityService.create(
        test_session,
        workstation_id,
        WeeklyTimeRange(
            weekday=Weekday.THURSDAY,
            start_time=time(9, 30),
            end_time=time(17),
        ),
        unit_context.creator.id,
    )

    sao_paulo = ZoneInfo("America/Sao_Paulo")
    out_of_hours = await AppointmentService.create(
        test_session,
        _appointment(
            workstation_id,
            worker_id,
            unit_context.creator.id,
            datetime(2026, 1, 15, 13, 30, tzinfo=sao_paulo),
            datetime(2026, 1, 15, 14, tzinfo=sao_paulo),
        ),
    )
    assert out_of_hours == AppointmentCreateResult.NO_AVAILABLE_HOURS

    within_unit_hours = await AppointmentService.create(
        test_session,
        _appointment(
            workstation_id,
            worker_id,
            unit_context.creator.id,
            datetime(2026, 1, 15, 5, 30, tzinfo=sao_paulo),
            datetime(2026, 1, 15, 6, tzinfo=sao_paulo),
        ),
    )
    assert within_unit_hours == AppointmentCreateResult.CREATED

    within_summer_hours = await AppointmentService.create(
        test_session,
        _appointment(
            workstation_id,
            worker_id,
            unit_context.creator.id,
            datetime(2026, 7, 16, 4, 30, tzinfo=sao_paulo),
            datetime(2026, 7, 16, 5, tzinfo=sao_paulo),
        ),
    )
    assert within_summer_hours == AppointmentCreateResult.CREATED


@pytest.mark.anyio
async def test_open_exception_extends_weekly_hours_without_a_gap(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    availabilities = await WorkstationAvailabilityService.get_all(
        test_session,
        workstation_id,
        unit_context.creator.id,
    )
    tuesday = next(
        availability
        for availability in availabilities
        if availability.weekday == Weekday.TUESDAY
    )
    await WorkstationAvailabilityService.update(
        test_session,
        workstation_id,
        tuesday.id,
        WeeklyTimeRange(
            weekday=Weekday.TUESDAY,
            start_time=time(12),
            end_time=time(16),
        ),
        unit_context.creator.id,
    )
    exception_start = datetime(2030, 1, 1, 16, tzinfo=UTC)
    await WorkstationExceptionService.create(
        test_session,
        workstation_id,
        WorkstationExceptionInput(
            begin_at=exception_start,
            end_at=datetime(2030, 1, 1, 19, tzinfo=UTC),
            status=WorkstationExceptionStatus.OPEN,
        ),
        unit_context.creator.id,
    )

    appointment_start = datetime(2030, 1, 1, 15, tzinfo=UTC)
    assert await AppointmentService.create(
        test_session,
        _appointment(
            workstation_id,
            appointment_worker_id,
            unit_context.creator.id,
            appointment_start,
            datetime(2030, 1, 1, 17, tzinfo=UTC),
        ),
    ) == AppointmentCreateResult.CREATED


@pytest.mark.anyio
async def test_open_exception_can_overlap_weekly_hours_and_extend_them(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    availabilities = await WorkstationAvailabilityService.get_all(
        test_session,
        workstation_id,
        unit_context.creator.id,
    )
    tuesday = next(
        availability
        for availability in availabilities
        if availability.weekday == Weekday.TUESDAY
    )
    await WorkstationAvailabilityService.update(
        test_session,
        workstation_id,
        tuesday.id,
        WeeklyTimeRange(
            weekday=Weekday.TUESDAY,
            start_time=time(12),
            end_time=time(16),
        ),
        unit_context.creator.id,
    )
    await WorkstationExceptionService.create(
        test_session,
        workstation_id,
        WorkstationExceptionInput(
            begin_at=datetime(2030, 1, 1, 15, 30, tzinfo=UTC),
            end_at=datetime(2030, 1, 1, 19, tzinfo=UTC),
            status=WorkstationExceptionStatus.OPEN,
        ),
        unit_context.creator.id,
    )

    appointment_start = datetime(2030, 1, 1, 15, tzinfo=UTC)
    assert await AppointmentService.create(
        test_session,
        _appointment(
            workstation_id,
            appointment_worker_id,
            unit_context.creator.id,
            appointment_start,
            datetime(2030, 1, 1, 17, tzinfo=UTC),
        ),
    ) == AppointmentCreateResult.CREATED


@pytest.mark.anyio
async def test_open_exception_does_not_bridge_a_positive_gap(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    availabilities = await WorkstationAvailabilityService.get_all(
        test_session,
        workstation_id,
        unit_context.creator.id,
    )
    tuesday = next(
        availability
        for availability in availabilities
        if availability.weekday == Weekday.TUESDAY
    )
    await WorkstationAvailabilityService.update(
        test_session,
        workstation_id,
        tuesday.id,
        WeeklyTimeRange(
            weekday=Weekday.TUESDAY,
            start_time=time(12),
            end_time=time(16),
        ),
        unit_context.creator.id,
    )
    await WorkstationExceptionService.create(
        test_session,
        workstation_id,
        WorkstationExceptionInput(
            begin_at=datetime(2030, 1, 1, 16, 1, tzinfo=UTC),
            end_at=datetime(2030, 1, 1, 19, tzinfo=UTC),
            status=WorkstationExceptionStatus.OPEN,
        ),
        unit_context.creator.id,
    )

    appointment_start = datetime(2030, 1, 1, 15, tzinfo=UTC)
    appointment_end = datetime(2030, 1, 1, 17, tzinfo=UTC)
    assert not await WorkstationService.can_schedule(
        test_session,
        workstation_id,
        appointment_start,
        appointment_end,
    )
    assert await AppointmentService.create(
        test_session,
        _appointment(
            workstation_id,
            appointment_worker_id,
            unit_context.creator.id,
            appointment_start,
            appointment_end,
        ),
    ) == AppointmentCreateResult.NO_AVAILABLE_HOURS


@pytest.mark.anyio
async def test_closed_exception_overrides_weekly_availability(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    closed_start = datetime(2030, 1, 1, 9, tzinfo=UTC)
    closed_end = datetime(2030, 1, 1, 10, tzinfo=UTC)
    await WorkstationExceptionService.create(
        test_session,
        workstation_id,
        WorkstationExceptionInput(
            begin_at=closed_start,
            end_at=closed_end,
            status=WorkstationExceptionStatus.CLOSED,
        ),
        unit_context.creator.id,
    )

    assert not await WorkstationService.can_schedule(
        test_session,
        workstation_id,
        closed_start,
        closed_end,
    )
    assert await AppointmentService.create(
        test_session,
        _appointment(
            workstation_id,
            appointment_worker_id,
            unit_context.creator.id,
            closed_start,
            closed_end,
        ),
    ) == AppointmentCreateResult.NO_AVAILABLE_HOURS


@pytest.mark.anyio
async def test_open_exception_allows_scheduling_without_weekly_availability(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    open_start = datetime(2030, 1, 2, 9, tzinfo=UTC)
    open_end = datetime(2030, 1, 2, 10, tzinfo=UTC)
    await WorkstationExceptionService.create(
        test_session,
        workstation_id,
        WorkstationExceptionInput(
            begin_at=open_start,
            end_at=open_end,
            status=WorkstationExceptionStatus.OPEN,
        ),
        unit_context.creator.id,
    )

    assert await AppointmentService.create(
        test_session,
        _appointment(
            workstation_id,
            appointment_worker_id,
            unit_context.creator.id,
            open_start,
            open_end,
        ),
    ) == AppointmentCreateResult.CREATED


@pytest.mark.anyio
async def test_unit_holiday_blocks_appointments_across_workstations(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    holiday_begin = datetime(2030, 1, 1, 17, tzinfo=UTC)
    holiday_end = datetime(2030, 1, 2, 12, tzinfo=UTC)
    await HolidayService.create(
        test_session,
        unit_context.unit_id,
        HolidayInput(
            name="Unit holiday",
            begin_at=holiday_begin,
            end_at=holiday_end,
        ),
        unit_context.creator.id,
    )

    second_workstation_id = await WorkstationService.create(
        test_session,
        WorkstationAdd(name="Second workstation", unit_id=unit_context.unit_id),
        unit_context.creator.id,
    )
    await WorkstationAvailabilityService.create(
        test_session,
        second_workstation_id,
        WeeklyTimeRange(
            weekday=Weekday.TUESDAY,
            start_time=time(8),
            end_time=time(20),
        ),
        unit_context.creator.id,
    )
    begin_at = datetime(2030, 1, 1, 16, tzinfo=UTC)
    end_at = datetime(2030, 1, 1, 19, tzinfo=UTC)

    assert not await WorkstationService.can_schedule(
        test_session,
        workstation_id,
        begin_at,
        end_at,
    )
    assert await AppointmentService.create(
        test_session,
        _appointment(
            workstation_id,
            appointment_worker_id,
            unit_context.creator.id,
            begin_at,
            end_at,
        ),
    ) == AppointmentCreateResult.NO_AVAILABLE_HOURS
    assert not await WorkstationService.can_schedule(
        test_session,
        second_workstation_id,
        begin_at,
        end_at,
    )


@pytest.mark.anyio
async def test_open_exception_overrides_overlapping_unit_holiday(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    await HolidayService.create(
        test_session,
        unit_context.unit_id,
        HolidayInput(
            name="Unit holiday",
            begin_at=datetime(2030, 1, 1, 17, tzinfo=UTC),
            end_at=datetime(2030, 1, 2, 12, tzinfo=UTC),
        ),
        unit_context.creator.id,
    )
    await WorkstationExceptionService.create(
        test_session,
        workstation_id,
        WorkstationExceptionInput(
            begin_at=datetime(2030, 1, 1, 15, tzinfo=UTC),
            end_at=datetime(2030, 1, 1, 20, tzinfo=UTC),
            status=WorkstationExceptionStatus.OPEN,
        ),
        unit_context.creator.id,
    )
    begin_at = datetime(2030, 1, 1, 16, tzinfo=UTC)
    end_at = datetime(2030, 1, 1, 19, tzinfo=UTC)

    assert await WorkstationService.can_schedule(
        test_session,
        workstation_id,
        begin_at,
        end_at,
    )
    assert await AppointmentService.create(
        test_session,
        _appointment(
            workstation_id,
            appointment_worker_id,
            unit_context.creator.id,
            begin_at,
            end_at,
        ),
    ) == AppointmentCreateResult.CREATED


@pytest.mark.anyio
async def test_open_exception_overrides_only_its_overlapping_holiday_segment(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    holiday_begin = datetime(2030, 1, 1, 17, tzinfo=UTC)
    holiday_end = datetime(2030, 1, 1, 18, 30, tzinfo=UTC)
    await HolidayService.create(
        test_session,
        unit_context.unit_id,
        HolidayInput(
            name="Unit holiday",
            begin_at=holiday_begin,
            end_at=holiday_end,
        ),
        unit_context.creator.id,
    )
    await WorkstationExceptionService.create(
        test_session,
        workstation_id,
        WorkstationExceptionInput(
            begin_at=holiday_begin,
            end_at=holiday_end,
            status=WorkstationExceptionStatus.OPEN,
        ),
        unit_context.creator.id,
    )
    begin_at = datetime(2030, 1, 1, 16, tzinfo=UTC)
    end_at = datetime(2030, 1, 1, 19, tzinfo=UTC)

    assert await WorkstationService.can_schedule(
        test_session,
        workstation_id,
        begin_at,
        end_at,
    )
    assert await AppointmentService.create(
        test_session,
        _appointment(
            workstation_id,
            appointment_worker_id,
            unit_context.creator.id,
            begin_at,
            end_at,
        ),
    ) == AppointmentCreateResult.CREATED


@pytest.mark.anyio
async def test_overlapping_periods_are_allowed_on_different_workstations(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    second_workstation_id = await WorkstationService.create(
        test_session,
        WorkstationAdd(name="Second workstation", unit_id=unit_context.unit_id),
        unit_context.creator.id,
    )
    await WorkstationAvailabilityService.create(
        test_session,
        second_workstation_id,
        WeeklyTimeRange(
            weekday=Weekday.TUESDAY,
            start_time=time(8),
            end_time=time(20),
        ),
        unit_context.creator.id,
    )
    begin_at = datetime(2030, 1, 1, 9, tzinfo=UTC)
    assert await AppointmentService.create(
        test_session,
        _appointment(
            workstation_id,
            appointment_worker_id,
            unit_context.creator.id,
            begin_at,
            begin_at + timedelta(hours=1),
        ),
    )

    assert await WorkstationService.can_schedule(
        test_session,
        second_workstation_id,
        begin_at,
        begin_at + timedelta(hours=1),
    )


@pytest.mark.anyio
async def test_get_appointment_returns_utc_response(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    begin_at = datetime(2030, 1, 1, 9, tzinfo=UTC)
    appointment = Appointment(
        workstation_id=workstation_id,
        worker_id=appointment_worker_id,
        maker_id=unit_context.creator.id,
        period=Range(begin_at, begin_at + timedelta(hours=1), bounds="[)"),
    )
    assert await AppointmentRepository.create(test_session, appointment)

    response = await AppointmentService.get(
        test_session,
        workstation_id,
        appointment.id,
    )

    assert response.begin_at.tzinfo == UTC
    assert response.end_at.tzinfo == UTC
    assert response.made_at.tzinfo == UTC
    with pytest.raises(AppointmentNotFoundError):
        await AppointmentService.get(test_session, workstation_id, UUID(int=0))
    with pytest.raises(AppointmentNotFoundError):
        await AppointmentService.get(test_session, UUID(int=0), appointment.id)


@pytest.mark.anyio
async def test_create_reports_exclusion_conflict_without_breaking_transaction(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    begin_at = datetime(2030, 1, 1, 9, tzinfo=UTC)
    first = _appointment(
        workstation_id,
        appointment_worker_id,
        unit_context.creator.id,
        begin_at,
        begin_at + timedelta(hours=1),
    )
    conflicting = _appointment(
        workstation_id,
        appointment_worker_id,
        unit_context.creator.id,
        begin_at + timedelta(minutes=1),
        begin_at + timedelta(hours=1),
    )

    assert (
        await AppointmentService.create(test_session, first)
        == AppointmentCreateResult.CREATED
    )
    assert (
        await AppointmentService.create(test_session, conflicting)
        == AppointmentCreateResult.APPOINTMENT_OVERLAP
    )
    assert (
        await AppointmentService.create(
            test_session,
            _appointment(
                workstation_id,
                appointment_worker_id,
                unit_context.creator.id,
                begin_at + timedelta(hours=1),
                begin_at + timedelta(hours=2),
            ),
        )
        == AppointmentCreateResult.CREATED
    )


@pytest.mark.anyio
async def test_create_rejects_time_without_weekly_availability(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    begin_at = datetime(2030, 1, 3, 9, tzinfo=UTC)

    result = await AppointmentService.create(
        test_session,
        _appointment(
            workstation_id,
            appointment_worker_id,
            unit_context.creator.id,
            begin_at,
            begin_at + timedelta(hours=1),
        ),
    )

    assert result == AppointmentCreateResult.NO_AVAILABLE_HOURS
    assert await test_session.scalar(select(Appointment)) is None


@pytest.mark.anyio
async def test_appointment_must_fit_inside_one_availability_entry(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    await WorkstationAvailabilityService.create(
        test_session,
        workstation_id,
        WeeklyTimeRange(
            weekday=Weekday.THURSDAY,
            start_time=time(9),
            end_time=time(12),
        ),
        unit_context.creator.id,
    )
    await WorkstationAvailabilityService.create(
        test_session,
        workstation_id,
        WeeklyTimeRange(
            weekday=Weekday.THURSDAY,
            start_time=time(12),
            end_time=time(17),
        ),
        unit_context.creator.id,
    )
    begin_at = datetime(2030, 1, 3, 11, tzinfo=UTC)

    result = await AppointmentService.create(
        test_session,
        _appointment(
            workstation_id,
            appointment_worker_id,
            unit_context.creator.id,
            begin_at,
            begin_at + timedelta(hours=2),
        ),
    )

    assert result == AppointmentCreateResult.NO_AVAILABLE_HOURS
    assert await test_session.scalar(select(Appointment)) is None


@pytest.mark.anyio
async def test_scheduling_conflict_check_reports_hours_and_no_hours(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    covered_period = AppointmentSchemaTranslator.to_range(
        datetime(2030, 1, 1, 9, tzinfo=UTC),
        datetime(2030, 1, 1, 10, tzinfo=UTC),
    )
    uncovered_period = AppointmentSchemaTranslator.to_range(
        datetime(2030, 1, 3, 9, tzinfo=UTC),
        datetime(2030, 1, 3, 10, tzinfo=UTC),
    )

    assert (
        await AppointmentRepository.has_scheduling_conflict(
            test_session,
            workstation_id,
            covered_period,
        )
        == AppointmentSchedulingConflict.OK
    )
    assert (
        await AppointmentRepository.has_scheduling_conflict(
            test_session,
            workstation_id,
            uncovered_period,
        )
        == AppointmentSchedulingConflict.NO_AVAILABLE_HOURS
    )


@pytest.mark.anyio
async def test_get_in_range_returns_all_intersecting_appointments(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    begin_at = datetime(2030, 1, 1, 9, tzinfo=UTC)
    crossing = _appointment(
        workstation_id,
        appointment_worker_id,
        unit_context.creator.id,
        begin_at - timedelta(minutes=30),
        begin_at + timedelta(minutes=30),
    )
    canceled = Appointment(
        workstation_id=workstation_id,
        worker_id=appointment_worker_id,
        maker_id=unit_context.creator.id,
        period=Range(
            begin_at + timedelta(minutes=30),
            begin_at + timedelta(hours=1),
            bounds="[)",
        ),
        status=AppointmentStatus.CANCELLED,
    )
    outside = _appointment(
        workstation_id,
        appointment_worker_id,
        unit_context.creator.id,
        begin_at + timedelta(hours=1),
        begin_at + timedelta(hours=2),
    )

    assert await AppointmentService.create(test_session, crossing)
    assert await AppointmentRepository.create(test_session, canceled)
    assert await AppointmentService.create(test_session, outside)

    results = await AppointmentService.get_in_range(
        test_session,
        workstation_id,
        begin_at,
        begin_at + timedelta(hours=1),
    )

    assert {result.status for result in results} == {
        AppointmentStatus.PENDING,
        AppointmentStatus.CANCELLED,
    }
    assert len(results) == 2
    assert all(result.begin_at.tzinfo == UTC for result in results)


@pytest.mark.anyio
async def test_delete_appointment_returns_whether_it_existed(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    begin_at = datetime(2030, 1, 1, 9, tzinfo=UTC)
    assert await AppointmentService.create(
        test_session,
        _appointment(
            workstation_id,
            appointment_worker_id,
            unit_context.creator.id,
            begin_at,
            begin_at + timedelta(hours=1),
        ),
    )
    appointment = await test_session.scalar(select(Appointment))
    assert appointment is not None

    with pytest.raises(AppointmentNotFoundError):
        await AppointmentService.delete(test_session, UUID(int=0), appointment.id)

    assert await AppointmentService.delete(
        test_session,
        workstation_id,
        appointment.id,
    )
    with pytest.raises(AppointmentNotFoundError):
        await AppointmentService.delete(test_session, workstation_id, appointment.id)


def test_appointment_datetimes_are_normalized_to_utc_and_must_be_aware() -> None:
    offset = timezone(timedelta(hours=3))
    appointment = _appointment(
        UUID(int=1),
        UUID(int=3),
        UUID(int=2),
        datetime(2030, 1, 1, 12, tzinfo=offset),
        datetime(2030, 1, 1, 13, tzinfo=offset),
    )

    assert appointment.begin_at == datetime(2030, 1, 1, 9, tzinfo=UTC)
    assert appointment.end_at == datetime(2030, 1, 1, 10, tzinfo=UTC)
    with pytest.raises(ValidationError):
        _appointment(
            UUID(int=1),
            UUID(int=2),
            UUID(int=3),
            datetime(2030, 1, 1, 9),
            datetime(2030, 1, 1, 10, tzinfo=UTC),
        )
    with pytest.raises(ValidationError):
        _appointment(
            UUID(int=1),
            UUID(int=2),
            UUID(int=3),
            datetime(2030, 1, 1, 10, tzinfo=UTC),
            datetime(2030, 1, 1, 9, tzinfo=UTC),
        )


@pytest.mark.anyio
@pytest.mark.parametrize("authorized_role", ["maker", "assigned_worker", "unit_owner"])
async def test_only_maker_assigned_worker_or_unit_owner_can_cancel(
    authorized_role: str,
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    begin_at = datetime(2030, 1, 1, 9, tzinfo=UTC)
    maker_id = unit_context.outsider.id
    appointment = _appointment(
        workstation_id,
        appointment_worker_id,
        maker_id,
        begin_at,
        begin_at + timedelta(hours=1),
    )
    assert await AppointmentService.create(test_session, appointment)
    persisted = await test_session.scalar(select(Appointment))
    assert persisted is not None
    requester_id = {
        "maker": maker_id,
        "assigned_worker": unit_context.invitee.id,
        "unit_owner": unit_context.creator.id,
    }[authorized_role]

    result = await AppointmentService.cancel(
        test_session,
        workstation_id,
        persisted.id,
        requester_id,
    )

    assert result == AppointmentActionResult.CANCELLED
    assert persisted.status == AppointmentStatus.CANCELLED


@pytest.mark.anyio
async def test_unrelated_user_cannot_cancel_appointment(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    begin_at = datetime(2030, 1, 1, 9, tzinfo=UTC)
    assert await AppointmentService.create(
        test_session,
        _appointment(
            workstation_id,
            appointment_worker_id,
            unit_context.outsider.id,
            begin_at,
            begin_at + timedelta(hours=1),
        ),
    )
    appointment = await test_session.scalar(select(Appointment))
    assert appointment is not None

    result = await AppointmentService.cancel(
        test_session,
        workstation_id,
        appointment.id,
        unit_context.member.id,
    )

    assert result == AppointmentActionResult.FORBIDDEN
    assert appointment.status == AppointmentStatus.PENDING


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("actor_role", "expected"),
    [
        ("assigned_worker", AppointmentActionResult.COMPLETED),
        ("maker", AppointmentActionResult.FORBIDDEN),
        ("unit_owner", AppointmentActionResult.FORBIDDEN),
    ],
)
async def test_only_assigned_worker_can_complete_appointment(
    actor_role: str,
    expected: AppointmentActionResult,
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    begin_at = datetime(2030, 1, 1, 9, tzinfo=UTC)
    maker_id = unit_context.outsider.id
    assert await AppointmentService.create(
        test_session,
        _appointment(
            workstation_id,
            appointment_worker_id,
            maker_id,
            begin_at,
            begin_at + timedelta(hours=1),
        ),
    )
    appointment = await test_session.scalar(select(Appointment))
    assert appointment is not None
    requester_id = {
        "assigned_worker": unit_context.invitee.id,
        "maker": maker_id,
        "unit_owner": unit_context.creator.id,
    }[actor_role]

    result = await AppointmentService.complete(
        test_session,
        workstation_id,
        appointment.id,
        requester_id,
    )

    assert result == expected
    assert appointment.status == (
        AppointmentStatus.SUCCESSFUL
        if expected == AppointmentActionResult.COMPLETED
        else AppointmentStatus.PENDING
    )


@pytest.mark.anyio
async def test_terminal_appointments_report_state_results(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    begin_at = datetime(2030, 1, 1, 9, tzinfo=UTC)
    assert await AppointmentService.create(
        test_session,
        _appointment(
            workstation_id,
            appointment_worker_id,
            unit_context.outsider.id,
            begin_at,
            begin_at + timedelta(hours=1),
        ),
    )
    appointment = await test_session.scalar(select(Appointment))
    assert appointment is not None

    assert (
        await AppointmentService.cancel(
            test_session,
            UUID(int=0),
            appointment.id,
            unit_context.outsider.id,
        )
        == AppointmentActionResult.NOT_FOUND
    )
    assert (
        await AppointmentService.complete(
            test_session,
            UUID(int=0),
            appointment.id,
            unit_context.invitee.id,
        )
        == AppointmentActionResult.NOT_FOUND
    )
    assert appointment.status == AppointmentStatus.PENDING

    assert (
        await AppointmentService.complete(
            test_session,
            workstation_id,
            appointment.id,
            unit_context.invitee.id,
        )
        == AppointmentActionResult.COMPLETED
    )
    assert (
        await AppointmentService.complete(
            test_session,
            workstation_id,
            appointment.id,
            unit_context.invitee.id,
        )
        == AppointmentActionResult.ALREADY_COMPLETED
    )
    assert (
        await AppointmentService.cancel(
            test_session,
            workstation_id,
            appointment.id,
            unit_context.outsider.id,
        )
        == AppointmentActionResult.ALREADY_COMPLETED
    )
    assert (
        await AppointmentService.complete(
            test_session,
            workstation_id,
            UUID(int=0),
            unit_context.invitee.id,
        )
        == AppointmentActionResult.NOT_FOUND
    )
    cancelled_begin = begin_at + timedelta(hours=2)
    assert await AppointmentService.create(
        test_session,
        _appointment(
            workstation_id,
            appointment_worker_id,
            unit_context.outsider.id,
            cancelled_begin,
            cancelled_begin + timedelta(hours=1),
        ),
    )
    cancelled_appointment = await test_session.scalar(
        select(Appointment).where(
            Appointment.status == AppointmentStatus.PENDING,
            Appointment.maker_id == unit_context.outsider.id,
        )
    )
    assert cancelled_appointment is not None
    assert (
        await AppointmentService.cancel(
            test_session,
            workstation_id,
            cancelled_appointment.id,
            unit_context.outsider.id,
        )
        == AppointmentActionResult.CANCELLED
    )
    assert (
        await AppointmentService.cancel(
            test_session,
            workstation_id,
            cancelled_appointment.id,
            unit_context.outsider.id,
        )
        == AppointmentActionResult.ALREADY_CANCELLED
    )
    assert (
        await AppointmentService.complete(
            test_session,
            workstation_id,
            cancelled_appointment.id,
            unit_context.invitee.id,
        )
        == AppointmentActionResult.ALREADY_CANCELLED
    )


@pytest.mark.anyio
async def test_worker_removal_preserves_appointment_history(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    begin_at = datetime(2030, 1, 1, 9, tzinfo=UTC)
    assert await AppointmentService.create(
        test_session,
        _appointment(
            workstation_id,
            appointment_worker_id,
            unit_context.outsider.id,
            begin_at,
            begin_at + timedelta(hours=1),
        ),
    )
    pending = await test_session.scalar(
        select(Appointment).where(Appointment.status == AppointmentStatus.PENDING)
    )
    assert pending is not None
    assert await WorkerService.dismiss(
        test_session,
        workstation_id,
        appointment_worker_id,
        unit_context.invitee.id,
    )
    await test_session.refresh(pending)

    assert pending.worker_id is None
    assert pending.status == AppointmentStatus.PENDING
    assert (
        await AppointmentService.complete(
            test_session,
            workstation_id,
            pending.id,
            unit_context.invitee.id,
        )
        == AppointmentActionResult.FORBIDDEN
    )
    assert (
        await AppointmentService.cancel(
            test_session,
            workstation_id,
            pending.id,
            unit_context.outsider.id,
        )
        == AppointmentActionResult.CANCELLED
    )


@pytest.mark.anyio
async def test_create_reports_worker_missing_from_appointment_workstation(
    test_session: AsyncSession,
    unit_context: WorkstationContext,
    workstation_id: UUID,
    appointment_worker_id: UUID,
) -> None:
    another_workstation_id = await WorkstationService.create(
        test_session,
        WorkstationAdd(name="Another workstation", unit_id=unit_context.unit_id),
        unit_context.creator.id,
    )
    another_worker_id = await WorkerService.hire(
        test_session,
        another_workstation_id,
        unit_context.outsider.id,
        unit_context.creator.id,
    )
    assert another_worker_id is not None
    begin_at = datetime(2030, 1, 1, 9, tzinfo=UTC)
    result = await AppointmentService.create(
        test_session,
        _appointment(
            workstation_id,
            another_worker_id,
            unit_context.creator.id,
            begin_at,
            begin_at + timedelta(hours=1),
        ),
    )

    assert result == AppointmentCreateResult.WORKER_NOT_FOUND
    assert await test_session.scalar(select(Appointment)) is None
