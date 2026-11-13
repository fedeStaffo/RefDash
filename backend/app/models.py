"""Database models (SQLModel) and shared enums.

Note on language convention: all code identifiers are in English. User-facing
strings (Italian) live in the Streamlit frontend, not here.
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, SQLModel


def utcnow_naive() -> datetime:
    """Current UTC time without tzinfo (stored consistently across the app)."""
    return datetime.now(UTC).replace(tzinfo=None)


def normalize_section(value: str) -> str:
    """Canonical form for AIA section names (free text from PDF headers / env)."""
    return value.strip().upper()


def normalize_person_name(value: str) -> str:
    """Canonical form for a referee's full name, used for identity comparisons
    (collapse whitespace + upper-case, tolerant to spacing/case variations)."""
    return " ".join(value.split()).upper()


class Role(StrEnum):
    """Referee role for a given appointment (ATT. column in the PDF)."""

    AR = "AR"  # Arbitro (center referee)
    AA1 = "AA1"  # Assistente Arbitro 1
    AA2 = "AA2"  # Assistente Arbitro 2
    TU = "TU"  # Tutor arbitrale (referee tutor/observer)


class Leg(StrEnum):
    """First or second half of the season (A = andata, R = ritorno)."""

    A = "A"
    R = "R"


class MatchStatus(StrEnum):
    """Whether the appointment was actually officiated (STATO column)."""

    PLAYED = "PLAYED"  # empty STATO in the PDF -> regularly officiated
    SUBSTITUTION = "SUBSTITUTION"  # "Sostituzione d'ufficio"
    REFUSED = "REFUSED"  # "Rifiutata Giustificato"


class ReimbursementState(StrEnum):
    """Derived reimbursement state used by statistics (not stored)."""

    NOT_APPLICABLE = "NOT_APPLICABLE"  # not played, or no declared amount
    PENDING = "PENDING"  # amount declared but not yet received
    RECEIVED = "RECEIVED"  # user marked it as received


class LocalUser(SQLModel, table=True):
    """Account for the local auth provider (used when Supabase is not configured).

    The `id` (uuid4 string) becomes the JWT `sub` claim, i.e. the `owner_id`
    used to scope all data — same contract as a Supabase user id.
    """

    __tablename__ = "local_user"

    id: str = Field(primary_key=True)
    email: str = Field(index=True, unique=True)  # stored lower-case
    password_hash: str  # bcrypt
    created_at: datetime = Field(default_factory=utcnow_naive)


class LocalRefreshToken(SQLModel, table=True):
    """Opaque refresh tokens for the local auth provider (rotated on use)."""

    __tablename__ = "local_refresh_token"

    id: int | None = Field(default=None, primary_key=True)
    token_hash: str = Field(index=True, unique=True)  # sha256 of the opaque token
    user_id: str = Field(index=True)
    expires_at: datetime
    revoked: bool = False


class RefereeProfile(SQLModel, table=True):
    """One profile per user, populated/updated from the PDF header."""

    __tablename__ = "referee_profile"

    id: int | None = Field(default=None, primary_key=True)
    owner_id: str = Field(index=True, unique=True)  # Supabase user id (JWT sub)
    full_name: str
    section: str | None = None
    birth_date: date | None = None
    birth_place: str | None = None
    qualification: str | None = None
    seniority: int | None = None
    medical_cert_expiry: date | None = None
    email: str | None = None
    phone: str | None = None


class Season(SQLModel, table=True):
    __tablename__ = "season"
    # Season labels are unique per user, not globally.
    __table_args__ = (UniqueConstraint("owner_id", "label", name="uq_season_owner_label"),)

    id: int | None = Field(default=None, primary_key=True)
    owner_id: str = Field(index=True)  # Supabase user id (JWT sub)
    label: str = Field(index=True)  # e.g. "2025/2026"


class Match(SQLModel, table=True):
    __tablename__ = "match"
    # Natural keys deduplicate within a single user's data, not globally.
    __table_args__ = (
        UniqueConstraint("owner_id", "natural_key", name="uq_match_owner_natural_key"),
    )

    id: int | None = Field(default=None, primary_key=True)
    owner_id: str = Field(index=True)  # Supabase user id (JWT sub)
    season_id: int = Field(foreign_key="season.id", index=True)

    # Match identity / metadata (from PDF)
    role: Role
    match_date: date = Field(index=True)
    category: str
    category_code: str | None = None
    matchday: int | None = None
    leg: Leg | None = None
    home_team: str
    away_team: str
    result: str | None = None
    status: MatchStatus = MatchStatus.PLAYED
    # Section the match belongs to, stamped at import time from the PDF header
    # (normalized). Kept per-match so a referee who transfers sections leaves
    # their history attributed to the section where it happened. Nullable:
    # legacy rows and manual entries fall back to the profile section.
    section: str | None = Field(default=None, index=True)

    # Reimbursement data. Amounts are stored as money (2 decimal places) so the
    # API returns clean values like "54.00" rather than "54.0000000000".
    declared_amount: Decimal | None = Field(default=None, max_digits=8, decimal_places=2)
    reimbursement_received: bool = False  # user enrichment
    received_date: date | None = None
    received_amount: Decimal | None = Field(default=None, max_digits=8, decimal_places=2)
    notes: str | None = None

    # Deduplication key for idempotent re-imports (unique per owner, see
    # __table_args__).
    natural_key: str = Field(index=True)


class ImportEvent(SQLModel, table=True):
    """Audit/quota log: one row per successful PDF import, per user.

    Used to enforce the per-user daily upload quota and to keep a lightweight
    trail of what was imported (filenames/sizes, never the PDF bytes).
    """

    __tablename__ = "import_event"

    id: int | None = Field(default=None, primary_key=True)
    owner_id: str = Field(index=True)
    created_at: datetime = Field(default_factory=utcnow_naive, index=True)
    filename: str | None = None
    byte_size: int = 0
    imported_count: int = 0
