from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from schedule_manager.database.connection import get_session

# Function scope commits before FastAPI sends a successful response.
# Keep the alias centralized so all session consumers receive the same behavior.
SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]
