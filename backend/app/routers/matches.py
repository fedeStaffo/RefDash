"""CRUD endpoints for matches (including reimbursement marking via PATCH)."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session

from backend.app import crud
from backend.app.auth import CurrentUser, get_current_user
from backend.app.database import get_session
from backend.app.models import Match, Season
from backend.app.schemas import MatchCreate, MatchRead, MatchUpdate

router = APIRouter(prefix="/api/matches", tags=["matches"])


def to_read(match: Match, season_label: str) -> MatchRead:
    return MatchRead(season_label=season_label, **match.model_dump())


@router.get("", response_model=list[MatchRead])
def list_matches(
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(get_current_user),
    season: str | None = Query(default=None),
    role: str | None = Query(default=None),
    category: str | None = Query(default=None),
    status: str | None = Query(default=None),
    received: bool | None = Query(default=None),
) -> list[MatchRead]:
    rows = crud.list_matches(session, user.id, season, role, category, status, received)
    return [to_read(match, season_obj.label) for match, season_obj in rows]


@router.get("/{match_id}", response_model=MatchRead)
def get_match(
    match_id: int,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(get_current_user),
) -> MatchRead:
    match = crud.get_match(session, user.id, match_id)
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found")
    season = session.get(Season, match.season_id)
    return to_read(match, season.label if season else "")


@router.post("", response_model=MatchRead, status_code=201)
def create_match(
    data: MatchCreate,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(get_current_user),
) -> MatchRead:
    try:
        match = crud.create_match(session, user.id, data)
    except crud.QuotaExceeded as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    return to_read(match, data.season_label)


@router.patch("/{match_id}", response_model=MatchRead)
def update_match(
    match_id: int,
    data: MatchUpdate,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(get_current_user),
) -> MatchRead:
    match = crud.get_match(session, user.id, match_id)
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found")
    match = crud.update_match(session, match, data)
    season = session.get(Season, match.season_id)
    return to_read(match, season.label if season else "")


@router.delete("/{match_id}", status_code=204)
def delete_match(
    match_id: int,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(get_current_user),
) -> None:
    match = crud.get_match(session, user.id, match_id)
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found")
    crud.delete_match(session, match)
