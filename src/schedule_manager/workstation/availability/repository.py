from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from schedule_manager.workstation.availability.model import WorkstationAvailability


class WorkstationAvailabilityRepository:
    @staticmethod
    async def get(
        session: AsyncSession,
        workstation_id: UUID,
        availability_id: UUID,
    ) -> WorkstationAvailability | None:
        return await session.scalar(
            select(WorkstationAvailability).where(
                WorkstationAvailability.workstation_id == workstation_id,
                WorkstationAvailability.id == availability_id,
            )
        )

    @staticmethod
    async def get_all(
        session: AsyncSession,
        workstation_id: UUID,
    ) -> list[WorkstationAvailability]:
        result = await session.scalars(
            select(WorkstationAvailability)
            .where(WorkstationAvailability.workstation_id == workstation_id)
            .order_by(WorkstationAvailability.period)
        )
        return list(result)

    @staticmethod
    async def create(
        session: AsyncSession,
        availability: WorkstationAvailability,
    ) -> bool:
        try:
            async with session.begin_nested():
                session.add(availability)
                await session.flush()
        except IntegrityError as error:
            diagnostic = getattr(error.orig, "diag", None)
            if (
                getattr(diagnostic, "constraint_name", None)
                == "no_overlapping_workstation_availability"
            ):
                return False
            raise
        return True

    @staticmethod
    async def update(
        session: AsyncSession,
        availability: WorkstationAvailability,
        period: Range[datetime],
    ) -> bool:
        try:
            async with session.begin_nested():
                availability.period = period
                await session.flush()
        except IntegrityError as error:
            diagnostic = getattr(error.orig, "diag", None)
            if (
                getattr(diagnostic, "constraint_name", None)
                == "no_overlapping_workstation_availability"
            ):
                return False
            raise
        return True

    @staticmethod
    async def delete(
        session: AsyncSession,
        workstation_id: UUID,
        availability_id: UUID,
    ) -> bool:
        statement = (
            delete(WorkstationAvailability)
            .where(
                WorkstationAvailability.workstation_id == workstation_id,
                WorkstationAvailability.id == availability_id,
            )
            .returning(WorkstationAvailability.id)
        )
        result = await session.execute(statement)
        return result.scalar_one_or_none() is not None
