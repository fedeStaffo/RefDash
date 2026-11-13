"""Admin (section) endpoints: authz, section isolation, privacy, aggregates."""

from datetime import date

import jwt
import pytest
from sqlmodel import Session, select

from backend.app.auth import CurrentUser
from backend.app.models import RefereeProfile
from backend.tests.conftest import ADMIN_USERS_TEST, _fresh_db

# Identities. Referees are plain users; the two admins match ADMIN_USERS_TEST.
REF_A = CurrentUser(id="user-a", email="a@test.com")
REF_B = CurrentUser(id="user-b", email="b@test.com")
ADMIN_MC_USER = CurrentUser(id="admin-mc", email="ot.mc@test.com")
ADMIN_AN_USER = CurrentUser(id="admin-an", email="ot.an@test.com")

ADMIN_PATHS = (
    "/api/admin/section/summary",
    "/api/admin/section/referees",
    "/api/admin/section/by-month",
    "/api/admin/section/by-status",
    "/api/admin/section/by-category",
    "/api/admin/section/by-role",
    "/api/admin/section/seasons",
)


def _as(client, user) -> None:
    client.app.state.current_user = user


def _set_profile(client, full_name: str, section: str | None, **fields) -> None:
    """Seed the current user's profile directly in the DB.

    PATCH /api/profile only accepts contact fields (the anagraphic ones are
    locked to PDF import), so test seeding writes the table directly.
    """
    import backend.app.database as database  # engine is reassigned per test DB

    owner_id = client.app.state.current_user.id
    with Session(database.engine) as session:
        profile = session.exec(
            select(RefereeProfile).where(RefereeProfile.owner_id == owner_id)
        ).first()
        if profile is None:
            profile = RefereeProfile(owner_id=owner_id, full_name=full_name)
        profile.full_name = full_name
        profile.section = section
        for field_name, value in fields.items():
            setattr(profile, field_name, value)
        session.add(profile)
        session.commit()


def _add_match(client, **overrides) -> dict:
    payload = {
        "season_label": "2025/2026",
        "role": "AR",
        "match_date": "2026-03-01",
        "category": "PROMOZIONE",
        "home_team": "CASA",
        "away_team": "OSPITE",
        "declared_amount": "50.00",
    }
    payload.update(overrides)
    resp = client.post("/api/matches", json=payload)
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


# --- /api/me ----------------------------------------------------------------


def test_me_referee(admin_client):
    _as(admin_client, REF_A)
    assert admin_client.get("/api/me").json() == {
        "email": "a@test.com",
        "role": "referee",
        "section": None,
    }


def test_me_admin(admin_client):
    _as(admin_client, ADMIN_MC_USER)
    assert admin_client.get("/api/me").json() == {
        "email": "ot.mc@test.com",
        "role": "admin",
        "section": "MACERATA",
    }


# --- Authorization -----------------------------------------------------------


def test_admin_endpoints_forbidden_for_referees(admin_client):
    _as(admin_client, REF_A)
    for path in ADMIN_PATHS:
        resp = admin_client.get(path)
        assert resp.status_code == 403, path


def test_admin_endpoints_with_real_jwt(tmp_path, monkeypatch):
    """Full chain: real token -> allow-list -> admin map (no overrides)."""
    _fresh_db(
        tmp_path,
        monkeypatch,
        supabase_jwt_secret="test-secret",
        allowed_emails="ot.mc@test.com,someone@test.com",
        admin_users=ADMIN_USERS_TEST,
    )
    from fastapi.testclient import TestClient

    import backend.app.main as main

    main.app.dependency_overrides.clear()

    def token(email: str) -> str:
        return jwt.encode(
            {"sub": "user-123", "email": email, "aud": "authenticated"},
            "test-secret",
            algorithm="HS256",
        )

    with TestClient(main.app) as client:
        admin_headers = {"Authorization": f"Bearer {token('ot.mc@test.com')}"}
        assert client.get("/api/admin/section/summary", headers=admin_headers).status_code == 200
        referee_headers = {"Authorization": f"Bearer {token('someone@test.com')}"}
        assert client.get("/api/admin/section/summary", headers=referee_headers).status_code == 403
        assert client.get("/api/admin/section/summary").status_code == 401


# --- Section isolation and aggregation ---------------------------------------


def _seed_two_sections(client) -> None:
    """REF_A in MACERATA (2 matches, 1 pending), REF_B in ANCONA (1 pending)."""
    _as(client, REF_A)
    _set_profile(client, "Mario Rossi", "MACERATA")
    match = _add_match(client, match_date="2026-01-10", notes="TOPSECRET")
    client.patch(f"/api/matches/{match['id']}", json={"reimbursement_received": True})
    _add_match(client, match_date="2026-02-15", declared_amount="40.00")

    _as(client, REF_B)
    _set_profile(client, "Anna Verdi", "ANCONA")
    _add_match(client, match_date="2026-03-05", declared_amount="30.00")


