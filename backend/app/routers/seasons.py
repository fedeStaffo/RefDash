"""Season listing endpoint."""

from fastapi import APIRouter, Depends
from sqlmodel import Session

from backend.app import crud
from backend.app.auth import CurrentUser, get_current_user
from backend.app.database import get_session
from backend.app.schemas import SeasonRead

router = APIRouter(prefix="/api/seasons", tags=["seasons"])


@router.get("", response_model=list[SeasonRead])
def list_seasons(
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(get_current_user),
) -> list[SeasonRead]:
    return [SeasonRead(id=s.id, label=s.label) for s in crud.list_seasons(session, user.id)]
