"""API tests: import, CRUD, reimbursement marking, stats, idempotent re-import."""

from datetime import date
from decimal import Decimal

from sqlmodel import Session

from backend.app.models import MatchStatus, RefereeProfile, Role
from backend.app.parsing.pdf_parser import ParsedMatch, ParsedProfile, ParsedSheet
from backend.tests.conftest import make_user


def _seed_profile(client, **fields) -> None:
    """Insert a profile for the current user directly in the DB.

    Anagraphic fields are locked on PATCH /api/profile (they come from PDF
    import only), so tests seed the table directly instead of using the API.
    """
    import backend.app.database as database  # engine is reassigned per test DB

    owner_id = client.app.state.current_user.id
    fields.setdefault("full_name", "MARIO ROSSI")
    with Session(database.engine) as session:
        session.add(RefereeProfile(owner_id=owner_id, **fields))
        session.commit()


def _import_sample(client, sample_pdf_path) -> dict:
    with open(sample_pdf_path, "rb") as fh:
        resp = client.post(
            "/api/import/pdf",
            files={"file": ("Pacco.pdf", fh, "application/pdf")},
        )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_import_creates_matches_and_profile(client, sample_pdf_path):
    summary = _import_sample(client, sample_pdf_path)
    assert summary["season_label"] == "2025/2026"
    # 35 actual performances; the 12 substitutions/refused rows are excluded.
    assert summary["imported"] == 35
    assert summary["excluded"] == 12
    assert summary["total_parsed"] == 47

    matches = client.get("/api/matches").json()
    assert len(matches) == 35
    # Excluded appointments must never appear in the API.
    assert all(m["status"] == "PLAYED" for m in matches)

    profile = client.get("/api/profile").json()
    assert profile["full_name"]  # parsed from the (private) sheet header

    seasons = client.get("/api/seasons").json()
    assert [s["label"] for s in seasons] == ["2025/2026"]


def test_reimport_is_idempotent_and_preserves_enrichment(client, sample_pdf_path):
    _import_sample(client, sample_pdf_path)
    matches = client.get("/api/matches").json()
    target = next(m for m in matches if m["declared_amount"] and m["status"] == "PLAYED")

    client.patch(
        f"/api/matches/{target['id']}",
        json={"reimbursement_received": True, "received_date": "2026-01-15"},
    )

    summary = _import_sample(client, sample_pdf_path)
    assert summary["imported"] == 0
    assert summary["skipped"] == 35

    refreshed = client.get(f"/api/matches/{target['id']}").json()
    assert refreshed["reimbursement_received"] is True
    assert refreshed["received_date"] == "2026-01-15"


def test_match_crud(client):
    payload = {
        "season_label": "2025/2026",
        "role": "AR",
        "match_date": "2025-09-01",
        "category": "PROMOZIONE",
        "category_code": "A",
        "home_team": "TEAM A",
        "away_team": "TEAM B",
        "declared_amount": 63.0,
    }
    created = client.post("/api/matches", json=payload)
    assert created.status_code == 201
    match_id = created.json()["id"]

    updated = client.patch(f"/api/matches/{match_id}", json={"result": "2-1"})
    assert updated.json()["result"] == "2-1"

    assert client.delete(f"/api/matches/{match_id}").status_code == 204
    assert client.get(f"/api/matches/{match_id}").status_code == 404


def test_non_played_is_never_listed(client):
    payload = {
        "season_label": "2025/2026",
        "role": "AA1",
        "match_date": "2025-09-01",
        "category": "PROMOZIONE",
        "home_team": "TEAM A",
        "away_team": "TEAM B",
        "status": "SUBSTITUTION",
    }
    created = client.post("/api/matches", json=payload)
    assert created.status_code == 201
    listed_ids = [m["id"] for m in client.get("/api/matches").json()]
    assert created.json()["id"] not in listed_ids


def test_filters(client, sample_pdf_path):
    _import_sample(client, sample_pdf_path)
    aa1 = client.get("/api/matches", params={"role": "AA1"}).json()
    assert aa1 and all(m["role"] == "AA1" for m in aa1)


def test_stats_summary(client, sample_pdf_path):
    _import_sample(client, sample_pdf_path)
    summary = client.get("/api/stats/summary").json()
    assert summary["total_matches"] == 35
    assert summary["expected_total"] > 0
    assert summary["received_total"] == 0  # nothing marked yet

    by_role = client.get("/api/stats/by-role").json()
    roles = {r["role"] for r in by_role}
    assert {"AR", "AA1", "AA2"} & roles

    by_month = client.get("/api/stats/by-month").json()
    assert len(by_month) > 1


def test_reset(client, sample_pdf_path):
    # The raw-DB backup endpoint was removed (CSV export now lives in the
    # frontend, built from /api/matches); only the per-user reset remains.
    _import_sample(client, sample_pdf_path)

    counts = client.delete("/api/data").json()
    assert counts["matches"] == 35
    assert counts["seasons"] == 1
    assert counts["profiles"] == 1

    assert client.get("/api/matches").json() == []
    assert client.get("/api/seasons").json() == []
    assert client.get("/api/profile").json() is None


