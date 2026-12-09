from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from schedule_manager.core.countries import Country
from schedule_manager.unit.errors import UnitForbiddenError
from schedule_manager.unit.holidays.errors import (
    HolidayConflictError,
    HolidayNotFoundError,
)
from schedule_manager.unit.holidays.schemas import HolidayInput
from schedule_manager.unit.holidays.service import HolidayService
from schedule_manager.unit.memberships.repository import UnitMembershipRepository
from schedule_manager.unit.schemas import UnitAdd
from schedule_manager.unit.service import UnitService

from ..conftest import UnitContext


def _holiday(
    name: str,
    begin_at: datetime,
    end_at: datetime,
) -> HolidayInput:
    return HolidayInput(name=name, begin_at=begin_at, end_at=end_at)


def test_holiday_name_must_not_be_blank() -> None:
    begin_at = datetime(2027, 1, 1, tzinfo=UTC)
    with pytest.raises(ValidationError):
        _holiday("  ", begin_at, begin_at + timedelta(days=1))


@pytest.mark.anyio
async def test_holidays_reject_overlap_but_allow_adjacent_periods(
    test_session: AsyncSession,
    unit_context: UnitContext,
) -> None:
    begin_at = datetime(2027, 5, 1, 9, tzinfo=UTC)
    first_end = begin_at + timedelta(hours=2)
    await HolidayService.create(
        test_session,
        unit_context.unit_id,
        _holiday("First", begin_at, first_end),
        unit_context.creator.id,
    )

    with pytest.raises(HolidayConflictError):
        await HolidayService.create(
            test_session,
            unit_context.unit_id,
            _holiday(
                "Overlapping",
                begin_at + timedelta(hours=1),
                first_end + timedelta(hours=1),
            ),
            unit_context.creator.id,
        )

    adjacent = await HolidayService.create(
        test_session,
        unit_context.unit_id,
        _holiday("Adjacent", first_end, first_end + timedelta(hours=1)),
        unit_context.creator.id,
    )
    assert adjacent.begin_at == first_end

    with pytest.raises(HolidayConflictError):
        await HolidayService.update(
            test_session,
            unit_context.unit_id,
            adjacent.id,
            _holiday(
                "Adjacent",
                begin_at + timedelta(hours=1),
                first_end + timedelta(hours=1),
            ),
            unit_context.creator.id,
        )
    preserved = await HolidayService.get(
        test_session,
        unit_context.unit_id,
        adjacent.id,
    )
    assert preserved.begin_at == first_end


@pytest.mark.anyio
async def test_holiday_range_can_cross_years_and_is_scoped_to_unit(
    test_session: AsyncSession,
    unit_context: UnitContext,
) -> None:
    begin_at = datetime(2027, 12, 30, 22, tzinfo=UTC)
    end_at = datetime(2028, 1, 2, 6, tzinfo=UTC)
    first = await HolidayService.create(
        test_session,
        unit_context.unit_id,
        _holiday("New year", begin_at, end_at),
        unit_context.creator.id,
    )

    other_unit_id = await UnitService.create(
        test_session,
        UnitAdd(
            name="Second unit",
            business_id=unit_context.business_id,
            timezone="America/Sao_Paulo",
            country_code=Country.BRAZIL,
        ),
        unit_context.creator.id,
    )
    assert await UnitService.assign_owner(
        test_session,
        other_unit_id,
        unit_context.creator.id,
        unit_context.creator.id,
    )
    same_period_in_other_unit = await HolidayService.create(
        test_session,
        other_unit_id,
        _holiday("New year", begin_at, end_at),
        unit_context.creator.id,
    )

    assert first.begin_at == begin_at
    assert first.end_at == end_at
    assert first.unit_id == unit_context.unit_id
    assert same_period_in_other_unit.unit_id == other_unit_id
    assert await HolidayService.get_all(test_session, unit_context.unit_id) == [first]


@pytest.mark.anyio
async def test_public_read_and_owner_crud(
    test_session: AsyncSession,
    unit_context: UnitContext,
) -> None:
    begin_at = datetime(2027, 1, 1, tzinfo=UTC)
    end_at = begin_at + timedelta(days=1)
    created = await HolidayService.create(
        test_session,
        unit_context.unit_id,
        _holiday("New Year's Day", begin_at, end_at),
        unit_context.creator.id,
    )

    assert await HolidayService.get(
        test_session,
        unit_context.unit_id,
        created.id,
    ) == created
    assert await HolidayService.get_all(
        test_session,
        unit_context.unit_id,
    ) == [created]

    replacement = await HolidayService.update(
        test_session,
        unit_context.unit_id,
        created.id,
        _holiday("Updated holiday", begin_at, end_at),
        unit_context.creator.id,
    )
    assert replacement.id == created.id
    assert replacement.name == "Updated holiday"

    await HolidayService.delete(
        test_session,
        unit_context.unit_id,
        created.id,
        unit_context.creator.id,
    )
    with pytest.raises(HolidayNotFoundError):
        await HolidayService.get(test_session, unit_context.unit_id, created.id)


@pytest.mark.anyio
async def test_nonowners_cannot_create_update_or_delete_holidays(
    test_session: AsyncSession,
    unit_context: UnitContext,
) -> None:
    await UnitMembershipRepository.add(
        test_session,
        unit_context.unit_id,
        unit_context.member.id,
    )
    begin_at = datetime(2027, 3, 1, tzinfo=UTC)
    end_at = begin_at + timedelta(days=1)
    created = await HolidayService.create(
        test_session,
        unit_context.unit_id,
        _holiday("Holiday", begin_at, end_at),
        unit_context.creator.id,
    )

    with pytest.raises(UnitForbiddenError):
        await HolidayService.create(
            test_session,
            unit_context.unit_id,
            _holiday("Outsider attempt", end_at, end_at + timedelta(days=1)),
            unit_context.outsider.id,
        )
    with pytest.raises(UnitForbiddenError):
        await HolidayService.update(
            test_session,
            unit_context.unit_id,
            created.id,
            _holiday("Member attempt", begin_at, end_at),
            unit_context.member.id,
        )
    with pytest.raises(UnitForbiddenError):
        await HolidayService.delete(
            test_session,
            unit_context.unit_id,
            created.id,
            unit_context.member.id,
        )