def test_section_isolation(admin_client):
    _seed_two_sections(admin_client)

    _as(admin_client, ADMIN_MC_USER)
    summary = admin_client.get("/api/admin/section/summary").json()
    assert summary["section"] == "MACERATA"
    assert summary["referee_count"] == 1
    assert summary["total_matches"] == 2
    assert summary["received_total"] == 50.0
    assert summary["pending_total"] == 40.0
    names = [r["full_name"] for r in admin_client.get("/api/admin/section/referees").json()]
    assert names == ["Mario Rossi"]

    _as(admin_client, ADMIN_AN_USER)
    summary = admin_client.get("/api/admin/section/summary").json()
    assert summary["section"] == "ANCONA"
    assert summary["total_matches"] == 1
    assert summary["pending_total"] == 30.0
    names = [r["full_name"] for r in admin_client.get("/api/admin/section/referees").json()]
    assert names == ["Anna Verdi"]


def test_notes_never_exposed_to_admins(admin_client):
    _seed_two_sections(admin_client)
    _as(admin_client, ADMIN_MC_USER)
    for path in ADMIN_PATHS:
        resp = admin_client.get(path)
        assert resp.status_code == 200
        assert "TOPSECRET" not in resp.text, path


def test_section_normalization(admin_client):
    _as(admin_client, REF_A)
    _set_profile(client=admin_client, full_name="Mario Rossi", section=" macerata ")
    _add_match(admin_client)

    _as(admin_client, ADMIN_MC_USER)
    summary = admin_client.get("/api/admin/section/summary").json()
    assert summary["referee_count"] == 1
    assert summary["total_matches"] == 1


def test_unstamped_match_falls_back_to_profile_section(admin_client):
    # Match created BEFORE the profile exists: no section stamp on the row.
    _as(admin_client, REF_A)
    _add_match(admin_client)
    _set_profile(admin_client, "Mario Rossi", "MACERATA")

    _as(admin_client, ADMIN_MC_USER)
    assert admin_client.get("/api/admin/section/summary").json()["total_matches"] == 1


def test_owner_without_profile_and_section_is_invisible(admin_client):
    _as(admin_client, REF_A)
    _add_match(admin_client)  # no profile at all -> no stamp, no fallback

    _as(admin_client, ADMIN_MC_USER)
    summary = admin_client.get("/api/admin/section/summary").json()
    assert summary["total_matches"] == 0
    assert summary["referee_count"] == 0
    assert admin_client.get("/api/admin/section/referees").json() == []


def test_transferred_referee_history_stays_with_old_section(admin_client):
    _as(admin_client, REF_A)
    _set_profile(admin_client, "Elena Baldoni", "MACERATA")
    _add_match(admin_client, season_label="2024/2025", match_date="2025-01-10")
    # Transfer: the next PDF/profile says ANCONA; new matches are stamped there.
    _set_profile(admin_client, "Elena Baldoni", "ANCONA")
    _add_match(admin_client, season_label="2025/2026", match_date="2026-01-10")

    _as(admin_client, ADMIN_MC_USER)
    rows = admin_client.get("/api/admin/section/referees").json()
    assert [(r["full_name"], r["matches_count"]) for r in rows] == [("Elena Baldoni", 1)]
    assert admin_client.get("/api/admin/section/seasons").json() == ["2024/2025"]

    _as(admin_client, ADMIN_AN_USER)
    rows = admin_client.get("/api/admin/section/referees").json()
    assert [(r["full_name"], r["matches_count"]) for r in rows] == [("Elena Baldoni", 1)]
    assert admin_client.get("/api/admin/section/seasons").json() == ["2025/2026"]


def test_current_member_with_zero_matches_gets_a_zero_row(admin_client):
    _as(admin_client, REF_A)
    _set_profile(admin_client, "Mario Rossi", "MACERATA")

    _as(admin_client, ADMIN_MC_USER)
    rows = admin_client.get("/api/admin/section/referees").json()
    assert len(rows) == 1
    assert rows[0]["full_name"] == "Mario Rossi"
    assert rows[0]["matches_count"] == 0
    assert rows[0]["oldest_pending_date"] is None


def test_season_filter(admin_client):
    _as(admin_client, REF_A)
    _set_profile(admin_client, "Mario Rossi", "MACERATA")
    _add_match(admin_client, season_label="2024/2025", match_date="2025-01-10")
    _add_match(admin_client, season_label="2025/2026", match_date="2026-01-10")

    _as(admin_client, ADMIN_MC_USER)
    assert admin_client.get("/api/admin/section/seasons").json() == ["2025/2026", "2024/2025"]
    summary = admin_client.get("/api/admin/section/summary", params={"season": "2024/2025"}).json()
    assert summary["total_matches"] == 1
    months = admin_client.get("/api/admin/section/by-month", params={"season": "2024/2025"}).json()
    assert [m["month"] for m in months] == ["2025-01"]


