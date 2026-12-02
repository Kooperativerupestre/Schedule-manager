from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from schedule_manager.unit.errors import UnitForbiddenError, UnitNotFoundError
from schedule_manager.unit.holidays.errors import (
    HolidayConflictError,
    HolidayNotFoundError,
)
from schedule_manager.unit.holidays.repository import HolidayRepository
from schedule_manager.unit.holidays.schema_translator import (
    HolidaySchemaTranslator,
)
from schedule_manager.unit.holidays.schemas import HolidayInput, HolidayResponse
from schedule_manager.unit.repository import UnitRepository


class HolidayService:
    """Authenticated users may read holidays; only owners may manage them."""

    @staticmethod
    async def create(
        session: AsyncSession,
        unit_id: UUID,
        holiday_input: HolidayInput,
        requester_id: UUID,
    ) -> HolidayResponse:
        await HolidayService._require_owner(session, unit_id, requester_id)
        holiday = HolidaySchemaTranslator.to_model(unit_id, holiday_input)
        if not await HolidayRepository.create(session, holiday):
            raise HolidayConflictError("Holiday overlaps an existing holiday.")
        return HolidaySchemaTranslator.to_response(holiday)

    @staticmethod
    async def get_all(
        session: AsyncSession,
        unit_id: UUID,
    ) -> list[HolidayResponse]:
        await HolidayService._require_unit(session, unit_id)
        holidays = await HolidayRepository.get_all(session, unit_id)
        return [
            HolidaySchemaTranslator.to_response(holiday)
            for holiday in holidays
        ]

    @staticmethod
    async def get(
        session: AsyncSession,
        unit_id: UUID,
        holiday_id: UUID,
    ) -> HolidayResponse:
        await HolidayService._require_unit(session, unit_id)
        holiday = await HolidayRepository.get(session, unit_id, holiday_id)
        if holiday is None:
            raise HolidayNotFoundError("Holiday not found.")
        return HolidaySchemaTranslator.to_response(holiday)

    @staticmethod
    async def update(
        session: AsyncSession,
        unit_id: UUID,
        holiday_id: UUID,
        holiday_input: HolidayInput,
        requester_id: UUID,
    ) -> HolidayResponse:
        await HolidayService._require_owner(session, unit_id, requester_id)
        holiday = await HolidayRepository.get(session, unit_id, holiday_id)
        if holiday is None:
            raise HolidayNotFoundError("Holiday not found.")
        if not await HolidayRepository.update(
            session,
            holiday,
            holiday_input.name,
            HolidaySchemaTranslator.to_period(holiday_input),
        ):
            raise HolidayConflictError("Holiday overlaps an existing holiday.")
        return HolidaySchemaTranslator.to_response(holiday)

    @staticmethod
    async def delete(
        session: AsyncSession,
        unit_id: UUID,
        holiday_id: UUID,
        requester_id: UUID,
    ) -> None:
        await HolidayService._require_owner(session, unit_id, requester_id)
        if not await HolidayRepository.delete(session, unit_id, holiday_id):
            raise HolidayNotFoundError("Holiday not found.")

    @staticmethod
    async def _require_unit(session: AsyncSession, unit_id: UUID) -> None:
        if await UnitRepository.get(session, unit_id) is None:
            raise UnitNotFoundError("Unit not found.")

    @staticmethod
    async def _require_owner(
        session: AsyncSession,
        unit_id: UUID,
        requester_id: UUID,
    ) -> None:
        if await UnitRepository.get_for_update(session, unit_id) is None:
            raise UnitNotFoundError("Unit not found.")
        if not await UnitRepository.is_owner(session, unit_id, requester_id):
            raise UnitForbiddenError("Only a unit owner can manage holidays.")
