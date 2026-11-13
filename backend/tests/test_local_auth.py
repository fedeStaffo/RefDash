"""Local auth provider: register/login/refresh and interplay with the data gate."""

import pytest

ALLOWED = "user@test.it"
PASSWORD = "correct-horse-9"


def _register(client, email=ALLOWED, password=PASSWORD):
    return client.post("/auth/register", json={"email": email, "password": password})


def _login(client, email=ALLOWED, password=PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


def _bearer(session: dict) -> dict:
    return {"Authorization": f"Bearer {session['access_token']}"}


# --- Register ---------------------------------------------------------------


def test_register_returns_session_and_token_passes_the_gate(local_auth_client):
    resp = _register(local_auth_client)
    assert resp.status_code == 200
    session = resp.json()
    assert session["access_token"]
    assert session["refresh_token"]
    assert session["user"] == {"email": ALLOWED}

    data_resp = local_auth_client.get("/api/seasons", headers=_bearer(session))
    assert data_resp.status_code == 200
    assert data_resp.json() == []


def test_register_non_allow_listed_email_is_forbidden(local_auth_client):
    resp = _register(local_auth_client, email="stranger@test.it")
    assert resp.status_code == 403


def test_register_duplicate_email_conflicts(local_auth_client):
    assert _register(local_auth_client).status_code == 200
    assert _register(local_auth_client).status_code == 409


def test_register_short_password_is_rejected(local_auth_client):
    resp = _register(local_auth_client, password="short7!")
    assert resp.status_code == 422


def test_register_is_case_insensitive_on_email(local_auth_client):
    resp = _register(local_auth_client, email="USER@TEST.IT")
    assert resp.status_code == 200
    assert resp.json()["user"]["email"] == ALLOWED
    assert _login(local_auth_client, email=ALLOWED).status_code == 200


# --- Login ------------------------------------------------------------------


def test_login_ok_and_wrong_credentials_share_one_generic_message(local_auth_client):
    _register(local_auth_client)

    assert _login(local_auth_client).status_code == 200

    wrong_password = _login(local_auth_client, password="wrong-password-1")
    unknown_user = _login(local_auth_client, email="ghost@test.it", password="whatever-123")
    assert wrong_password.status_code == 401
    assert unknown_user.status_code == 401
    assert wrong_password.json()["detail"] == unknown_user.json()["detail"]


def test_login_rate_limit_kicks_in_after_repeated_failures(local_auth_client):
    _register(local_auth_client)
    for _ in range(10):
        assert _login(local_auth_client, password="wrong-password-1").status_code == 401
    assert _login(local_auth_client, password="wrong-password-1").status_code == 429
    # Even the correct password is throttled while the window is hot.
    assert _login(local_auth_client).status_code == 429


# --- Refresh ----------------------------------------------------------------


def test_refresh_rotates_the_token(local_auth_client):
    first = _register(local_auth_client).json()

    resp = local_auth_client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert resp.status_code == 200
    second = resp.json()
    assert second["access_token"]
    assert second["refresh_token"] != first["refresh_token"]

    # The presented token is single-use: reuse must fail…
    reuse = local_auth_client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert reuse.status_code == 401
    # …while the rotated one still works.
    again = local_auth_client.post("/auth/refresh", json={"refresh_token": second["refresh_token"]})
    assert again.status_code == 200


def test_refresh_with_unknown_token_is_unauthorised(local_auth_client):
    resp = local_auth_client.post("/auth/refresh", json={"refresh_token": "no-such-token"})
    assert resp.status_code == 401


# --- Provider disabled -------------------------------------------------------


def test_endpoints_do_not_exist_when_local_auth_is_off(raw_client):
    for path in ("/auth/register", "/auth/login"):
        resp = raw_client.post(path, json={"email": ALLOWED, "password": PASSWORD})
        assert resp.status_code == 404
    resp = raw_client.post("/auth/refresh", json={"refresh_token": "x"})
    assert resp.status_code == 404


# --- Misconfiguration guards --------------------------------------------------


def test_local_auth_with_supabase_url_refuses_to_start(tmp_path, monkeypatch):
    """LOCAL_AUTH + a real SUPABASE_URL would sign tokens Supabase never issued."""
    from backend.tests.conftest import _fresh_db

    _fresh_db(
        tmp_path,
        monkeypatch,
        local_auth=True,
        supabase_url="https://example.supabase.co",
        supabase_jwt_secret="test-secret",
    )

    from fastapi.testclient import TestClient

    import backend.app.main as main

    with pytest.raises(RuntimeError, match="cannot be enabled together"), TestClient(main.app):
        pass


def test_local_auth_without_jwt_secret_refuses_to_start(tmp_path, monkeypatch):
    from backend.tests.conftest import _fresh_db

    _fresh_db(tmp_path, monkeypatch, local_auth=True, supabase_jwt_secret="")

    from fastapi.testclient import TestClient

    import backend.app.main as main

    with pytest.raises(RuntimeError, match="requires SUPABASE_JWT_SECRET"), TestClient(main.app):
        pass
