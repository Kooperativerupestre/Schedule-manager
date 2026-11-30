from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from schedule_manager.core.weekly_recurrence import WeeklyTimeRange
from schedule_manager.unit.repository import UnitRepository
from schedule_manager.workstation.availability.errors import (
    WorkstationAvailabilityConflictError,
)
from schedule_manager.workstation.availability.repository import (
    WorkstationAvailabilityRepository,
)
from schedule_manager.workstation.availability.schema_translator import (
    WorkstationAvailabilitySchemaTranslator,
)
from schedule_manager.workstation.availability.schemas import (
    WorkstationAvailabilityResponse,
)
from schedule_manager.workstation.errors import (
    WorkstationForbiddenError,
    WorkstationNotFoundError,
)
from schedule_manager.workstation.repository import WorkstationRepository


class WorkstationAvailabilityService:
    @staticmethod
    async def create(
        session: AsyncSession,
        workstation_id: UUID,
        weekly_range: WeeklyTimeRange,
        requester_id: UUID,
    ) -> WorkstationAvailabilityResponse:
        """Create a recurrence only for a workstation owned by the requester's unit."""
        workstation = await WorkstationRepository.get(session, workstation_id)
        if workstation is None:
            raise WorkstationNotFoundError("Workstation not found.")
        if not await UnitRepository.is_owner(
            session,
            workstation.unit_id,
            requester_id,
        ):
            raise WorkstationForbiddenError(
                "Only a unit owner can manage workstation availability."
            )

        availability = WorkstationAvailabilitySchemaTranslator.to_model(
            workstation_id,
            weekly_range,
        )
        if not await WorkstationAvailabilityRepository.create(session, availability):
            raise WorkstationAvailabilityConflictError(
                "Availability overlaps an existing weekly interval."
            )
        return WorkstationAvailabilitySchemaTranslator.to_response(availability)
