"""Referee profile endpoints."""

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session

from backend.app import crud
from backend.app.auth import CurrentUser, get_current_user
from backend.app.database import get_session
from backend.app.models import RefereeProfile
from backend.app.schemas import ProfileUpdate

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.get("", response_model=RefereeProfile | None)
def get_profile(
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(get_current_user),
) -> RefereeProfile | None:
    return crud.get_profile(session, user.id)


@router.patch("", response_model=RefereeProfile)
def update_profile(
    data: ProfileUpdate,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(get_current_user),
) -> RefereeProfile:
    # Profiles are created only by PDF import; PATCH just edits contact fields.
    if crud.get_profile(session, user.id) is None:
        raise HTTPException(status_code=404, detail="No profile: import a Scheda Tecnica first")
    return crud.update_profile(session, user.id, data)
