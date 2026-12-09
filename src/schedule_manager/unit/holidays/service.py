from datetime import UTC, datetime
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from schedule_manager.core.countries import Country
from schedule_manager.unit.errors import UnitForbiddenError, UnitNotFoundError
from schedule_manager.unit.holidays.errors import (
    HolidayConflictError,
    HolidayNotFoundError,
)
from schedule_manager.unit.holidays.external_source_api.client import (
    NagerDateClient,
    NagerDateResponseError,
)
from schedule_manager.unit.holidays.external_source_api.schema_translator import (
    nager_date_holidays_to_inputs,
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
    async def import_year(
        session: AsyncSession,
        unit_id: UUID,
        year: int,
        requester_id: UUID,
    ) -> list[HolidayResponse]:
        unit = await UnitRepository.get(session, unit_id)
        if unit is None:
            raise UnitNotFoundError("Unit not found.")
        if not await UnitRepository.is_owner(session, unit_id, requester_id):
            raise UnitForbiddenError("Only a unit owner can import holidays.")

        country = Country(unit.country_code)
        async with NagerDateClient() as client:
            nager_holidays = await client.get_holidays(country, year)

        if any(holiday.country_code != unit.country_code for holiday in nager_holidays):
            raise NagerDateResponseError(
                "Nager.Date returned holidays for an unexpected country."
            )

        try:
            holiday_inputs = nager_date_holidays_to_inputs(
                nager_holidays,
                unit.timezone,
            )
        except ValidationError as error:
            raise NagerDateResponseError(
                "Nager.Date returned holidays that cannot be represented."
            ) from error

        await HolidayService._require_owner(session, unit_id, requester_id)
        existing_holidays = await HolidayRepository.get_all(session, unit_id)
        existing_by_key = {
            HolidayService._holiday_key(
                holiday.name,
                holiday.period.lower,
                holiday.period.upper,
            ): holiday
            for holiday in existing_holidays
        }

        imported_by_key: dict[
            tuple[str, datetime, datetime],
            HolidayResponse,
        ] = {}
        imported: list[HolidayResponse] = []
        async with session.begin_nested():
            for holiday_input in holiday_inputs:
                key = HolidayService._holiday_key(
                    holiday_input.name,
                    holiday_input.begin_at,
                    holiday_input.end_at,
                )
                if key in imported_by_key:
                    imported.append(imported_by_key[key])
                    continue

                existing = existing_by_key.get(key)
                if existing is not None:
                    response = HolidaySchemaTranslator.to_response(existing)
                else:
                    holiday = HolidaySchemaTranslator.to_model(
                        unit_id,
                        holiday_input,
                    )
                    if not await HolidayRepository.create(session, holiday):
                        raise HolidayConflictError(
                            "Holiday import overlaps an existing holiday."
                        )
                    response = HolidaySchemaTranslator.to_response(holiday)

                imported_by_key[key] = response
                imported.append(response)

        return imported

    @staticmethod
    async def get_all(
        session: AsyncSession,
        unit_id: UUID,
    ) -> list[HolidayResponse]:
        await HolidayService._require_unit(session, unit_id)
        holidays = await HolidayRepository.get_all(session, unit_id)
        return [HolidaySchemaTranslator.to_response(holiday) for holiday in holidays]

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

    @staticmethod
    def _holiday_key(
        name: str,
        begin_at: datetime | None,
        end_at: datetime | None,
    ) -> tuple[str, datetime, datetime]:
        if begin_at is None or end_at is None:
            raise ValueError("Holiday periods must have finite bounds.")
        return name, begin_at.astimezone(UTC), end_at.astimezone(UTC)
