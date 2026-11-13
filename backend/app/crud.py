"""Reusable database operations.

Every operation is scoped to a single owner (``owner_id`` = the Supabase user
id from the JWT ``sub`` claim). Callers must pass the authenticated user's id;
no function ever returns or mutates another user's rows. The single exception
is the import identity guard (``_check_sheet_identity``), which compares the
sheet header against other owners' profile names to prevent two accounts from
claiming the same referee — it exposes nothing and mutates nothing.
"""

from datetime import datetime, time

from sqlalchemy import func
from sqlmodel import Session, select

from backend.app import config
from backend.app.models import (
    ImportEvent,
    Match,
    MatchStatus,
    RefereeProfile,
    Season,
    normalize_person_name,
    normalize_section,
    utcnow_naive,
)
from backend.app.parsing import normalize
from backend.app.parsing.pdf_parser import ParsedSheet
from backend.app.schemas import ImportSummary, MatchCreate, MatchUpdate, ProfileUpdate

# Fields refreshed from the PDF on re-import. User enrichment fields
# (reimbursement_received, received_date, received_amount, notes) are never in
# this list, so a re-import never overwrites them.
_PDF_FIELDS = (
    "role",
    "match_date",
    "category",
    "category_code",
    "matchday",
    "leg",
    "home_team",
    "away_team",
    "result",
    "status",
    "declared_amount",
)


class QuotaExceeded(Exception):
    """Raised when an operation would exceed a per-user quota."""


