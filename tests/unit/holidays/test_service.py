from datetime import UTC, datetime, timedelta
from types import TracebackType
from typing import Self

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from schedule_manager.core.countries import Country
from schedule_manager.unit.errors import UnitForbiddenError
from schedule_manager.unit.holidays import service as holidays_service_module
from schedule_manager.unit.holidays.errors import (
    HolidayConflictError,
    HolidayNotFoundError,
)
from schedule_manager.unit.holidays.external_source_api.client import (
    NagerDateResponseError,
)
from schedule_manager.unit.holidays.external_source_api.schemas import (
    NagerDateHolidayDTO,
)
from schedule_manager.unit.holidays.repository import HolidayRepository
from schedule_manager.unit.holidays.schemas import HolidayInput
from schedule_manager.unit.holidays.service import HolidayService
from schedule_manager.unit.memberships.repository import UnitMembershipRepository
from schedule_manager.unit.schemas import UnitAdd
from schedule_manager.unit.service import UnitService

from ..conftest import UnitContext


class StubNagerDateClient:
    def __init__(self, holidays: list[NagerDateHolidayDTO]) -> None:
        self.holidays = holidays
        self.requested_country: Country | None = None
        self.requested_year: int | None = None

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        return None

    async def get_holidays(
        self,
        country: Country,
        year: int,
    ) -> list[NagerDateHolidayDTO]:
        self.requested_country = country
        self.requested_year = year
        return self.holidays


def _nager_holiday(
    holiday_date: str,
    name: str,
    *,
    country_code: str = "BR",
    national_holiday: bool = True,
) -> NagerDateHolidayDTO:
    return NagerDateHolidayDTO.model_validate(
        {
            "date": holiday_date,
            "name": name,
            "countryCode": country_code,
            "nationalHoliday": national_holiday,
            "subdivisionCodes": None,
            "holidayTypes": ["Public"],
        }
    )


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
async def test_import_year_is_idempotent_and_uses_unit_country_and_timezone(
    test_session: AsyncSession,
    unit_context: UnitContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = StubNagerDateClient(
        [
            _nager_holiday("2028-01-01", "New Year's Day"),
            _nager_holiday(
                "2028-01-02",
                "Regional holiday",
                national_holiday=False,
            ),
        ]
    )
    monkeypatch.setattr(
        holidays_service_module,
        "NagerDateClient",
        lambda: provider,
    )

    first_import = await HolidayService.import_year(
        test_session,
        unit_context.unit_id,
        2028,
        unit_context.creator.id,
    )
    repeated_import = await HolidayService.import_year(
        test_session,
        unit_context.unit_id,
        2028,
        unit_context.creator.id,
    )
    persisted = await HolidayRepository.get_all(
        test_session,
        unit_context.unit_id,
    )

    assert provider.requested_country is Country.BRAZIL
    assert provider.requested_year == 2028
    assert first_import == repeated_import
    assert len(first_import) == 1
    assert first_import[0].name == "New Year's Day"
    assert first_import[0].begin_at == datetime(2028, 1, 1, 3, tzinfo=UTC)
    assert first_import[0].end_at == datetime(2028, 1, 2, 3, tzinfo=UTC)
    assert len(persisted) == 1


@pytest.mark.anyio
async def test_import_year_requires_unit_owner_before_calling_provider(
    test_session: AsyncSession,
    unit_context: UnitContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = StubNagerDateClient([])
    monkeypatch.setattr(
        holidays_service_module,
        "NagerDateClient",
        lambda: provider,
    )

    with pytest.raises(UnitForbiddenError):
        await HolidayService.import_year(
            test_session,
            unit_context.unit_id,
            2028,
            unit_context.outsider.id,
        )

    assert provider.requested_year is None


@pytest.mark.anyio
async def test_import_year_rolls_back_batch_on_non_duplicate_overlap(
    test_session: AsyncSession,
    unit_context: UnitContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    existing = await HolidayService.create(
        test_session,
        unit_context.unit_id,
        _holiday(
            "Existing holiday",
            datetime(2028, 5, 2, 10, tzinfo=UTC),
            datetime(2028, 5, 2, 11, tzinfo=UTC),
        ),
        unit_context.creator.id,
    )
    provider = StubNagerDateClient(
        [
            _nager_holiday("2028-05-01", "New holiday"),
            _nager_holiday("2028-05-02", "Conflicting holiday"),
        ]
    )
    monkeypatch.setattr(
        holidays_service_module,
        "NagerDateClient",
        lambda: provider,
    )

    with pytest.raises(HolidayConflictError):
        await HolidayService.import_year(
            test_session,
            unit_context.unit_id,
            2028,
            unit_context.creator.id,
        )

    persisted = await HolidayRepository.get_all(
        test_session,
        unit_context.unit_id,
    )
    assert [holiday.id for holiday in persisted] == [existing.id]


@pytest.mark.anyio
async def test_import_year_rejects_provider_country_mismatch(
    test_session: AsyncSession,
    unit_context: UnitContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = StubNagerDateClient(
        [_nager_holiday("2028-01-01", "New Year's Day", country_code="US")]
    )
    monkeypatch.setattr(
        holidays_service_module,
        "NagerDateClient",
        lambda: provider,
    )

    with pytest.raises(NagerDateResponseError):
        await HolidayService.import_year(
            test_session,
            unit_context.unit_id,
            2028,
            unit_context.creator.id,
        )

    assert (
        await HolidayRepository.get_all(
            test_session,
            unit_context.unit_id,
        )
        == []
    )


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

    assert (
        await HolidayService.get(
            test_session,
            unit_context.unit_id,
            created.id,
        )
        == created
    )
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
