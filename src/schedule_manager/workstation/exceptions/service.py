from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from schedule_manager.unit.repository import UnitRepository
from schedule_manager.workstation.errors import (
    WorkstationForbiddenError,
    WorkstationNotFoundError,
)
from schedule_manager.workstation.exceptions.errors import (
    WorkstationExceptionConflictError,
    WorkstationExceptionNotFoundError,
)
from schedule_manager.workstation.exceptions.repository import (
    WorkstationExceptionRepository,
)
from schedule_manager.workstation.exceptions.schema_translator import (
    WorkstationExceptionSchemaTranslator,
)
from schedule_manager.workstation.exceptions.schemas import (
    WorkstationExceptionInput,
    WorkstationExceptionResponse,
)
from schedule_manager.workstation.repository import WorkstationRepository
from schedule_manager.workstation.service import WorkstationService


class WorkstationExceptionService:
    @staticmethod
    async def create(
        session: AsyncSession,
        workstation_id: UUID,
        exception_input: WorkstationExceptionInput,
        requester_id: UUID,
    ) -> WorkstationExceptionResponse:
        await WorkstationExceptionService._require_owner(
            session,
            workstation_id,
            requester_id,
        )
        exception = WorkstationExceptionSchemaTranslator.to_model(
            workstation_id,
            exception_input,
        )
        if not await WorkstationExceptionRepository.create(session, exception):
            raise WorkstationExceptionConflictError(
                "Exception overlaps an existing workstation exception."
            )
        return WorkstationExceptionSchemaTranslator.to_response(exception)

    @staticmethod
    async def get_all(
        session: AsyncSession,
        workstation_id: UUID,
        requester_id: UUID,
    ) -> list[WorkstationExceptionResponse]:
        await WorkstationService.get(session, workstation_id, requester_id)
        exceptions = await WorkstationExceptionRepository.get_all(
            session,
            workstation_id,
        )
        return [
            WorkstationExceptionSchemaTranslator.to_response(exception)
            for exception in exceptions
        ]

    @staticmethod
    async def get(
        session: AsyncSession,
        workstation_id: UUID,
        exception_id: UUID,
        requester_id: UUID,
    ) -> WorkstationExceptionResponse:
        await WorkstationService.get(session, workstation_id, requester_id)
        exception = await WorkstationExceptionRepository.get(
            session,
            workstation_id,
            exception_id,
        )
        if exception is None:
            raise WorkstationExceptionNotFoundError(
                "Workstation exception not found."
            )
        return WorkstationExceptionSchemaTranslator.to_response(exception)

    @staticmethod
    async def update(
        session: AsyncSession,
        workstation_id: UUID,
        exception_id: UUID,
        exception_input: WorkstationExceptionInput,
        requester_id: UUID,
    ) -> WorkstationExceptionResponse:
        await WorkstationExceptionService._require_owner(
            session,
            workstation_id,
            requester_id,
        )
        exception = await WorkstationExceptionRepository.get(
            session,
            workstation_id,
            exception_id,
        )
        if exception is None:
            raise WorkstationExceptionNotFoundError(
                "Workstation exception not found."
            )
        if not await WorkstationExceptionRepository.update(
            session,
            exception,
            WorkstationExceptionSchemaTranslator.to_period(exception_input),
            exception_input.status,
        ):
            raise WorkstationExceptionConflictError(
                "Exception overlaps an existing workstation exception."
            )
        return WorkstationExceptionSchemaTranslator.to_response(exception)

    @staticmethod
    async def delete(
        session: AsyncSession,
        workstation_id: UUID,
        exception_id: UUID,
        requester_id: UUID,
    ) -> None:
        await WorkstationExceptionService._require_owner(
            session,
            workstation_id,
            requester_id,
        )
        if not await WorkstationExceptionRepository.delete(
            session,
            workstation_id,
            exception_id,
        ):
            raise WorkstationExceptionNotFoundError(
                "Workstation exception not found."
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
                "Only a unit owner can manage workstation exceptions."
            )
