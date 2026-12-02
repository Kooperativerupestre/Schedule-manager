from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from schedule_manager.unit.holidays.model import Holiday


class HolidayRepository:
    @staticmethod
    async def get(
        session: AsyncSession,
        unit_id: UUID,
        holiday_id: UUID,
    ) -> Holiday | None:
        return await session.scalar(
            select(Holiday).where(
                Holiday.unit_id == unit_id,
                Holiday.id == holiday_id,
            )
        )

    @staticmethod
    async def get_all(
        session: AsyncSession,
        unit_id: UUID,
    ) -> list[Holiday]:
        result = await session.scalars(
            select(Holiday)
            .where(Holiday.unit_id == unit_id)
            .order_by(Holiday.period)
        )
        return list(result)

    @staticmethod
    async def create(session: AsyncSession, holiday: Holiday) -> bool:
        try:
            async with session.begin_nested():
                session.add(holiday)
                await session.flush()
        except IntegrityError as error:
            diagnostic = getattr(error.orig, "diag", None)
            if (
                getattr(diagnostic, "constraint_name", None)
                == "no_overlapping_unit_holidays"
            ):
                return False
            raise
        return True

    @staticmethod
    async def update(
        session: AsyncSession,
        holiday: Holiday,
        name: str,
        period: Range[datetime],
    ) -> bool:
        try:
            async with session.begin_nested():
                holiday.name = name
                holiday.period = period
                await session.flush()
        except IntegrityError as error:
            diagnostic = getattr(error.orig, "diag", None)
            if (
                getattr(diagnostic, "constraint_name", None)
                == "no_overlapping_unit_holidays"
            ):
                return False
            raise
        return True

    @staticmethod
    async def delete(
        session: AsyncSession,
        unit_id: UUID,
        holiday_id: UUID,
    ) -> bool:
        statement = (
            delete(Holiday)
            .where(
                Holiday.unit_id == unit_id,
                Holiday.id == holiday_id,
            )
            .returning(Holiday.id)
        )
        result = await session.execute(statement)
        return result.scalar_one_or_none() is not None
