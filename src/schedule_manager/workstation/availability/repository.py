from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from schedule_manager.workstation.availability.model import WorkstationAvailability


class WorkstationAvailabilityRepository:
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
