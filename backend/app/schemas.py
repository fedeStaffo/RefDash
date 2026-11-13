"""Request/response schemas for the API (separate from DB table models)."""

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.app.models import Leg, MatchStatus, Role

# Loose e-mail shape check (full validation is not the goal — the allow-list
# is the real gate; this just rejects obvious garbage with a 422).
_EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class AuthRegisterRequest(BaseModel):
    email: str = Field(pattern=_EMAIL_PATTERN, max_length=254)
    # Server-side password policy: 8..72 chars (bcrypt's hard input limit).
    password: str = Field(min_length=8, max_length=72)

    @field_validator("password")
    @classmethod
    def _within_bcrypt_byte_limit(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("password must be at most 72 bytes")
        return value


class AuthLoginRequest(BaseModel):
    # No password constraints here: a wrong-length password must yield the same
    # generic 401 as a wrong password, not a distinguishable 422.
    email: str = Field(max_length=254)
    password: str = Field(max_length=1024)


class AuthRefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=1, max_length=512)


class MatchCreate(BaseModel):
    season_label: str
    role: Role
    match_date: date
    category: str
    category_code: str | None = None
    matchday: int | None = None
    leg: Leg | None = None
    home_team: str
    away_team: str
    result: str | None = None
    status: MatchStatus = MatchStatus.PLAYED
    declared_amount: Decimal | None = Field(default=None, examples=["54.00"])
    reimbursement_received: bool = False
    received_date: date | None = None
    received_amount: Decimal | None = Field(default=None, examples=["54.00"])
    notes: str | None = None


class MatchUpdate(BaseModel):
    """All fields optional: only provided fields are updated (PATCH semantics)."""

    role: Role | None = None
    match_date: date | None = None
    category: str | None = None
    category_code: str | None = None
    matchday: int | None = None
    leg: Leg | None = None
    home_team: str | None = None
    away_team: str | None = None
    result: str | None = None
    status: MatchStatus | None = None
    declared_amount: Decimal | None = Field(default=None, examples=["54.00"])
    reimbursement_received: bool | None = None
    received_date: date | None = None
    received_amount: Decimal | None = Field(default=None, examples=["54.00"])
    notes: str | None = None


class MatchRead(BaseModel):
    id: int
    season_id: int
    season_label: str
    role: Role
    match_date: date
    category: str
    category_code: str | None
    matchday: int | None
    leg: Leg | None
    home_team: str
    away_team: str
    result: str | None
    status: MatchStatus
    declared_amount: Decimal | None = Field(examples=["54.00"])
    reimbursement_received: bool
    received_date: date | None
    received_amount: Decimal | None = Field(examples=["54.00"])
    notes: str | None


class SeasonRead(BaseModel):
    id: int
    label: str


class ProfileUpdate(BaseModel):
    """Only contact fields are manually editable. Everything else comes from
    the PDF header (``crud.upsert_profile_from_parsed``) and is locked so
    referees cannot break the admin section attribution — a payload with any
    other field is rejected with 422 (``extra="forbid"``)."""

    model_config = ConfigDict(extra="forbid")

    email: str | None = None
    phone: str | None = None


class ImportSummary(BaseModel):
    season_label: str
    imported: int
    updated: int
    skipped: int
    excluded: int = 0  # substitutions / refused appointments, not stored
    total_parsed: int


class MeRead(BaseModel):
    """Who the caller is: role drives which frontend pages are shown."""

    email: str
    role: Literal["referee", "admin"]
    section: str | None = None  # set only for admins


# Admin (section) schemas. Deliberately field-by-field — never built from
# Match.model_dump() — so per-match data and especially `notes` (private to
# the referee) can never leak into an admin response.


class SectionSummary(BaseModel):
    section: str
    referee_count: int
    total_matches: int
    received_count: int
    pending_count: int
    expected_total: float
    received_total: float
    pending_total: float
    collected_pct: float


class SectionRefereeRow(BaseModel):
    """Per-referee aggregate row for the admin table (no match-level data).

    Carries the profile anagraphics + contacts for the "Ricerca associati"
    directory; all profile fields are None when the owner has no profile.
    """

    full_name: str
    qualification: str | None = None
    seniority: int | None = None
    birth_date: date | None = None
    age: int | None = None
    medical_cert_expiry: date | None = None
    email: str | None = None
    phone: str | None = None
    matches_count: int
    expected_total: float
    received_total: float
    pending_total: float
    pending_count: int
    oldest_pending_date: date | None = None
