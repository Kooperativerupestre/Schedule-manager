from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from schedule_manager.core.weekly_recurrence import WeeklyTimeRange
from schedule_manager.unit.repository import UnitRepository
from schedule_manager.workstation.availability.errors import (
    WorkstationAvailabilityConflictError,
    WorkstationAvailabilityNotFoundError,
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
from schedule_manager.workstation.service import WorkstationService


class WorkstationAvailabilityService:
    @staticmethod
    async def create(
        session: AsyncSession,
        workstation_id: UUID,
        weekly_range: WeeklyTimeRange,
        requester_id: UUID,
    ) -> WorkstationAvailabilityResponse:
        await WorkstationAvailabilityService._require_owner(
            session,
            workstation_id,
            requester_id,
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

    @staticmethod
    async def get_all(
        session: AsyncSession,
        workstation_id: UUID,
        requester_id: UUID,
    ) -> list[WorkstationAvailabilityResponse]:
        await WorkstationService.get(session, workstation_id, requester_id)
        availabilities = await WorkstationAvailabilityRepository.get_all(
            session,
            workstation_id,
        )
        return [
            WorkstationAvailabilitySchemaTranslator.to_response(availability)
            for availability in availabilities
        ]

    @staticmethod
    async def get(
        session: AsyncSession,
        workstation_id: UUID,
        availability_id: UUID,
        requester_id: UUID,
    ) -> WorkstationAvailabilityResponse:
        await WorkstationService.get(session, workstation_id, requester_id)
        availability = await WorkstationAvailabilityRepository.get(
            session,
            workstation_id,
            availability_id,
        )
        if availability is None:
            raise WorkstationAvailabilityNotFoundError(
                "Workstation availability not found."
            )
        return WorkstationAvailabilitySchemaTranslator.to_response(availability)

    @staticmethod
    async def update(
        session: AsyncSession,
        workstation_id: UUID,
        availability_id: UUID,
        weekly_range: WeeklyTimeRange,
        requester_id: UUID,
    ) -> WorkstationAvailabilityResponse:
        await WorkstationAvailabilityService._require_owner(
            session,
            workstation_id,
            requester_id,
        )
        availability = await WorkstationAvailabilityRepository.get(
            session,
            workstation_id,
            availability_id,
        )
        if availability is None:
            raise WorkstationAvailabilityNotFoundError(
                "Workstation availability not found."
            )
        period = WorkstationAvailabilitySchemaTranslator.to_period(weekly_range)
        if not await WorkstationAvailabilityRepository.update(
            session,
            availability,
            period,
        ):
            raise WorkstationAvailabilityConflictError(
                "Availability overlaps an existing weekly interval."
            )
        return WorkstationAvailabilitySchemaTranslator.to_response(availability)

    @staticmethod
    async def delete(
        session: AsyncSession,
        workstation_id: UUID,
        availability_id: UUID,
        requester_id: UUID,
    ) -> None:
        await WorkstationAvailabilityService._require_owner(
            session,
            workstation_id,
            requester_id,
        )
        if not await WorkstationAvailabilityRepository.delete(
            session,
            workstation_id,
            availability_id,
        ):
            raise WorkstationAvailabilityNotFoundError(
                "Workstation availability not found."
            )

    @staticmethod
    async def _require_owner(
        session: AsyncSession,
        workstation_id: UUID,
        requester_id: UUID,
    ) -> None:
        workstation = await WorkstationRepository.get_for_update(
            session,
            workstation_id,
        )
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
