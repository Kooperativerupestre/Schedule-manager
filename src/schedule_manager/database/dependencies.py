from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from schedule_manager.database.connection import get_session

# Keep this trivial alias centralized so changes apply consistently to every router.
SessionDep = Annotated[AsyncSession, Depends(get_session)]
