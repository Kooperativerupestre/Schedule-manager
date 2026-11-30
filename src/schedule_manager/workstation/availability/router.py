from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from schedule_manager.auth.dependencies import CurrentUser
from schedule_manager.core.weekly_recurrence import WeeklyTimeRange
from schedule_manager.database.connection import get_session
from schedule_manager.workstation.availability.schemas import (
    WorkstationAvailabilityResponse,
)
from schedule_manager.workstation.availability.service import (
    WorkstationAvailabilityService,
)

router = APIRouter(
    prefix="/workstations/{workstation_id}/availability",
    tags=["workstation availability"],
)

SessionDep = Annotated[AsyncSession, Depends(get_session)]


@router.post(
    "",
    response_model=WorkstationAvailabilityResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_workstation_availability(
    workstation_id: UUID,
    request: WeeklyTimeRange,
    session: SessionDep,
    current_user: CurrentUser,
) -> WorkstationAvailabilityResponse:
    return await WorkstationAvailabilityService.create(
        session,
        workstation_id,
        request,
        current_user.id,
    )


@router.get("", response_model=list[WorkstationAvailabilityResponse])
async def get_workstation_availability(
    workstation_id: UUID,
    session: SessionDep,
    current_user: CurrentUser,
) -> list[WorkstationAvailabilityResponse]:
    return await WorkstationAvailabilityService.get_all(
        session,
        workstation_id,
        current_user.id,
    )


@router.get("/{availability_id}", response_model=WorkstationAvailabilityResponse)
async def get_workstation_availability_entry(
    workstation_id: UUID,
    availability_id: UUID,
    session: SessionDep,
    current_user: CurrentUser,
) -> WorkstationAvailabilityResponse:
    return await WorkstationAvailabilityService.get(
        session,
        workstation_id,
        availability_id,
        current_user.id,
    )


@router.put(
    "/{availability_id}",
    response_model=WorkstationAvailabilityResponse,
)
async def update_workstation_availability(
    workstation_id: UUID,
    availability_id: UUID,
    request: WeeklyTimeRange,
    session: SessionDep,
    current_user: CurrentUser,
) -> WorkstationAvailabilityResponse:
    return await WorkstationAvailabilityService.update(
        session,
        workstation_id,
        availability_id,
        request,
        current_user.id,
    )


@router.delete(
    "/{availability_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_workstation_availability(
    workstation_id: UUID,
    availability_id: UUID,
    session: SessionDep,
    current_user: CurrentUser,
) -> Response:
    await WorkstationAvailabilityService.delete(
        session,
        workstation_id,
        availability_id,
        current_user.id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
