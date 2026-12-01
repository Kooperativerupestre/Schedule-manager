from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from schedule_manager.workstation.exceptions.model import (
    WorkstationException,
    WorkstationExceptionStatus,
)


class WorkstationExceptionRepository:
    @staticmethod
    async def get(
        session: AsyncSession,
        workstation_id: UUID,
        exception_id: UUID,
    ) -> WorkstationException | None:
        return await session.scalar(
            select(WorkstationException).where(
                WorkstationException.workstation_id == workstation_id,
                WorkstationException.id == exception_id,
            )
        )

    @staticmethod
    async def get_all(
        session: AsyncSession,
        workstation_id: UUID,
    ) -> list[WorkstationException]:
        result = await session.scalars(
            select(WorkstationException)
            .where(WorkstationException.workstation_id == workstation_id)
            .order_by(WorkstationException.period)
        )
        return list(result)

    @staticmethod
    async def create(
        session: AsyncSession,
        exception: WorkstationException,
    ) -> bool:
        try:
            async with session.begin_nested():
                session.add(exception)
                await session.flush()
        except IntegrityError as error:
            diagnostic = getattr(error.orig, "diag", None)
            if (
                getattr(diagnostic, "constraint_name", None)
                == "no_overlapping_workstation_exceptions"
            ):
                return False
            raise
        return True

    @staticmethod
    async def update(
        session: AsyncSession,
        exception: WorkstationException,
        period: Range[datetime],
        status: WorkstationExceptionStatus,
    ) -> bool:
        try:
            async with session.begin_nested():
                exception.period = period
                exception.status = status
                await session.flush()
        except IntegrityError as error:
            diagnostic = getattr(error.orig, "diag", None)
            if (
                getattr(diagnostic, "constraint_name", None)
                == "no_overlapping_workstation_exceptions"
            ):
                return False
            raise
        return True

    @staticmethod
    async def delete(
        session: AsyncSession,
        workstation_id: UUID,
        exception_id: UUID,
    ) -> bool:
        statement = (
            delete(WorkstationException)
            .where(
                WorkstationException.workstation_id == workstation_id,
                WorkstationException.id == exception_id,
            )
            .returning(WorkstationException.id)
        )
        result = await session.execute(statement)
        return result.scalar_one_or_none() is not None
