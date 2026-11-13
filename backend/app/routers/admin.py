"""Section-wide statistics for admins (organi tecnici).

Every endpoint is gated by ``get_current_admin`` and scoped to the admin's own
section. Responses are built field-by-field from aggregates — match-level data
and referee ``notes`` are never exposed (see the admin schemas in schemas.py).
Data is self-reported by referees; the frontend shows a disclaimer.
"""

from collections import defaultdict
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlmodel import Session

from backend.app import crud_admin
from backend.app.auth import CurrentAdmin, get_current_admin
from backend.app.database import get_session
from backend.app.models import ReimbursementState
from backend.app.schemas import SectionRefereeRow, SectionSummary
from backend.app.stats_common import (
    aggregate_by_category,
    aggregate_by_month,
    aggregate_by_role,
    aggregate_by_status,
    received_value,
    reimbursement_state,
    to_float,
)

router = APIRouter(prefix="/api/admin/section", tags=["admin"])


def _age(born: date | None) -> int | None:
    if born is None:
        return None
    today = date.today()
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


@router.get("/summary", response_model=SectionSummary)
def section_summary(
    session: Session = Depends(get_session),
    admin: CurrentAdmin = Depends(get_current_admin),
    season: str | None = Query(default=None),
) -> SectionSummary:
    matches = [m for m, _ in crud_admin.section_matches(session, admin.section, season)]
    applicable = [m for m in matches if reimbursement_state(m) != ReimbursementState.NOT_APPLICABLE]
    received = [m for m in applicable if m.reimbursement_received]
    pending = [m for m in applicable if not m.reimbursement_received]

    expected_total = sum((m.declared_amount or Decimal(0) for m in applicable), Decimal(0))
    received_total = sum((received_value(m) for m in received), Decimal(0))
    pending_total = sum((m.declared_amount or Decimal(0) for m in pending), Decimal(0))

    current_members = {p.owner_id for p in crud_admin.section_profiles(session, admin.section)}
    referee_count = len(current_members | {m.owner_id for m in matches})

    return SectionSummary(
        section=admin.section,
        referee_count=referee_count,
        total_matches=len(matches),
        received_count=len(received),
        pending_count=len(pending),
        expected_total=to_float(expected_total),
        received_total=to_float(received_total),
        pending_total=to_float(pending_total),
        collected_pct=to_float(received_total / expected_total * 100) if expected_total else 0.0,
    )


@router.get("/referees", response_model=list[SectionRefereeRow])
def section_referees(
    session: Session = Depends(get_session),
    admin: CurrentAdmin = Depends(get_current_admin),
    season: str | None = Query(default=None),
) -> list[SectionRefereeRow]:
    """Per-referee aggregate rows: current members (even with zero matches)
    plus owners whose matches are attributed to the section (transfers)."""
    acc: dict[str, dict] = defaultdict(
        lambda: {
            "matches_count": 0,
            "expected_total": Decimal(0),
            "received_total": Decimal(0),
            "pending_total": Decimal(0),
            "pending_count": 0,
            "oldest_pending_date": None,
        }
    )
    for match, _season in crud_admin.section_matches(session, admin.section, season):
        entry = acc[match.owner_id]
        entry["matches_count"] += 1
        if reimbursement_state(match) == ReimbursementState.NOT_APPLICABLE:
            continue
        entry["expected_total"] += match.declared_amount or Decimal(0)
        if match.reimbursement_received:
            entry["received_total"] += received_value(match)
        else:
            entry["pending_total"] += match.declared_amount or Decimal(0)
            entry["pending_count"] += 1
            oldest: date | None = entry["oldest_pending_date"]
            if oldest is None or match.match_date < oldest:
                entry["oldest_pending_date"] = match.match_date

    profiles = {p.owner_id: p for p in crud_admin.section_profiles(session, admin.section)}
    transferred = set(acc) - set(profiles)
    profiles.update(crud_admin.profiles_by_owner(session, transferred))

    rows = []
    for owner_id in set(acc) | set(profiles):
        entry = acc[owner_id]  # defaultdict: zero row for members without matches
        profile = profiles.get(owner_id)
        rows.append(
            SectionRefereeRow(
                full_name=profile.full_name if profile else "—",
                qualification=profile.qualification if profile else None,
                seniority=profile.seniority if profile else None,
                birth_date=profile.birth_date if profile else None,
                age=_age(profile.birth_date) if profile else None,
                medical_cert_expiry=profile.medical_cert_expiry if profile else None,
                email=profile.email if profile else None,
                phone=profile.phone if profile else None,
                matches_count=entry["matches_count"],
                expected_total=to_float(entry["expected_total"]),
                received_total=to_float(entry["received_total"]),
                pending_total=to_float(entry["pending_total"]),
                pending_count=entry["pending_count"],
                oldest_pending_date=entry["oldest_pending_date"],
            )
        )
    rows.sort(key=lambda r: (-r.pending_total, r.full_name))
    return rows


@router.get("/by-month")
def section_by_month(
    session: Session = Depends(get_session),
    admin: CurrentAdmin = Depends(get_current_admin),
    season: str | None = Query(default=None),
) -> list[dict]:
    """Same row shape as /api/stats/by-month, aggregated over the section."""
    matches = [m for m, _ in crud_admin.section_matches(session, admin.section, season)]
    return aggregate_by_month(matches)


@router.get("/by-status")
def section_by_status(
    session: Session = Depends(get_session),
    admin: CurrentAdmin = Depends(get_current_admin),
    season: str | None = Query(default=None),
) -> list[dict]:
    """Same row shape as /api/stats/by-status, aggregated over the section."""
    matches = [m for m, _ in crud_admin.section_matches(session, admin.section, season)]
    return aggregate_by_status(matches)


@router.get("/by-category")
def section_by_category(
    session: Session = Depends(get_session),
    admin: CurrentAdmin = Depends(get_current_admin),
    season: str | None = Query(default=None),
) -> list[dict]:
    """Same row shape as /api/stats/by-category, aggregated over the section."""
    matches = [m for m, _ in crud_admin.section_matches(session, admin.section, season)]
    return aggregate_by_category(matches)


@router.get("/by-role")
def section_by_role(
    session: Session = Depends(get_session),
    admin: CurrentAdmin = Depends(get_current_admin),
    season: str | None = Query(default=None),
) -> list[dict]:
    """Same row shape as /api/stats/by-role, aggregated over the section."""
    matches = [m for m, _ in crud_admin.section_matches(session, admin.section, season)]
    return aggregate_by_role(matches)


@router.get("/seasons")
def section_seasons(
    session: Session = Depends(get_session),
    admin: CurrentAdmin = Depends(get_current_admin),
) -> list[str]:
    """Season labels with matches in the section (admins have no own seasons)."""
    return crud_admin.section_season_labels(session, admin.section)
