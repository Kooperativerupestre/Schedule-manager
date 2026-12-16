import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from uuid import UUID

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from schedule_manager.base_model import Base
from schedule_manager.business.model import Business
from schedule_manager.business.schemas import BusinessAdd
from schedule_manager.business.service import BusinessService
from schedule_manager.core.countries import Country
from schedule_manager.core.weekly_recurrence import Weekday, WeeklyTimeRange
from schedule_manager.settings import settings
from schedule_manager.unit.holidays.schemas import HolidayInput
from schedule_manager.unit.holidays.service import HolidayService
from schedule_manager.unit.schemas import UnitAdd
from schedule_manager.unit.service import UnitService
from schedule_manager.user.model import User
from schedule_manager.workstation.appointments.model import (
    Appointment,
    AppointmentStatus,
)
from schedule_manager.workstation.appointments.results import (
    AppointmentCreateResult,
)
from schedule_manager.workstation.appointments.schemas import (
    AppointmentActionResult,
    AppointmentAdd,
)
from schedule_manager.workstation.appointments.service import AppointmentService
from schedule_manager.workstation.availability.service import (
    WorkstationAvailabilityService,
)
from schedule_manager.workstation.exceptions.errors import (
    WorkstationExceptionConflictError,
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
from schedule_manager.workstation.workers.service import WorkerService

CONCURRENT_REQUESTS = 24


@dataclass
class AppointmentConcurrencyContext:
    engine: AsyncEngine
    sessions: async_sessionmaker[AsyncSession]
    business_id: UUID
    unit_id: UUID
    workstation_id: UUID
    maker_id: UUID
    worker_id: UUID
    tuesday_availability_id: UUID


@pytest.fixture
async def appointment_concurrency_context() -> AsyncIterator[
    AppointmentConcurrencyContext
]:
    engine = create_async_engine(
        settings.database_url.set(database=settings.postgres_test_db),
        pool_size=CONCURRENT_REQUESTS,
        max_overflow=0,
    )
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    context: AppointmentConcurrencyContext | None = None

    try:
        async with engine.begin() as connection:
            await connection.exec_driver_sql(
                "CREATE EXTENSION IF NOT EXISTS btree_gist"
            )
            await connection.run_sync(Base.metadata.create_all)

        async with sessions.begin() as session:
            maker = User(name="Appointment concurrency owner")
            session.add(maker)
            await session.flush()
            business_id = await BusinessService.create(
                session,
                BusinessAdd(name="Appointment concurrency business"),
                maker.id,
            )
            unit_id = await UnitService.create(
                session,
                UnitAdd(
                    name="Appointment concurrency unit",
                    business_id=business_id,
                    timezone="America/Sao_Paulo",
                    country_code=Country.BRAZIL,
                ),
                maker.id,
            )
            assert await UnitService.assign_owner(
                session,
                unit_id,
                maker.id,
                maker.id,
            )
            workstation_id = await WorkstationService.create(
                session,
                WorkstationAdd(
                    name="Appointment concurrency workstation", unit_id=unit_id
                ),
                maker.id,
            )
            worker_id = await WorkerService.hire(
                session,
                workstation_id,
                maker.id,
                maker.id,
            )
            assert worker_id is not None
            availability = await WorkstationAvailabilityService.create(
                session,
                workstation_id,
                WeeklyTimeRange(
                    weekday=Weekday.TUESDAY,
                    start_time=time(8),
                    end_time=time(20),
                ),
                maker.id,
            )
            await WorkstationAvailabilityService.create(
                session,
                workstation_id,
                WeeklyTimeRange(
                    weekday=Weekday.WEDNESDAY,
                    start_time=time(8),
                    end_time=time(20),
                ),
                maker.id,
            )
            context = AppointmentConcurrencyContext(
                engine=engine,
                sessions=sessions,
                business_id=business_id,
                unit_id=unit_id,
                workstation_id=workstation_id,
                maker_id=maker.id,
                worker_id=worker_id,
                tuesday_availability_id=availability.id,
            )

        yield context
    finally:
        if context is not None:
            async with sessions.begin() as session:
                await session.execute(
                    delete(Business).where(Business.id == context.business_id)
                )
                await session.execute(delete(User).where(User.id == context.maker_id))
        await engine.dispose()


@pytest.mark.anyio
async def test_simultaneous_overlapping_requests_create_only_one_appointment(
    appointment_concurrency_context: AppointmentConcurrencyContext,
) -> None:
    context = appointment_concurrency_context
    begin_at = datetime(2030, 1, 1, 9, tzinfo=UTC)
    barrier = asyncio.Barrier(CONCURRENT_REQUESTS + 1)

    async def create_simultaneously() -> tuple[AppointmentCreateResult, int]:
        async with context.sessions() as session:
            await barrier.wait()
            backend_pid = await session.scalar(select(func.pg_backend_pid()))
            if backend_pid is None:
                raise RuntimeError("PostgreSQL did not return a backend PID.")
            created = await AppointmentService.create(
                session,
                AppointmentAdd(
                    workstation_id=context.workstation_id,
                    worker_id=context.worker_id,
                    maker_id=context.maker_id,
                    begin_at=begin_at,
                    end_at=begin_at + timedelta(hours=1),
                ),
            )
            await session.commit()
            return created, backend_pid

    tasks = [
        asyncio.create_task(create_simultaneously()) for _ in range(CONCURRENT_REQUESTS)
    ]
    await barrier.wait()
    outcomes = await asyncio.gather(*tasks)

    assert sum(
        result == AppointmentCreateResult.CREATED for result, _ in outcomes
    ) == 1
    assert sum(
        result == AppointmentCreateResult.APPOINTMENT_OVERLAP
        for result, _ in outcomes
    ) == CONCURRENT_REQUESTS - 1
    assert len({pid for _, pid in outcomes}) > 1

    async with context.sessions() as session:
        appointments = await AppointmentService.get_in_range(
            session,
            context.workstation_id,
            begin_at,
            begin_at + timedelta(hours=1),
        )
    assert len(appointments) == 1


@pytest.mark.anyio
async def test_simultaneous_non_overlapping_appointments_all_succeed(
    appointment_concurrency_context: AppointmentConcurrencyContext,
) -> None:
    context = appointment_concurrency_context
    begin_at = datetime(2030, 1, 1, 8, tzinfo=UTC)
    barrier = asyncio.Barrier(CONCURRENT_REQUESTS + 1)

    async def create_in_distinct_slot(index: int) -> tuple[AppointmentCreateResult, int]:
        async with context.sessions() as session:
            await barrier.wait()
            backend_pid = await session.scalar(select(func.pg_backend_pid()))
            if backend_pid is None:
                raise RuntimeError("PostgreSQL did not return a backend PID.")
            start = begin_at + timedelta(minutes=15 * index)
            result = await AppointmentService.create(
                session,
                AppointmentAdd(
                    workstation_id=context.workstation_id,
                    worker_id=context.worker_id,
                    maker_id=context.maker_id,
                    begin_at=start,
                    end_at=start + timedelta(minutes=15),
                ),
            )
            await session.commit()
            return result, backend_pid

    tasks = [
        asyncio.create_task(create_in_distinct_slot(index))
        for index in range(CONCURRENT_REQUESTS)
    ]
    await barrier.wait()
    outcomes = await asyncio.gather(*tasks)

    assert all(
        result == AppointmentCreateResult.CREATED for result, _ in outcomes
    )
    assert len({pid for _, pid in outcomes}) > 1

    async with context.sessions() as session:
        appointments = await AppointmentService.get_in_range(
            session,
            context.workstation_id,
            begin_at,
            begin_at + timedelta(hours=6),
        )
    assert len(appointments) == CONCURRENT_REQUESTS


@pytest.mark.anyio
async def test_simultaneous_appointments_are_blocked_by_unit_holiday(
    appointment_concurrency_context: AppointmentConcurrencyContext,
) -> None:
    context = appointment_concurrency_context
    begin_at = datetime(2030, 1, 1, 9, tzinfo=UTC)
    async with context.sessions.begin() as session:
        await HolidayService.create(
            session,
            context.unit_id,
            HolidayInput(
                name="Unit holiday",
                begin_at=begin_at,
                end_at=begin_at + timedelta(hours=1),
            ),
            context.maker_id,
        )

    barrier = asyncio.Barrier(CONCURRENT_REQUESTS + 1)

    async def create_during_holiday() -> tuple[AppointmentCreateResult, int]:
        async with context.sessions() as session:
            await barrier.wait()
            backend_pid = await session.scalar(select(func.pg_backend_pid()))
            if backend_pid is None:
                raise RuntimeError("PostgreSQL did not return a backend PID.")
            result = await AppointmentService.create(
                session,
                AppointmentAdd(
                    workstation_id=context.workstation_id,
                    worker_id=context.worker_id,
                    maker_id=context.maker_id,
                    begin_at=begin_at,
                    end_at=begin_at + timedelta(hours=1),
                ),
            )
            await session.commit()
            return result, backend_pid

    tasks = [
        asyncio.create_task(create_during_holiday())
        for _ in range(CONCURRENT_REQUESTS)
    ]
    await barrier.wait()
    outcomes = await asyncio.gather(*tasks)

    assert all(
        result == AppointmentCreateResult.NO_AVAILABLE_HOURS
        for result, _ in outcomes
    )
    assert len({pid for _, pid in outcomes}) > 1
    async with context.sessions() as session:
        appointment_count = await session.scalar(
            select(func.count())
            .select_from(Appointment)
            .where(Appointment.workstation_id == context.workstation_id)
        )
    assert appointment_count == 0


@pytest.mark.anyio
async def test_appointment_waits_for_in_progress_unit_holiday_creation(
    appointment_concurrency_context: AppointmentConcurrencyContext,
) -> None:
    context = appointment_concurrency_context
    begin_at = datetime(2030, 1, 1, 9, tzinfo=UTC)
    holiday_created = asyncio.Event()
    commit_holiday = asyncio.Event()
    appointment_backend_pid: asyncio.Future[int] = (
        asyncio.get_running_loop().create_future()
    )

    async def create_and_hold_holiday() -> None:
        async with context.sessions() as session:
            await HolidayService.create(
                session,
                context.unit_id,
                HolidayInput(
                    name="Unit holiday",
                    begin_at=begin_at,
                    end_at=begin_at + timedelta(hours=1),
                ),
                context.maker_id,
            )
            holiday_created.set()
            await commit_holiday.wait()
            await session.commit()

    async def create_appointment() -> AppointmentCreateResult:
        await holiday_created.wait()
        async with context.sessions() as session:
            backend_pid = await session.scalar(select(func.pg_backend_pid()))
            if backend_pid is None:
                raise RuntimeError("PostgreSQL did not return a backend PID.")
            appointment_backend_pid.set_result(backend_pid)
            result = await AppointmentService.create(
                session,
                AppointmentAdd(
                    workstation_id=context.workstation_id,
                    worker_id=context.worker_id,
                    maker_id=context.maker_id,
                    begin_at=begin_at,
                    end_at=begin_at + timedelta(hours=1),
                ),
            )
            await session.commit()
            return result

    async def wait_until_blocked(backend_pid: int) -> None:
        deadline = asyncio.get_running_loop().time() + 5
        while asyncio.get_running_loop().time() < deadline:
            async with context.sessions() as monitor_session:
                blockers = await monitor_session.scalar(
                    select(func.pg_blocking_pids(backend_pid))
                )
            if blockers:
                return
            await asyncio.sleep(0.01)
        raise AssertionError("Appointment scheduling did not wait for the holiday.")

    holiday_task = asyncio.create_task(create_and_hold_holiday())
    await asyncio.wait_for(holiday_created.wait(), timeout=5)
    appointment_task = asyncio.create_task(create_appointment())

    try:
        backend_pid = await asyncio.wait_for(appointment_backend_pid, timeout=5)
        await wait_until_blocked(backend_pid)
        assert not appointment_task.done()
    finally:
        commit_holiday.set()

    await asyncio.wait_for(
        asyncio.gather(holiday_task, appointment_task),
        timeout=10,
    )
    assert appointment_task.result() == AppointmentCreateResult.NO_AVAILABLE_HOURS


@pytest.mark.anyio
async def test_availability_update_waits_for_in_progress_appointment_scheduling(
    appointment_concurrency_context: AppointmentConcurrencyContext,
) -> None:
    context = appointment_concurrency_context
    begin_at = datetime(2030, 1, 1, 9, tzinfo=UTC)
    appointment_checked = asyncio.Event()
    commit_appointment = asyncio.Event()
    update_backend_pid: asyncio.Future[int] = (
        asyncio.get_running_loop().create_future()
    )

    async def create_and_hold_transaction() -> None:
        async with context.sessions() as session:
            result = await AppointmentService.create(
                session,
                AppointmentAdd(
                    workstation_id=context.workstation_id,
                    worker_id=context.worker_id,
                    maker_id=context.maker_id,
                    begin_at=begin_at,
                    end_at=begin_at + timedelta(hours=1),
                ),
            )
            if result != AppointmentCreateResult.CREATED:
                raise AssertionError(f"Unexpected appointment result: {result}")
            appointment_checked.set()
            await commit_appointment.wait()
            await session.commit()

    async def update_availability() -> None:
        async with context.sessions() as session:
            backend_pid = await session.scalar(select(func.pg_backend_pid()))
            if backend_pid is None:
                raise RuntimeError("PostgreSQL did not return a backend PID.")
            update_backend_pid.set_result(backend_pid)
            await WorkstationAvailabilityService.update(
                session,
                context.workstation_id,
                context.tuesday_availability_id,
                WeeklyTimeRange(
                    weekday=Weekday.TUESDAY,
                    start_time=time(10),
                    end_time=time(20),
                ),
                context.maker_id,
            )
            await session.commit()

    async def wait_until_blocked(backend_pid: int) -> None:
        deadline = asyncio.get_running_loop().time() + 5
        while asyncio.get_running_loop().time() < deadline:
            async with context.sessions() as monitor_session:
                blockers = await monitor_session.scalar(
                    select(func.pg_blocking_pids(backend_pid))
                )
            if blockers:
                return
            await asyncio.sleep(0.01)
        raise AssertionError("Availability update did not wait for the row lock.")

    create_task = asyncio.create_task(create_and_hold_transaction())
    await asyncio.wait_for(appointment_checked.wait(), timeout=5)
    update_task = asyncio.create_task(update_availability())

    try:
        backend_pid = await asyncio.wait_for(update_backend_pid, timeout=5)
        await wait_until_blocked(backend_pid)
        assert not update_task.done()
    finally:
        commit_appointment.set()

    await asyncio.wait_for(
        asyncio.gather(create_task, update_task),
        timeout=10,
    )

    async with context.sessions() as session:
        updated_availability = await WorkstationAvailabilityService.get(
            session,
            context.workstation_id,
            context.tuesday_availability_id,
            context.maker_id,
        )
    assert updated_availability.start_time == time(10)

    async with context.sessions() as session:
        appointments = await AppointmentService.get_in_range(
            session,
            context.workstation_id,
            begin_at,
            begin_at + timedelta(hours=1),
        )
    assert len(appointments) == 1


@pytest.mark.anyio
async def test_exception_create_waits_for_in_progress_appointment_scheduling(
    appointment_concurrency_context: AppointmentConcurrencyContext,
) -> None:
    context = appointment_concurrency_context
    begin_at = datetime(2030, 1, 1, 9, tzinfo=UTC)
    appointment_checked = asyncio.Event()
    commit_appointment = asyncio.Event()
    exception_backend_pid: asyncio.Future[int] = (
        asyncio.get_running_loop().create_future()
    )

    async def create_and_hold_appointment() -> None:
        async with context.sessions() as session:
            result = await AppointmentService.create(
                session,
                AppointmentAdd(
                    workstation_id=context.workstation_id,
                    worker_id=context.worker_id,
                    maker_id=context.maker_id,
                    begin_at=begin_at,
                    end_at=begin_at + timedelta(hours=1),
                ),
            )
            if result != AppointmentCreateResult.CREATED:
                raise AssertionError(f"Unexpected appointment result: {result}")
            appointment_checked.set()
            await commit_appointment.wait()
            await session.commit()

    async def create_closed_exception() -> None:
        async with context.sessions() as session:
            backend_pid = await session.scalar(select(func.pg_backend_pid()))
            if backend_pid is None:
                raise RuntimeError("PostgreSQL did not return a backend PID.")
            exception_backend_pid.set_result(backend_pid)
            await WorkstationExceptionService.create(
                session,
                context.workstation_id,
                WorkstationExceptionInput(
                    begin_at=begin_at,
                    end_at=begin_at + timedelta(hours=1),
                    status=WorkstationExceptionStatus.CLOSED,
                ),
                context.maker_id,
            )
            await session.commit()

    async def wait_until_blocked(backend_pid: int) -> None:
        deadline = asyncio.get_running_loop().time() + 5
        while asyncio.get_running_loop().time() < deadline:
            async with context.sessions() as monitor_session:
                blockers = await monitor_session.scalar(
                    select(func.pg_blocking_pids(backend_pid))
                )
            if blockers:
                return
            await asyncio.sleep(0.01)
        raise AssertionError("Exception write did not wait for scheduling.")

    appointment_task = asyncio.create_task(create_and_hold_appointment())
    await asyncio.wait_for(appointment_checked.wait(), timeout=5)
    exception_task = asyncio.create_task(create_closed_exception())

    try:
        backend_pid = await asyncio.wait_for(exception_backend_pid, timeout=5)
        await wait_until_blocked(backend_pid)
        assert not exception_task.done()
    finally:
        commit_appointment.set()

    await asyncio.wait_for(
        asyncio.gather(appointment_task, exception_task),
        timeout=10,
    )

    async with context.sessions() as session:
        exception = await session.scalar(
            select(WorkstationException).where(
                WorkstationException.workstation_id == context.workstation_id
            )
        )
    assert exception is not None
    assert exception.status == WorkstationExceptionStatus.CLOSED


@pytest.mark.anyio
async def test_concurrent_overlapping_exception_creates_keep_one_interval(
    appointment_concurrency_context: AppointmentConcurrencyContext,
) -> None:
    context = appointment_concurrency_context
    begin_at = datetime(2030, 1, 1, 9, tzinfo=UTC)
    barrier = asyncio.Barrier(CONCURRENT_REQUESTS + 1)

    async def create_same_exception() -> tuple[bool, int]:
        async with context.sessions() as session:
            await barrier.wait()
            backend_pid = await session.scalar(select(func.pg_backend_pid()))
            if backend_pid is None:
                raise RuntimeError("PostgreSQL did not return a backend PID.")
            try:
                await WorkstationExceptionService.create(
                    session,
                    context.workstation_id,
                    WorkstationExceptionInput(
                        begin_at=begin_at,
                        end_at=begin_at + timedelta(hours=1),
                        status=WorkstationExceptionStatus.OPEN,
                    ),
                    context.maker_id,
                )
            except WorkstationExceptionConflictError:
                await session.commit()
                return False, backend_pid
            await session.commit()
            return True, backend_pid

    tasks = [
        asyncio.create_task(create_same_exception())
        for _ in range(CONCURRENT_REQUESTS)
    ]
    await barrier.wait()
    outcomes = await asyncio.gather(*tasks)

    assert sum(created for created, _ in outcomes) == 1
    assert len({pid for _, pid in outcomes}) > 1
    async with context.sessions() as session:
        count = await session.scalar(
            select(func.count())
            .select_from(WorkstationException)
            .where(WorkstationException.workstation_id == context.workstation_id)
        )
    assert count == 1


@pytest.mark.anyio
async def test_cancel_reports_latest_status_after_concurrent_completion(
    appointment_concurrency_context: AppointmentConcurrencyContext,
) -> None:
    context = appointment_concurrency_context
    begin_at = datetime(2030, 1, 2, 9, tzinfo=UTC)
    async with context.sessions.begin() as session:
        assert await AppointmentService.create(
            session,
            AppointmentAdd(
                workstation_id=context.workstation_id,
                worker_id=context.worker_id,
                maker_id=context.maker_id,
                begin_at=begin_at,
                end_at=begin_at + timedelta(hours=1),
            ),
        )
        appointment = await session.scalar(select(Appointment))
        if appointment is None:
            raise RuntimeError("Appointment was not persisted.")
        appointment_id = appointment.id

    async with context.sessions() as cancel_session:
        stale_appointment = await cancel_session.scalar(
            select(Appointment).where(Appointment.id == appointment_id)
        )
        if stale_appointment is None:
            raise RuntimeError("Appointment was not persisted.")
        assert stale_appointment.status == AppointmentStatus.PENDING

        async with context.sessions() as complete_session:
            complete_result = await AppointmentService.complete(
                complete_session,
                context.workstation_id,
                appointment_id,
                context.maker_id,
            )
            await complete_session.commit()
        assert complete_result == AppointmentActionResult.COMPLETED

        cancel_result = await AppointmentService.cancel(
            cancel_session,
            context.workstation_id,
            appointment_id,
            context.maker_id,
        )
        await cancel_session.commit()

    assert cancel_result == AppointmentActionResult.ALREADY_COMPLETED
    async with context.sessions() as session:
        status = await session.scalar(
            select(Appointment.status).where(Appointment.id == appointment_id)
        )
    assert status == AppointmentStatus.SUCCESSFUL


@pytest.mark.anyio
async def test_simultaneous_cancel_and_complete_allow_only_one_pending_transition(
    appointment_concurrency_context: AppointmentConcurrencyContext,
) -> None:
    context = appointment_concurrency_context
    begin_at = datetime(2030, 1, 2, 9, tzinfo=UTC)
    async with context.sessions.begin() as session:
        assert await AppointmentService.create(
            session,
            AppointmentAdd(
                workstation_id=context.workstation_id,
                worker_id=context.worker_id,
                maker_id=context.maker_id,
                begin_at=begin_at,
                end_at=begin_at + timedelta(hours=1),
            ),
        )
        appointment = await session.scalar(select(Appointment))
        if appointment is None:
            raise RuntimeError("Appointment was not persisted.")
        appointment_id = appointment.id

    barrier = asyncio.Barrier(3)

    async def cancel() -> tuple[AppointmentActionResult, int]:
        async with context.sessions() as session:
            await barrier.wait()
            pid = await session.scalar(select(func.pg_backend_pid()))
            if pid is None:
                raise RuntimeError("PostgreSQL did not return a backend PID.")
            result = await AppointmentService.cancel(
                session,
                context.workstation_id,
                appointment_id,
                context.maker_id,
            )
            await session.commit()
            return result, pid

    async def complete() -> tuple[AppointmentActionResult, int]:
        async with context.sessions() as session:
            await barrier.wait()
            pid = await session.scalar(select(func.pg_backend_pid()))
            if pid is None:
                raise RuntimeError("PostgreSQL did not return a backend PID.")
            result = await AppointmentService.complete(
                session,
                context.workstation_id,
                appointment_id,
                context.maker_id,
            )
            await session.commit()
            return result, pid

    cancel_task = asyncio.create_task(cancel())
    complete_task = asyncio.create_task(complete())
    await barrier.wait()
    cancel_result, complete_result = await asyncio.gather(cancel_task, complete_task)

    assert cancel_result[0] in {
        AppointmentActionResult.CANCELLED,
        AppointmentActionResult.ALREADY_COMPLETED,
    }
    assert complete_result[0] in {
        AppointmentActionResult.COMPLETED,
        AppointmentActionResult.ALREADY_CANCELLED,
    }
    assert len({cancel_result[1], complete_result[1]}) == 2
    assert (cancel_result[0] == AppointmentActionResult.CANCELLED) != (
        complete_result[0] == AppointmentActionResult.COMPLETED
    )