def test_profile_patch_locked_fields_rejected(client):
    _seed_profile(client, section="MACERATA", birth_date=date(1990, 5, 10))
    locked = {
        "full_name": "ALTRO NOME",
        "section": "ANCONA",
        "qualification": "OTS",
        "seniority": 3,
        "birth_date": "2000-01-01",
        "birth_place": "ROMA",
        "medical_cert_expiry": "2027-01-01",
    }
    for field_name, value in locked.items():
        resp = client.patch("/api/profile", json={field_name: value})
        assert resp.status_code == 422, field_name

    profile = client.get("/api/profile").json()
    assert profile["full_name"] == "MARIO ROSSI"
    assert profile["section"] == "MACERATA"
    assert profile["birth_date"] == "1990-05-10"


def test_profile_patch_contact_fields(client):
    _seed_profile(client, section="MACERATA")
    resp = client.patch(
        "/api/profile", json={"email": "mario@test.com", "phone": "+39 333 1234567"}
    )
    assert resp.status_code == 200
    profile = resp.json()
    assert profile["email"] == "mario@test.com"
    assert profile["phone"] == "+39 333 1234567"
    assert profile["full_name"] == "MARIO ROSSI"
    assert profile["section"] == "MACERATA"


def test_profile_patch_without_profile_is_404(client):
    resp = client.patch("/api/profile", json={"email": "mario@test.com"})
    assert resp.status_code == 404


def test_import_rejects_non_pdf(client):
    resp = client.post(
        "/api/import/pdf",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert resp.status_code == 400


# --- Import identity guard --------------------------------------------------


def _fake_sheet(full_name: str, birth_date: date | None = None) -> ParsedSheet:
    """Minimal parsed sheet with the given header identity (no real PDF needed)."""
    match = ParsedMatch(
        role=Role.AR,
        match_date=date(2026, 3, 1),
        category="PROMOZIONE",
        category_code="PR",
        matchday=1,
        leg=None,
        home_team="CASA",
        away_team="OSPITE",
        result=None,
        status=MatchStatus.PLAYED,
        declared_amount=Decimal("50.00"),
    )
    profile = ParsedProfile(full_name=full_name, section="MACERATA", birth_date=birth_date)
    return ParsedSheet(season_label="2025/2026", profile=profile, matches=[match])


def _post_sheet(client, monkeypatch, sheet: ParsedSheet):
    """POST /api/import/pdf with the parser stubbed to return ``sheet``."""
    import backend.app.routers.imports as imports_router

    monkeypatch.setattr(imports_router, "parse_pdf_bytes", lambda data: sheet)
    return client.post(
        "/api/import/pdf", files={"file": ("scheda.pdf", b"%PDF-fake", "application/pdf")}
    )


def test_import_rejects_sheet_of_another_referee(client, monkeypatch):
    # First import establishes the account's identity.
    assert (
        _post_sheet(client, monkeypatch, _fake_sheet("MARIO ROSSI", date(1990, 5, 10))).status_code
        == 200
    )

    # A sheet with a different name is rejected.
    resp = _post_sheet(client, monkeypatch, _fake_sheet("LUIGI BIANCHI"))
    assert resp.status_code == 409
    assert resp.json()["detail"]["code"] == "identity_mismatch"

    # Same name but a provably different birth date = a homonym, still rejected.
    resp = _post_sheet(client, monkeypatch, _fake_sheet("MARIO ROSSI", date(1985, 1, 1)))
    assert resp.status_code == 409
    assert resp.json()["detail"]["code"] == "identity_mismatch"

    # Case/spacing variations of the same person are fine.
    resp = _post_sheet(client, monkeypatch, _fake_sheet("Mario  Rossi", date(1990, 5, 10)))
    assert resp.status_code == 200

    # The profile identity was never overwritten by the rejected imports.
    assert client.get("/api/profile").json()["full_name"] == "Mario  Rossi"


def test_import_identity_already_taken_by_another_account(client, monkeypatch):
    assert (
        _post_sheet(client, monkeypatch, _fake_sheet("MARIO ROSSI", date(1990, 5, 10))).status_code
        == 200
    )

    # A second account cannot claim the same referee identity.
    client.app.state.current_user = make_user("b")
    resp = _post_sheet(client, monkeypatch, _fake_sheet("MARIO ROSSI", date(1990, 5, 10)))
    assert resp.status_code == 409
    assert resp.json()["detail"]["code"] == "identity_taken"

    # Same name without a birth date is ambiguous -> also rejected.
    resp = _post_sheet(client, monkeypatch, _fake_sheet("MARIO ROSSI"))
    assert resp.status_code == 409

    # A genuine homonym (both birth dates known and different) is allowed.
    resp = _post_sheet(client, monkeypatch, _fake_sheet("MARIO ROSSI", date(1985, 1, 1)))
    assert resp.status_code == 200


def test_data_reset_allows_identity_change(client, monkeypatch):
    assert (
        _post_sheet(client, monkeypatch, _fake_sheet("MARIO ROSSI", date(1990, 5, 10))).status_code
        == 200
    )
    assert _post_sheet(client, monkeypatch, _fake_sheet("LUIGI BIANCHI")).status_code == 409

    # After a full reset the account has no identity and can import a new one.
    client.delete("/api/data")
    resp = _post_sheet(client, monkeypatch, _fake_sheet("LUIGI BIANCHI", date(1970, 2, 2)))
    assert resp.status_code == 200
    assert client.get("/api/profile").json()["full_name"] == "LUIGI BIANCHI"
