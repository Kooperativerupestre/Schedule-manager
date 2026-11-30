from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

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
        """Check weekly coverage while locking its rows through transaction end.

        This intentionally does not query appointments for overlap; the
        appointment exclusion constraint decides that atomically on insert.
        """
        availability = await session.scalars(
            select(WorkstationAvailability)
            .where(WorkstationAvailability.workstation_id == workstation_id)
            .with_for_update()
        )
        entries = list(availability)
        begin_at = period.lower
        end_at = period.upper
        if begin_at is None or end_at is None:
            raise ValueError("Appointment periods must be finite.")

        begin_at = begin_at.astimezone(UTC)
        end_at = end_at.astimezone(UTC)
        if begin_at.date() != end_at.date():
            return AppointmentSchedulingConflict.NO_AVAILABLE_HOURS

        for entry in entries:
            available_begin = entry.period.lower
            available_end = entry.period.upper
            if available_begin is None or available_end is None:
                raise ValueError("Weekly availability periods must be finite.")

            available_begin = available_begin.astimezone(UTC)
            available_end = available_end.astimezone(UTC)
            if available_begin.weekday() != begin_at.weekday():
                continue

            actual_available_begin = datetime.combine(
                begin_at.date(),
                available_begin.timetz().replace(tzinfo=None),
                UTC,
            )
            actual_available_end = datetime.combine(
                begin_at.date(),
                available_end.timetz().replace(tzinfo=None),
                UTC,
            )
            if begin_at >= actual_available_begin and end_at <= actual_available_end:
                return AppointmentSchedulingConflict.OK

        return AppointmentSchedulingConflict.NO_AVAILABLE_HOURS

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
    ) -> bool:
        statement = (
            delete(Appointment)
            .where(Appointment.id == appointment_id)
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
        )
        result = await session.execute(statement)
        return result.scalar_one_or_none() is not None
