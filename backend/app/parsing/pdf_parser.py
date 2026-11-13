"""Parser for the "Scheda Tecnica" PDF (one season per file).

Layout notes (derived empirically from the real document):
- Each match row spans three text lines: the home team sits slightly *above*
  the anchor line, the anchor line carries role/date/category/matchday/result/
  status/amount, and the away team sits slightly *below*.
- Columns are separated by stable x bands (left edge `x0` of each word).

The parser groups words by vertical position, finds the anchor lines (those
carrying a role token + a date), and assigns the surrounding words to columns
by their x band. Home/away teams are disambiguated by being above/below the
anchor line.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

import pdfplumber

from backend.app.models import Leg, MatchStatus, Role
from backend.app.parsing import normalize

# Column x-bands by word left edge (x0). Calibrated to the Scheda Tecnica layout.
COL_ROLE = (0, 45)
COL_DATE = (45, 88)
COL_CATEGORY = (88, 188)
COL_GIORN = (188, 225)
COL_GARA = (225, 380)
COL_RESULT = (380, 415)
COL_STATUS = (415, 488)
COL_AMOUNT = (488, 1000)

# Vertical window (points) around an anchor line within which satellite words
# (wrapped category/status, home/away team lines) belong to the same match.
ROW_WINDOW = 12.0
# Words clustered within this vertical distance are considered the same line.
LINE_TOL = 3.0

_ROLE_TOKENS = {r.value for r in Role}


@dataclass
class ParsedMatch:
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
    declared_amount: Decimal | None


@dataclass
class ParsedProfile:
    full_name: str
    section: str | None = None
    birth_date: date | None = None
    birth_place: str | None = None
    qualification: str | None = None
    seniority: int | None = None
    medical_cert_expiry: date | None = None
    email: str | None = None
    phone: str | None = None


@dataclass
class ParsedSheet:
    season_label: str
    profile: ParsedProfile | None
    matches: list[ParsedMatch] = field(default_factory=list)


def _in_band(x0: float, band: tuple[float, float]) -> bool:
    return band[0] <= x0 < band[1]


def _y(word: dict) -> float:
    return (word["top"] + word["bottom"]) / 2


def _join(words: list[dict]) -> str:
    """Join words in natural reading order (top-to-bottom, left-to-right)."""
    ordered = sorted(words, key=lambda w: (round(_y(w) / LINE_TOL), w["x0"]))
    return " ".join(w["text"] for w in ordered).strip()


def _parse_header(text: str) -> tuple[str | None, ParsedProfile | None]:
    """Parse season label and referee profile from the page-1 text."""
    season_match = re.search(r"STAGIONE\s+(\d{4}/\d{4})", text)
    season_label = season_match.group(1) if season_match else None

    name_match = re.search(r"Associato\s+(.+?)\s+Sezione", text)
    if not name_match:
        return season_label, None

    profile = ParsedProfile(full_name=name_match.group(1).strip())

    if m := re.search(r"Sezione\s+di\s+(.+?)\s+Nato", text):
        profile.section = m.group(1).strip()
    if m := re.search(r"Nato\s+il\s+(\d{2}/\d{2}/\d{4})\s+a\s+(.+?)\s+Qualifica", text):
        profile.birth_date = normalize.parse_date(m.group(1))
        profile.birth_place = m.group(2).strip()
    if m := re.search(r"Qualifica\s+(.+?)\s+Anzianità", text):
        profile.qualification = m.group(1).strip()
    if m := re.search(r"Anzianità\s+(\d+)", text):
        profile.seniority = int(m.group(1))
    if m := re.search(r"Scadenza\s+certificato\s+medico\s+(\d{2}/\d{2}/\d{4})", text):
        profile.medical_cert_expiry = normalize.parse_date(m.group(1))
    if m := re.search(r"[\w.+-]+@[\w.-]+\.\w+", text):
        profile.email = m.group(0).strip()
    if m := re.search(r"(\+39[\d ]{6,})", text):
        profile.phone = m.group(1).strip()

    return season_label, profile


def _cluster_lines(words: list[dict]) -> list[list[dict]]:
    """Group words into horizontal lines by vertical proximity."""
    lines: list[list[dict]] = []
    for word in sorted(words, key=_y):
        if lines and abs(_y(word) - _y(lines[-1][0])) <= LINE_TOL:
            lines[-1].append(word)
        else:
            lines.append([word])
    return lines


def _parse_match(anchor_y: float, window_words: list[dict]) -> ParsedMatch | None:
    cols: dict[str, list[dict]] = {
        "role": [],
        "date": [],
        "category": [],
        "giorn": [],
        "home": [],
        "away": [],
        "result": [],
        "status": [],
        "amount": [],
    }
    for word in window_words:
        x0 = word["x0"]
        wy = _y(word)
        if _in_band(x0, COL_ROLE):
            cols["role"].append(word)
        elif _in_band(x0, COL_DATE):
            cols["date"].append(word)
        elif _in_band(x0, COL_CATEGORY):
            cols["category"].append(word)
        elif _in_band(x0, COL_GIORN):
            cols["giorn"].append(word)
        elif _in_band(x0, COL_GARA):
            if wy < anchor_y - 2:
                cols["home"].append(word)
            elif wy > anchor_y + 2:
                cols["away"].append(word)
        elif _in_band(x0, COL_RESULT):
            cols["result"].append(word)
        elif _in_band(x0, COL_STATUS):
            cols["status"].append(word)
        elif _in_band(x0, COL_AMOUNT):
            cols["amount"].append(word)

    role = normalize.parse_role(_join(cols["role"]))
    match_date = normalize.parse_date(_join(cols["date"]))
    if role is None or match_date is None:
        return None

    category_raw = _join(cols["category"])
    category, category_code = normalize.split_category(category_raw)

    matchday, leg = None, None
    for token in _join(cols["giorn"]).split():
        if token.isdigit():
            matchday = int(token)
        elif (parsed_leg := normalize.parse_leg(token)) is not None:
            leg = parsed_leg
    # Tournaments use matchday 0 with no real giornata; keep as None.
    if matchday == 0:
        matchday = None

    home_team = _join(cols["home"])
    away_team = _join(cols["away"])

    result_text = _join(cols["result"])
    result = result_text if normalize.is_result(result_text) else None

    status = normalize.parse_status(_join(cols["status"]))
    declared_amount = normalize.parse_amount(_join(cols["amount"]))

    return ParsedMatch(
        role=role,
        match_date=match_date,
        category=category,
        category_code=category_code,
        matchday=matchday,
        leg=leg,
        home_team=home_team,
        away_team=away_team,
        result=result,
        status=status,
        declared_amount=declared_amount,
    )


def parse_pdf_bytes(data: bytes) -> ParsedSheet:
    """Parse a PDF (given as bytes) into a structured ParsedSheet."""
    import io

    season_label: str | None = None
    profile: ParsedProfile | None = None
    matches: list[ParsedMatch] = []

    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page_index, page in enumerate(pdf.pages):
            words = page.extract_words(use_text_flow=False, keep_blank_chars=False)
            if page_index == 0:
                season_label, profile = _parse_header(page.extract_text() or "")

            # Find anchor lines: a role token + a date on the same line.
            for line in _cluster_lines(words):
                texts_by_band = {w["text"]: w["x0"] for w in line}
                has_role = any(
                    t in _ROLE_TOKENS and _in_band(x, COL_ROLE) for t, x in texts_by_band.items()
                )
                has_date = any(normalize.parse_date(w["text"]) for w in line)
                if not (has_role and has_date):
                    continue

                anchor_y = _y(line[0])
                window_words = [w for w in words if abs(_y(w) - anchor_y) <= ROW_WINDOW]
                parsed = _parse_match(anchor_y, window_words)
                if parsed is not None:
                    matches.append(parsed)

    return ParsedSheet(
        season_label=season_label or "UNKNOWN",
        profile=profile,
        matches=matches,
    )


def parse_pdf_file(path: str) -> ParsedSheet:
    with open(path, "rb") as fh:
        return parse_pdf_bytes(fh.read())