def test_oldest_pending_date(admin_client):
    _as(admin_client, REF_A)
    _set_profile(admin_client, "Mario Rossi", "MACERATA")
    _add_match(admin_client, match_date="2026-02-01")
    oldest = _add_match(admin_client, match_date="2025-11-20")

    _as(admin_client, ADMIN_MC_USER)
    row = admin_client.get("/api/admin/section/referees").json()[0]
    assert row["pending_count"] == 2
    assert row["oldest_pending_date"] == "2025-11-20"

    _as(admin_client, REF_A)
    admin_client.patch(f"/api/matches/{oldest['id']}", json={"reimbursement_received": True})

    _as(admin_client, ADMIN_MC_USER)
    row = admin_client.get("/api/admin/section/referees").json()[0]
    assert row["oldest_pending_date"] == "2026-02-01"


def test_referees_directory_fields(admin_client):
    _as(admin_client, REF_A)
    _set_profile(
        admin_client,
        "Mario Rossi",
        "MACERATA",
        qualification="ARBITRO EFFETTIVO",
        seniority=12,
        birth_date=date(1990, 5, 10),
        medical_cert_expiry=date(2027, 1, 31),
        email="mario@test.com",
        phone="+39 333 1234567",
    )
    _add_match(admin_client)

    _as(admin_client, ADMIN_MC_USER)
    row = admin_client.get("/api/admin/section/referees").json()[0]
    assert row["qualification"] == "ARBITRO EFFETTIVO"
    assert row["seniority"] == 12
    assert row["birth_date"] == "1990-05-10"
    today = date.today()
    assert row["age"] == today.year - 1990 - ((today.month, today.day) < (5, 10))
    assert row["medical_cert_expiry"] == "2027-01-31"
    assert row["email"] == "mario@test.com"
    assert row["phone"] == "+39 333 1234567"


def test_referees_directory_fields_none_without_anagraphics(admin_client):
    _as(admin_client, REF_A)
    _set_profile(admin_client, "Mario Rossi", "MACERATA")

    _as(admin_client, ADMIN_MC_USER)
    row = admin_client.get("/api/admin/section/referees").json()[0]
    for field in ("seniority", "birth_date", "age", "medical_cert_expiry", "email", "phone"):
        assert row[field] is None, field


def test_section_chart_endpoints(admin_client):
    _seed_two_sections(admin_client)

    _as(admin_client, ADMIN_MC_USER)
    by_status = admin_client.get("/api/admin/section/by-status").json()
    assert {r["state"]: r["count"] for r in by_status} == {"RECEIVED": 1, "PENDING": 1}

    by_category = admin_client.get("/api/admin/section/by-category").json()
    assert by_category == [{"category": "PROMOZIONE", "count": 2, "expected_total": 90.0}]

    by_role = admin_client.get("/api/admin/section/by-role").json()
    assert by_role == [{"role": "AR", "count": 2, "expected_total": 90.0, "avg_amount": 45.0}]

    # Season filter: nothing in 2024/2025.
    empty = admin_client.get("/api/admin/section/by-status", params={"season": "2024/2025"}).json()
    assert empty == []

    # Section isolation: the ANCONA admin sees only REF_B's pending match.
    _as(admin_client, ADMIN_AN_USER)
    by_status = admin_client.get("/api/admin/section/by-status").json()
    assert {r["state"]: r["count"] for r in by_status} == {"PENDING": 1}


# --- Demo seed ----------------------------------------------------------------


def test_demo_seed_smoke(tmp_path, monkeypatch):
    _fresh_db(tmp_path, monkeypatch)
    from sqlmodel import Session, select

    import backend.app.database as database
    from backend.app import demo_seed
    from backend.app.database import create_db_and_tables
    from backend.app.models import LocalUser, Match, RefereeProfile

    create_db_and_tables()
    with Session(database.engine) as session:
        counts = demo_seed.seed(session)
        assert counts["users"] > 0 and counts["matches"] > 0
        admins = [u for u in session.exec(select(LocalUser)).all() if u.email.startswith("ot.")]
        assert len(admins) == 2
        assert all(p.section for p in session.exec(select(RefereeProfile)).all())
        assert all(m.section for m in session.exec(select(Match)).all())


@pytest.mark.usefixtures("admin_client")
def test_admin_users_map_parsing():
    from backend.app import config

    assert config.settings.admin_users_map == {
        "ot.mc@test.com": "MACERATA",
        "ot.an@test.com": "ANCONA",
    }
