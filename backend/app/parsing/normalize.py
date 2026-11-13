"""Normalization helpers shared by the PDF parser.

Converts raw textual tokens from the "Scheda Tecnica" PDF into the
typed values used by the data model.
"""

import hashlib
import re
from datetime import date
from decimal import Decimal

from backend.app.models import Leg, MatchStatus, Role

# Status strings as printed in the PDF -> enum.
STATUS_BY_TEXT = {
    "sostituzione d'ufficio": MatchStatus.SUBSTITUTION,
    "rifiutata giustificato": MatchStatus.REFUSED,
}

_AMOUNT_RE = re.compile(r"^\d{1,4}(?:\.\d{3})*,\d{2}$")
_DATE_RE = re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")
_RESULT_RE = re.compile(r"^\d+-\d+$")
_CATEGORY_CODE_RE = re.compile(r"^(.*?)\s*\(([^)]*)\)\s*$")


def parse_role(token: str) -> Role | None:
    try:
        return Role(token.strip().upper())
    except ValueError:
        return None


def parse_date(token: str) -> date | None:
    m = _DATE_RE.match(token.strip())
    if not m:
        return None
    day, month, year = (int(g) for g in m.groups())
    try:
        return date(year, month, day)
    except ValueError:
        return None


def parse_amount(token: str) -> Decimal | None:
    """Convert an Italian-formatted amount ('1.234,56' / '54,00') to Decimal."""
    token = token.strip()
    if not _AMOUNT_RE.match(token):
        return None
    normalized = token.replace(".", "").replace(",", ".")
    return Decimal(normalized)


def is_amount(token: str) -> bool:
    return bool(_AMOUNT_RE.match(token.strip()))


def is_result(token: str) -> bool:
    return bool(_RESULT_RE.match(token.strip()))


def parse_leg(token: str) -> Leg | None:
    try:
        return Leg(token.strip().upper())
    except ValueError:
        return None


def split_category(raw: str) -> tuple[str, str | None]:
    """Split 'PROMOZIONE (B)' -> ('PROMOZIONE', 'B'); empty code -> None."""
    m = _CATEGORY_CODE_RE.match(raw.strip())
    if not m:
        return raw.strip(), None
    name = m.group(1).strip()
    code = m.group(2).strip() or None
    return name, code


def parse_status(text: str) -> MatchStatus:
    return STATUS_BY_TEXT.get(text.strip().lower(), MatchStatus.PLAYED)


def make_natural_key(
    season_label: str,
    match_date: date,
    role: Role,
    category_code: str | None,
    matchday: int | None,
    leg: Leg | None,
    home_team: str,
    away_team: str,
    occurrence: int = 0,
) -> str:
    """Stable hash used to deduplicate matches across re-imports.

    ``occurrence`` distinguishes otherwise-identical rows (e.g. tournament
    placeholder matches with the same date/role/teams that legitimately appear
    multiple times). The Nth identical row in the document keeps occurrence N,
    so a re-import of the same document maps row-for-row onto existing records.
    """
    parts = [
        season_label,
        match_date.isoformat(),
        role.value,
        category_code or "",
        str(matchday if matchday is not None else ""),
        leg.value if leg else "",
        home_team.strip().upper(),
        away_team.strip().upper(),
        str(occurrence),
    ]
    raw = "|".join(parts)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()
