"""Aggregated statistics endpoints powering the dashboards.

All amounts are returned as floats (euros) for easy charting on the frontend.
The aggregation bodies live in ``stats_common`` (shared with the admin router).
"""

from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlmodel import Session

from backend.app import crud
from backend.app.auth import CurrentUser, get_current_user
from backend.app.database import get_session
from backend.app.models import Match, MatchStatus, ReimbursementState
from backend.app.stats_common import (
    aggregate_by_category,
    aggregate_by_month,
    aggregate_by_role,
    aggregate_by_status,
    reimbursement_state,
)
from backend.app.stats_common import received_value as _received_value
from backend.app.stats_common import to_float as _f

router = APIRouter(prefix="/api/stats", tags=["stats"])


def _filtered(session: Session, owner_id: str, season: str | None, role: str | None) -> list[Match]:
    rows = crud.list_matches(session, owner_id, season=season, role=role)
    return [match for match, _ in rows]


@router.get("/summary")
def summary(
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(get_current_user),
    season: str | None = Query(default=None),
    role: str | None = Query(default=None),
) -> dict:
    matches = _filtered(session, user.id, season, role)
    played = [m for m in matches if m.status == MatchStatus.PLAYED]
    applicable = [m for m in matches if reimbursement_state(m) != ReimbursementState.NOT_APPLICABLE]
    received = [m for m in applicable if m.reimbursement_received]
    pending = [m for m in applicable if not m.reimbursement_received]

    expected_total = sum((m.declared_amount or Decimal(0) for m in applicable), Decimal(0))
    received_total = sum((_received_value(m) for m in received), Decimal(0))
    pending_total = sum((m.declared_amount or Decimal(0) for m in pending), Decimal(0))
    avg_amount = expected_total / len(applicable) if applicable else Decimal(0)

    return {
        "total_matches": len(matches),
        "played_matches": len(played),
        "received_count": len(received),
        "pending_count": len(pending),
        "not_applicable_count": len(matches) - len(applicable),
        "expected_total": _f(expected_total),
        "received_total": _f(received_total),
        "pending_total": _f(pending_total),
        "collected_pct": _f(received_total / expected_total * 100) if expected_total else 0.0,
        "avg_amount": _f(avg_amount),
    }


@router.get("/by-status")
def by_status(
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(get_current_user),
    season: str | None = Query(default=None),
    role: str | None = Query(default=None),
) -> list[dict]:
    return aggregate_by_status(_filtered(session, user.id, season, role))


@router.get("/by-category")
def by_category(
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(get_current_user),
    season: str | None = Query(default=None),
    role: str | None = Query(default=None),
) -> list[dict]:
    return aggregate_by_category(_filtered(session, user.id, season, role))


@router.get("/by-role")
def by_role(
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(get_current_user),
    season: str | None = Query(default=None),
) -> list[dict]:
    return aggregate_by_role(_filtered(session, user.id, season, role=None))


@router.get("/by-month")
def by_month(
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(get_current_user),
    season: str | None = Query(default=None),
    role: str | None = Query(default=None),
) -> list[dict]:
    return aggregate_by_month(_filtered(session, user.id, season, role))
