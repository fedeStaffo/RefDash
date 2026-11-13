"""CROSS-OWNER read-only queries for section admins (organi tecnici).

Unlike ``crud.py`` — whose invariant is that no function ever touches another
user's rows — every function here deliberately reads across owners, scoped by
*section* instead. They MUST only be reachable from endpoints gated by
``auth.get_current_admin``. Nothing here mutates data.

Section attribution is per match: ``Match.section`` (stamped at import from
the PDF header) with a fallback on the owner's current profile section for
legacy/manual rows. Referees with no profile section AND no stamped matches
are invisible to admins — an accepted limitation, since the section only
exists on imported data.
"""

from sqlalchemy import func
from sqlmodel import Session, select

from backend.app.models import Match, MatchStatus, RefereeProfile, Season

# Normalized section a match is attributed to: the stamped value, falling back
# to the owner's current profile section (requires an outer join on profile).
_ATTRIBUTED_SECTION = func.upper(func.trim(func.coalesce(Match.section, RefereeProfile.section)))


def _matches_in_section(section: str):
    """Base statement: (Match, Season) pairs attributed to ``section``."""
    return (
        select(Match, Season)
        .join(Season, Match.season_id == Season.id)
        .join(RefereeProfile, RefereeProfile.owner_id == Match.owner_id, isouter=True)
        .where(_ATTRIBUTED_SECTION == section, Match.status == MatchStatus.PLAYED)
    )


def section_matches(
    session: Session, section: str, season: str | None = None
) -> list[tuple[Match, Season]]:
    """All played matches attributed to the section, newest first.

    ``section`` must already be normalized (see ``models.normalize_section``).
    """
    stmt = _matches_in_section(section)
    if season:
        stmt = stmt.where(Season.label == season)
    stmt = stmt.order_by(Match.match_date.desc())
    return list(session.exec(stmt).all())


def section_profiles(session: Session, section: str) -> list[RefereeProfile]:
    """Profiles of the section's *current* members (profile section matches)."""
    stmt = select(RefereeProfile).where(func.upper(func.trim(RefereeProfile.section)) == section)
    return list(session.exec(stmt).all())


def profiles_by_owner(session: Session, owner_ids: set[str]) -> dict[str, RefereeProfile]:
    """Profiles for the given owners regardless of their current section.

    Needed to name transferred referees: their matches stay attributed to the
    old section while their profile already carries the new one.
    """
    if not owner_ids:
        return {}
    stmt = select(RefereeProfile).where(RefereeProfile.owner_id.in_(owner_ids))
    return {p.owner_id: p for p in session.exec(stmt).all()}


def section_season_labels(session: Session, section: str) -> list[str]:
    """Distinct season labels having matches attributed to the section, desc."""
    stmt = (
        select(Season.label)
        .join(Match, Match.season_id == Season.id)
        .join(RefereeProfile, RefereeProfile.owner_id == Match.owner_id, isouter=True)
        .where(_ATTRIBUTED_SECTION == section, Match.status == MatchStatus.PLAYED)
        .distinct()
        .order_by(Season.label.desc())
    )
    return list(session.exec(stmt).all())
