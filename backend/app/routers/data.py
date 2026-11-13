"""Data management endpoints: per-user reset."""

from fastapi import APIRouter, Depends
from sqlmodel import Session

from backend.app import crud
from backend.app.auth import CurrentUser, get_current_user
from backend.app.database import get_session

router = APIRouter(prefix="/api", tags=["data"])


@router.delete("/data")
def reset_all_data(
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(get_current_user),
) -> dict[str, int]:
    """Delete all of the current user's data. Irreversible."""
    return crud.delete_all_data(session, user.id)
