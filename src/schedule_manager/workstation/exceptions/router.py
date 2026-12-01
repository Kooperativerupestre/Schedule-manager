from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from schedule_manager.auth.dependencies import CurrentUser
from schedule_manager.database.connection import get_session
from schedule_manager.workstation.exceptions.schemas import (
    WorkstationExceptionInput,
    WorkstationExceptionResponse,
)
from schedule_manager.workstation.exceptions.service import (
    WorkstationExceptionService,
)

router = APIRouter(
    prefix="/workstations/{workstation_id}/exceptions",
    tags=["workstation exceptions"],
)

SessionDep = Annotated[AsyncSession, Depends(get_session)]


@router.post(
    "",
    response_model=WorkstationExceptionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_workstation_exception(
    workstation_id: UUID,
    request: WorkstationExceptionInput,
    session: SessionDep,
    current_user: CurrentUser,
) -> WorkstationExceptionResponse:
    return await WorkstationExceptionService.create(
        session,
        workstation_id,
        request,
        current_user.id,
    )


@router.get("", response_model=list[WorkstationExceptionResponse])
async def get_workstation_exceptions(
    workstation_id: UUID,
    session: SessionDep,
    current_user: CurrentUser,
) -> list[WorkstationExceptionResponse]:
    return await WorkstationExceptionService.get_all(
        session,
        workstation_id,
        current_user.id,
    )


@router.get("/{exception_id}", response_model=WorkstationExceptionResponse)
async def get_workstation_exception(
    workstation_id: UUID,
    exception_id: UUID,
    session: SessionDep,
    current_user: CurrentUser,
) -> WorkstationExceptionResponse:
    return await WorkstationExceptionService.get(
        session,
        workstation_id,
        exception_id,
        current_user.id,
    )


@router.put(
    "/{exception_id}",
    response_model=WorkstationExceptionResponse,
)
async def update_workstation_exception(
    workstation_id: UUID,
    exception_id: UUID,
    request: WorkstationExceptionInput,
    session: SessionDep,
    current_user: CurrentUser,
) -> WorkstationExceptionResponse:
    return await WorkstationExceptionService.update(
        session,
        workstation_id,
        exception_id,
        request,
        current_user.id,
    )


@router.delete(
    "/{exception_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_workstation_exception(
    workstation_id: UUID,
    exception_id: UUID,
    session: SessionDep,
    current_user: CurrentUser,
) -> Response:
    await WorkstationExceptionService.delete(
        session,
        workstation_id,
        exception_id,
        current_user.id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
