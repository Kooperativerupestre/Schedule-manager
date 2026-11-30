from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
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
