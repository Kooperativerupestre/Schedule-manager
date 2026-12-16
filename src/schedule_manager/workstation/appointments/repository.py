from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from schedule_manager.unit.holidays.model import Holiday
from schedule_manager.unit.repository import UnitRepository
from schedule_manager.unit.service import UnitService
from schedule_manager.workstation.appointments.model import (
    Appointment,
    AppointmentStatus,
)
from schedule_manager.workstation.appointments.results import (
    AppointmentCreateResult,
    AppointmentSchedulingConflict,
)
from schedule_manager.workstation.availability.model import (
    WorkstationAvailability,
)
from schedule_manager.workstation.exceptions.model import (
    WorkstationException,
    WorkstationExceptionStatus,
)
from schedule_manager.workstation.repository import WorkstationRepository


class AppointmentRepository:
    @staticmethod
    async def get(
        session: AsyncSession,
        appointment_id: UUID,
    ) -> Appointment | None:
        return await session.scalar(
            select(Appointment).where(Appointment.id == appointment_id)
        )

    @staticmethod
    async def get_status(
        session: AsyncSession,
        appointment_id: UUID,
    ) -> AppointmentStatus | None:
        return await session.scalar(
            select(Appointment.status).where(Appointment.id == appointment_id)
        )

    @staticmethod
    async def get_in_range(
        session: AsyncSession,
        workstation_id: UUID,
        period: Range[datetime],
    ) -> list[Appointment]:
        result = await session.scalars(
            select(Appointment)
            .where(
                Appointment.workstation_id == workstation_id,
                Appointment.period.op("&&")(period),
            )
            .order_by(Appointment.period)
        )
        return list(result)

    @staticmethod
    async def has_overlap(
        session: AsyncSession,
        workstation_id: UUID,
        period: Range[datetime],
    ) -> bool:
        statement = select(
            select(Appointment.id)
            .where(
                Appointment.workstation_id == workstation_id,
                Appointment.period.op("&&")(period),
                Appointment.status != AppointmentStatus.CANCELLED,
            )
            .exists()
        )
        return bool(await session.scalar(statement))

    @staticmethod
    async def has_scheduling_conflict(
        session: AsyncSession,
        workstation_id: UUID,
        period: Range[datetime],
    ) -> AppointmentSchedulingConflict:
        """Check effective hours while coordinating schedule mutations.

        The unit row serializes this check with holiday writes, and the
        workstation row does the same for availability and exception writes.
        Closed exceptions override weekly hours and holidays. Open exceptions
        override holidays for the parts of a booking they cover.
        Appointment overlaps are left to the exclusion constraint on insert.
        """
        workstation = await WorkstationRepository.get(
            session,
            workstation_id,
        )
        if workstation is None:
            return AppointmentSchedulingConflict.NO_AVAILABLE_HOURS
        unit = await UnitRepository.get_for_update(session, workstation.unit_id)
        if unit is None:
            return AppointmentSchedulingConflict.NO_AVAILABLE_HOURS
        workstation = await WorkstationRepository.get_for_update(
            session,
            workstation_id,
        )
        if workstation is None:
            return AppointmentSchedulingConflict.NO_AVAILABLE_HOURS

        availability = await session.scalars(
            select(WorkstationAvailability)
            .where(WorkstationAvailability.workstation_id == workstation_id)
            .with_for_update()
        )
        entries = list(availability)
        exceptions = await session.scalars(
            select(WorkstationException)
            .where(WorkstationException.workstation_id == workstation_id)
            .with_for_update()
        )
        exception_entries = list(exceptions)
        begin_at = period.lower
        end_at = period.upper
        if begin_at is None or end_at is None:
            raise ValueError("Appointment periods must be finite.")

        begin_at = begin_at.astimezone(UTC)
        end_at = end_at.astimezone(UTC)
        local_begin_at = UnitService.convert_utc_to_unit_timezone(begin_at, unit)
        local_end_at = UnitService.convert_utc_to_unit_timezone(end_at, unit)
        unit_timezone = local_begin_at.tzinfo
        if unit_timezone is None:
            raise ValueError("Unit timezone conversion must return aware datetimes.")

        if any(
            exception.status == WorkstationExceptionStatus.CLOSED
            and exception.period.lower is not None
            and exception.period.upper is not None
            and exception.period.lower < end_at
            and exception.period.upper > begin_at
            for exception in exception_entries
        ):
            return AppointmentSchedulingConflict.NO_AVAILABLE_HOURS

        open_exception_ranges: list[tuple[datetime, datetime]] = []
        for exception in exception_entries:
            if exception.status != WorkstationExceptionStatus.OPEN:
                continue
            exception_begin = exception.period.lower
            exception_end = exception.period.upper
            if exception_begin is None or exception_end is None:
                raise ValueError("Workstation exception periods must be finite.")
            open_exception_ranges.append(
                (exception_begin.astimezone(UTC), exception_end.astimezone(UTC))
            )

        if any(
            exception_begin <= begin_at and end_at <= exception_end
            for exception_begin, exception_end in open_exception_ranges
        ):
            return AppointmentSchedulingConflict.OK

        holiday_periods = await session.scalars(
            select(Holiday.period).where(
                Holiday.unit_id == workstation.unit_id,
                Holiday.period.op("&&")(period),
            )
        )
        for holiday_period in holiday_periods:
            holiday_begin = holiday_period.lower
            holiday_end = holiday_period.upper
            if holiday_begin is None or holiday_end is None:
                raise ValueError("Holiday periods must be finite.")
            overlap_begin = max(begin_at, holiday_begin.astimezone(UTC))
            overlap_end = min(end_at, holiday_end.astimezone(UTC))
            if not AppointmentRepository._is_covered_by_intervals(
                overlap_begin,
                overlap_end,
                open_exception_ranges,
            ):
                return AppointmentSchedulingConflict.NO_AVAILABLE_HOURS

        if local_begin_at.date() != local_end_at.date():
            return AppointmentSchedulingConflict.NO_AVAILABLE_HOURS

        for entry in entries:
            available_begin = entry.period.lower
            available_end = entry.period.upper
            if available_begin is None or available_end is None:
                raise ValueError("Weekly availability periods must be finite.")

            if available_begin.weekday() != local_begin_at.weekday():
                continue

            actual_available_begin = datetime.combine(
                local_begin_at.date(),
                available_begin.time(),
                tzinfo=unit_timezone,
            ).astimezone(UTC)
            actual_available_end = datetime.combine(
                local_begin_at.date(),
                available_end.time(),
                tzinfo=unit_timezone,
            ).astimezone(UTC)
            matching_exceptions = sorted(
                (
                    (exception_begin, exception_end)
                    for exception_begin, exception_end in open_exception_ranges
                    if UnitService.convert_utc_to_unit_timezone(
                        exception_begin,
                        unit,
                    ).date()
                    == local_begin_at.date()
                ),
                key=lambda interval: interval[0],
            )
            changed = True
            while changed:
                changed = False
                for exception_begin, exception_end in matching_exceptions:
                    if (
                        exception_begin < actual_available_begin
                        and exception_end >= actual_available_begin
                    ):
                        actual_available_begin = exception_begin
                        changed = True
                    if (
                        exception_begin <= actual_available_end
                        and exception_end > actual_available_end
                    ):
                        actual_available_end = exception_end
                        changed = True
            if begin_at >= actual_available_begin and end_at <= actual_available_end:
                return AppointmentSchedulingConflict.OK

        return AppointmentSchedulingConflict.NO_AVAILABLE_HOURS

    @staticmethod
    def _is_covered_by_intervals(
        begin_at: datetime,
        end_at: datetime,
        intervals: list[tuple[datetime, datetime]],
    ) -> bool:
        cursor = begin_at
        for interval_begin, interval_end in sorted(intervals):
            if interval_end <= cursor:
                continue
            if interval_begin > cursor:
                return False
            cursor = max(cursor, interval_end)
            if cursor >= end_at:
                return True
        return False

    @staticmethod
    async def create(
        session: AsyncSession,
        appointment: Appointment,
    ) -> AppointmentCreateResult:
        """Insert an appointment and classify database-validated outcomes.

        The composite worker/workstation foreign key makes a separate worker
        lookup unnecessary and avoids a race between checking and inserting.
        """
        try:
            async with session.begin_nested():
                session.add(appointment)
                await session.flush()
        except IntegrityError as error:
            diagnostic = getattr(error.orig, "diag", None)
            constraint_name = getattr(diagnostic, "constraint_name", None)
            if constraint_name == "no_overlapping_appointments":
                return AppointmentCreateResult.APPOINTMENT_OVERLAP
            if constraint_name == "appointment_worker_workstation_fkey":
                return AppointmentCreateResult.WORKER_NOT_FOUND
            raise
        return AppointmentCreateResult.CREATED

    @staticmethod
    async def delete(
        session: AsyncSession,
        appointment_id: UUID,
        workstation_id: UUID,
    ) -> bool:
        statement = (
            delete(Appointment)
            .where(
                Appointment.id == appointment_id,
                Appointment.workstation_id == workstation_id,
            )
            .returning(Appointment.id)
        )
        result = await session.execute(statement)
        return result.scalar_one_or_none() is not None

    @staticmethod
    async def set_status_if_pending(
        session: AsyncSession,
        appointment_id: UUID,
        status: AppointmentStatus,
    ) -> bool:
        statement = (
            update(Appointment)
            .where(
                Appointment.id == appointment_id,
                Appointment.status == AppointmentStatus.PENDING,
            )
            .values(status=status)
            .returning(Appointment.id)
            .execution_options(synchronize_session="fetch")
        )
        result = await session.execute(statement)
        return result.scalar_one_or_none() is not None
