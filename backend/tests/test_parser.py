"""Tests for the PDF parser against the real sample sheet."""

from datetime import date
from decimal import Decimal

from backend.app.models import Leg, MatchStatus, Role
from backend.app.parsing import normalize
from backend.app.parsing.pdf_parser import parse_pdf_file


def test_parses_all_rows(sample_pdf_path):
    sheet = parse_pdf_file(sample_pdf_path)
    assert sheet.season_label == "2025/2026"
    # 22 rows on page 1 + 25 on page 2.
    assert len(sheet.matches) == 47


def test_profile_header(sample_pdf_path):
    # The sample sheet is a real (private) one: assert the shape of the parsed
    # header, never the personal values themselves.
    profile = parse_pdf_file(sample_pdf_path).profile
    assert profile is not None
    assert profile.full_name and profile.full_name.isupper()
    assert profile.section and profile.section.isupper()
    assert profile.qualification and profile.qualification.startswith("ARBITRO")
    assert isinstance(profile.seniority, int) and profile.seniority > 0
    assert isinstance(profile.birth_date, date)
    assert isinstance(profile.medical_cert_expiry, date)
    assert profile.email and "@" in profile.email


def test_first_row_fields(sample_pdf_path):
    first = parse_pdf_file(sample_pdf_path).matches[0]
    assert first.role in set(Role)
    assert isinstance(first.match_date, date)
    assert first.category == "TORNEO LND"
    assert first.category_code is None
    assert first.home_team and first.away_team
    assert first.home_team != first.away_team
    assert isinstance(first.declared_amount, Decimal) and first.declared_amount > 0
    assert first.status == MatchStatus.PLAYED


def test_category_code_and_leg(sample_pdf_path):
    matches = parse_pdf_file(sample_pdf_path).matches
    promo = next(m for m in matches if m.category == "PROMOZIONE" and m.matchday == 14)
    assert promo.category_code in {"A", "B"}
    assert promo.leg in {Leg.A, Leg.R}


def test_status_recognition(sample_pdf_path):
    matches = parse_pdf_file(sample_pdf_path).matches
    statuses = {m.status for m in matches}
    assert MatchStatus.SUBSTITUTION in statuses
    assert MatchStatus.REFUSED in statuses
    # Rows with a non-played status carry no declared amount.
    for m in matches:
        if m.status != MatchStatus.PLAYED:
            assert m.declared_amount is None


def test_amounts_present_for_played(sample_pdf_path):
    matches = parse_pdf_file(sample_pdf_path).matches
    played_with_amount = [
        m for m in matches if m.status == MatchStatus.PLAYED and m.declared_amount
    ]
    assert len(played_with_amount) > 20


def test_parses_tutor_rows(sample_pdf_tutor_path):
    sheet = parse_pdf_file(sample_pdf_tutor_path)
    assert sheet.season_label == "2024/2025"
    tutor_rows = [m for m in sheet.matches if m.role == Role.TU]
    assert len(tutor_rows) == 4
    # Two TU rows are real performances (with amount), two are substitutions.
    played = [m for m in tutor_rows if m.status == MatchStatus.PLAYED]
    assert len(played) == 2
    assert all(m.declared_amount == Decimal("30.00") for m in played)


def test_normalize_amount():
    assert normalize.parse_amount("54,00") == Decimal("54.00")
    assert normalize.parse_amount("1.234,56") == Decimal("1234.56")
    assert normalize.parse_amount("not-a-number") is None


def test_normalize_split_category():
    assert normalize.split_category("PROMOZIONE (B)") == ("PROMOZIONE", "B")
    assert normalize.split_category("TORNEO LND ()") == ("TORNEO LND", None)