class IdentityConflict(Exception):
    """Raised when an imported sheet's identity clashes with existing profiles.

    ``code`` is machine-readable for the frontend: ``identity_mismatch`` (the
    sheet belongs to someone other than the account's current profile) or
    ``identity_taken`` (first import, but another account already holds this
    referee identity).
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


# --- Quota helpers --------------------------------------------------------


def count_matches(session: Session, owner_id: str) -> int:
    return session.exec(
        select(func.count()).select_from(Match).where(Match.owner_id == owner_id)
    ).one()


def count_uploads_today(session: Session, owner_id: str) -> int:
    """Number of successful imports recorded for this user since UTC midnight."""
    day_start = datetime.combine(utcnow_naive().date(), time.min)
    return session.exec(
        select(func.count())
        .select_from(ImportEvent)
        .where(ImportEvent.owner_id == owner_id, ImportEvent.created_at >= day_start)
    ).one()


def log_import_event(
    session: Session, owner_id: str, filename: str | None, byte_size: int, imported_count: int
) -> None:
    session.add(
        ImportEvent(
            owner_id=owner_id,
            filename=filename,
            byte_size=byte_size,
            imported_count=imported_count,
        )
    )
    session.commit()


# --- Seasons --------------------------------------------------------------


def get_or_create_season(session: Session, owner_id: str, label: str) -> Season:
    season = session.exec(
        select(Season).where(Season.owner_id == owner_id, Season.label == label)
    ).first()
    if season is None:
        season = Season(owner_id=owner_id, label=label)
        session.add(season)
        session.commit()
        session.refresh(season)
    return season


def list_seasons(session: Session, owner_id: str) -> list[Season]:
    return list(
        session.exec(
            select(Season).where(Season.owner_id == owner_id).order_by(Season.label.desc())
        ).all()
    )


# --- Profile --------------------------------------------------------------


def get_profile(session: Session, owner_id: str) -> RefereeProfile | None:
    return session.exec(select(RefereeProfile).where(RefereeProfile.owner_id == owner_id)).first()


def upsert_profile_from_parsed(session: Session, owner_id: str, parsed) -> RefereeProfile:
    profile = get_profile(session, owner_id)
    if profile is None:
        profile = RefereeProfile(owner_id=owner_id, full_name=parsed.full_name)
        session.add(profile)
    for field_name in (
        "full_name",
        "section",
        "birth_date",
        "birth_place",
        "qualification",
        "seniority",
        "medical_cert_expiry",
        "email",
        "phone",
    ):
        value = getattr(parsed, field_name, None)
        if value is not None:
            setattr(profile, field_name, value)
    session.commit()
    session.refresh(profile)
    return profile


def update_profile(session: Session, owner_id: str, data: ProfileUpdate) -> RefereeProfile:
    """Apply contact-field edits to an existing profile (router guarantees it)."""
    profile = get_profile(session, owner_id)
    for field_name, value in data.model_dump(exclude_unset=True).items():
        setattr(profile, field_name, value)
    session.commit()
    session.refresh(profile)
    return profile


# --- Imports --------------------------------------------------------------


def _is_same_person(profile: RefereeProfile, parsed) -> bool:
    """Whether a stored profile and a parsed header identify the same referee.

    Same person = same normalized full name, and the birth dates do not
    provably differ (a missing birth date on either side is not a mismatch,
    so genuine homonyms are distinguishable only when both dates are known).
    """
    if normalize_person_name(profile.full_name) != normalize_person_name(parsed.full_name):
        return False
    if (
        profile.birth_date is not None
        and parsed.birth_date is not None
        and profile.birth_date != parsed.birth_date
    ):
        return False
    return True


def _check_sheet_identity(session: Session, owner_id: str, parsed) -> None:
    """Reject sheets that belong to a different referee (``IdentityConflict``).

    - With an existing profile, the sheet header must identify the same person:
      you cannot import someone else's Scheda Tecnica onto your account. The
      only way to change identity is a full data reset (DELETE /api/data).
    - On the first import (no profile), the identity must not already belong to
      another account, so two users can never claim the same referee.

    NOTE: the second check deliberately reads other owners' profiles — the one
    exception to this module's owner-scoping invariant. It only compares
    name/birth date and never returns or exposes another user's data (the
    error message is generic on purpose).
    """
    own = get_profile(session, owner_id)
    if own is not None:
        if not _is_same_person(own, parsed):
            raise IdentityConflict(
                "identity_mismatch",
                f"The sheet belongs to a different referee ({parsed.full_name}); "
                "delete your data first to change the profile identity",
            )
        return
    others = session.exec(select(RefereeProfile).where(RefereeProfile.owner_id != owner_id))
    for other in others:
        if _is_same_person(other, parsed):
            raise IdentityConflict(
                "identity_taken",
                "This referee identity is already registered by another account",
            )


def import_sheet(session: Session, owner_id: str, sheet: ParsedSheet) -> ImportSummary:
    """Upsert a parsed sheet for one user. Re-imports preserve enrichment fields.

    Raises ``QuotaExceeded`` if the import would push the user above
    ``max_matches_per_user`` (the whole import is rejected, nothing is stored)
    and ``IdentityConflict`` if the sheet header identifies a referee other
    than the account's profile (or one already claimed by another account).
    Sheets without a parsable header cannot be identity-checked and import
    as before (they only ever affect the caller's own data).
    """
    if sheet.profile is not None:
        _check_sheet_identity(session, owner_id, sheet.profile)
        upsert_profile_from_parsed(session, owner_id, sheet.profile)

    # Section stamped on every match from the PDF header, so a referee who
    # transfers sections leaves past matches attributed to the old section.
    sheet_section: str | None = None
    if sheet.profile is not None and sheet.profile.section:
        sheet_section = normalize_section(sheet.profile.section)

    season = get_or_create_season(session, owner_id, sheet.season_label)

    # Only actual performances are stored: substitutions and refused
    # appointments are not real matches, so they are excluded entirely.
    performances = [pm for pm in sheet.matches if pm.status == MatchStatus.PLAYED]
    excluded = len(sheet.matches) - len(performances)

    existing_count = count_matches(session, owner_id)
    max_matches = config.settings.max_matches_per_user

    imported = updated = skipped = 0
    # Track how many times each identical row has been seen in this document so
    # legitimate duplicates (tournament placeholders) get distinct keys.
    occurrences: dict[tuple, int] = {}
    for pm in performances:
        base = (
            pm.match_date,
            pm.role,
            pm.category_code,
            pm.matchday,
            pm.leg,
            pm.home_team.strip().upper(),
            pm.away_team.strip().upper(),
        )
        occurrence = occurrences.get(base, 0)
        occurrences[base] = occurrence + 1
        natural_key = normalize.make_natural_key(
            season.label,
            pm.match_date,
            pm.role,
            pm.category_code,
            pm.matchday,
            pm.leg,
            pm.home_team,
            pm.away_team,
            occurrence,
        )
        existing = session.exec(
            select(Match).where(Match.owner_id == owner_id, Match.natural_key == natural_key)
        ).first()
        if existing is None:
            if existing_count + imported >= max_matches:
                raise QuotaExceeded(
                    f"Import would exceed the limit of {max_matches} matches per user."
                )
            match = Match(
                owner_id=owner_id,
                season_id=season.id,
                natural_key=natural_key,
                role=pm.role,
                match_date=pm.match_date,
                category=pm.category,
                category_code=pm.category_code,
                matchday=pm.matchday,
                leg=pm.leg,
                home_team=pm.home_team,
                away_team=pm.away_team,
                result=pm.result,
                status=pm.status,
                declared_amount=pm.declared_amount,
                section=sheet_section,
            )
            session.add(match)
            imported += 1
        else:
            # Refresh PDF-sourced fields only; keep user enrichment intact.
            changed = False
            for field_name in _PDF_FIELDS:
                new_value = getattr(pm, field_name)
                if getattr(existing, field_name) != new_value:
                    setattr(existing, field_name, new_value)
                    changed = True
            # Section comes from the sheet header (not the parsed row):
            # re-stamp it too, last-write-wins like the other PDF fields.
            if sheet_section is not None and existing.section != sheet_section:
                existing.section = sheet_section
                changed = True
            if changed:
                session.add(existing)
                updated += 1
            else:
                skipped += 1

    session.commit()
    return ImportSummary(
        season_label=season.label,
        imported=imported,
        updated=updated,
        skipped=skipped,
        excluded=excluded,
        total_parsed=len(sheet.matches),
    )


# --- Matches --------------------------------------------------------------


def list_matches(
    session: Session,
    owner_id: str,
    season: str | None = None,
    role: str | None = None,
    category: str | None = None,
    status: str | None = None,
    received: bool | None = None,
) -> list[Match]:
    # Non-performance appointments (substitutions/refused) are never returned.
    stmt = select(Match, Season).where(
        Match.season_id == Season.id,
        Match.owner_id == owner_id,
        Match.status == MatchStatus.PLAYED,
    )
    if season:
        stmt = stmt.where(Season.label == season)
    if role:
        stmt = stmt.where(Match.role == role)
    if category:
        stmt = stmt.where(Match.category == category)
    if status:
        stmt = stmt.where(Match.status == status)
    if received is not None:
        stmt = stmt.where(Match.reimbursement_received == received)
    stmt = stmt.order_by(Match.match_date.desc())
    return list(session.exec(stmt).all())


def get_match(session: Session, owner_id: str, match_id: int) -> Match | None:
    match = session.get(Match, match_id)
    if match is None or match.owner_id != owner_id:
        return None
    return match


def create_match(session: Session, owner_id: str, data: MatchCreate) -> Match:
    if count_matches(session, owner_id) >= config.settings.max_matches_per_user:
        raise QuotaExceeded(
            f"You have reached the limit of {config.settings.max_matches_per_user} matches."
        )
    season = get_or_create_season(session, owner_id, data.season_label)
    # Find the first free occurrence so manual entries never collide with
    # imported rows that share the same identity.
    occurrence = 0
    while True:
        natural_key = normalize.make_natural_key(
            season.label,
            data.match_date,
            data.role,
            data.category_code,
            data.matchday,
            data.leg,
            data.home_team,
            data.away_team,
            occurrence,
        )
        clash = session.exec(
            select(Match).where(Match.owner_id == owner_id, Match.natural_key == natural_key)
        ).first()
        if clash is None:
            break
        occurrence += 1
    # Manual entries have no PDF header: attribute them to the referee's
    # current section, if a profile with a section exists.
    profile = get_profile(session, owner_id)
    section = normalize_section(profile.section) if profile and profile.section else None
    match = Match(
        owner_id=owner_id,
        season_id=season.id,
        natural_key=natural_key,
        section=section,
        **data.model_dump(exclude={"season_label"}),
    )
    session.add(match)
    session.commit()
    session.refresh(match)
    return match


def update_match(session: Session, match: Match, data: MatchUpdate) -> Match:
    for field_name, value in data.model_dump(exclude_unset=True).items():
        setattr(match, field_name, value)
    session.add(match)
    session.commit()
    session.refresh(match)
    return match


def delete_match(session: Session, match: Match) -> None:
    session.delete(match)
    session.commit()


def delete_all_data(session: Session, owner_id: str) -> dict[str, int]:
    """Wipe every row belonging to one user. Returns how many rows were removed."""
    matches = session.exec(select(Match).where(Match.owner_id == owner_id)).all()
    seasons = session.exec(select(Season).where(Season.owner_id == owner_id)).all()
    profiles = session.exec(select(RefereeProfile).where(RefereeProfile.owner_id == owner_id)).all()
    counts = {
        "matches": len(matches),
        "seasons": len(seasons),
        "profiles": len(profiles),
    }
    # Delete matches first: they reference seasons via FK.
    for obj in [*matches, *seasons, *profiles]:
        session.delete(obj)
    session.commit()
    return counts
