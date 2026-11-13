"""Per-user isolation and quota enforcement (auth is overridden by a fake user)."""

import backend.app.config as config
from backend.tests.conftest import make_user

USER_B = make_user("b")


def _match_payload(home="TEAM A", away="TEAM B"):
    return {
        "season_label": "2025/2026",
        "role": "AR",
        "match_date": "2025-09-01",
        "category": "PROMOZIONE",
        "category_code": "A",
        "home_team": home,
        "away_team": away,
        "declared_amount": 63.0,
    }


def test_users_cannot_see_each_others_data(client):
    created = client.post("/api/matches", json=_match_payload())
    assert created.status_code == 201
    match_id = created.json()["id"]

    # User A sees their match...
    assert len(client.get("/api/matches").json()) == 1

    # ...but user B sees nothing and cannot reach A's match by id.
    client.app.state.current_user = USER_B
    assert client.get("/api/matches").json() == []
    assert client.get(f"/api/matches/{match_id}").status_code == 404
    assert client.patch(f"/api/matches/{match_id}", json={"result": "1-0"}).status_code == 404
    assert client.delete(f"/api/matches/{match_id}").status_code == 404


def test_same_match_is_independent_per_user(client):
    a = client.post("/api/matches", json=_match_payload())
    assert a.status_code == 201

    # Same natural identity under a different user must NOT collide.
    client.app.state.current_user = USER_B
    b = client.post("/api/matches", json=_match_payload())
    assert b.status_code == 201
    assert len(client.get("/api/matches").json()) == 1  # B only sees their own


def test_match_quota_is_enforced(client):
    config.settings.max_matches_per_user = 2
    assert client.post("/api/matches", json=_match_payload("A", "B")).status_code == 201
    assert client.post("/api/matches", json=_match_payload("C", "D")).status_code == 201
    # Third one exceeds the cap.
    blocked = client.post("/api/matches", json=_match_payload("E", "F"))
    assert blocked.status_code == 413


def test_pdf_size_quota_is_enforced(client):
    config.settings.max_pdf_size_mb = 0  # anything non-empty is too large
    resp = client.post(
        "/api/import/pdf",
        files={"file": ("scheda.pdf", b"%PDF-1.4 not really", "application/pdf")},
    )
    assert resp.status_code == 413


def test_daily_upload_quota_is_enforced(client):
    config.settings.max_uploads_per_day = 0  # no uploads allowed today
    resp = client.post(
        "/api/import/pdf",
        files={"file": ("scheda.pdf", b"%PDF-1.4 not really", "application/pdf")},
    )
    assert resp.status_code == 429
