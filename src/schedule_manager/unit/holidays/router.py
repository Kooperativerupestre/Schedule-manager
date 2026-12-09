from typing import Annotated
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from schedule_manager.auth.dependencies import CurrentUser
from schedule_manager.database.connection import get_session
from schedule_manager.unit.holidays.external_source_api.client import (
    NagerDateResponseError,
)
from schedule_manager.unit.holidays.schemas import HolidayInput, HolidayResponse
from schedule_manager.unit.holidays.service import HolidayService

router = APIRouter(
    prefix="/units/{unit_id}/holidays",
    tags=["unit holidays"],
)

SessionDep = Annotated[AsyncSession, Depends(get_session)]


@router.post(
    "",
    response_model=HolidayResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_holiday(
    unit_id: UUID,
    request: HolidayInput,
    session: SessionDep,
    current_user: CurrentUser,
) -> HolidayResponse:
    return await HolidayService.create(
        session,
        unit_id,
        request,
        current_user.id,
    )


@router.get("", response_model=list[HolidayResponse])
async def get_holidays(
    unit_id: UUID,
    session: SessionDep,
    current_user: CurrentUser,
) -> list[HolidayResponse]:
    return await HolidayService.get_all(session, unit_id)


@router.post(
    "/import",
    response_model=list[HolidayResponse],
)
async def import_holidays(
    unit_id: UUID,
    year: int,
    session: SessionDep,
    current_user: CurrentUser,
) -> list[HolidayResponse]:
    try:
        return await HolidayService.import_year(
            session,
            unit_id,
            year,
            current_user.id,
        )
    except httpx.HTTPError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Nager.Date request failed.",
        ) from error
    except NagerDateResponseError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(error),
        ) from error


@router.get("/{holiday_id}", response_model=HolidayResponse)
async def get_holiday(
    unit_id: UUID,
    holiday_id: UUID,
    session: SessionDep,
    current_user: CurrentUser,
) -> HolidayResponse:
    return await HolidayService.get(session, unit_id, holiday_id)


@router.put(
    "/{holiday_id}",
    response_model=HolidayResponse,
)
async def update_holiday(
    unit_id: UUID,
    holiday_id: UUID,
    request: HolidayInput,
    session: SessionDep,
    current_user: CurrentUser,
) -> HolidayResponse:
    return await HolidayService.update(
        session,
        unit_id,
        holiday_id,
        request,
        current_user.id,
    )


@router.delete(
    "/{holiday_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_holiday(
    unit_id: UUID,
    holiday_id: UUID,
    session: SessionDep,
    current_user: CurrentUser,
) -> Response:
    await HolidayService.delete(
        session,
        unit_id,
        holiday_id,
        current_user.id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
