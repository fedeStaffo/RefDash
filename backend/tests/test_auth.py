"""Real authentication: JWT signature verification and e-mail allow-list."""

import jwt


def _token(email: str, secret: str = "test-secret") -> str:
    return jwt.encode(
        {"sub": "user-123", "email": email, "aud": "authenticated"},
        secret,
        algorithm="HS256",
    )


def test_allow_listed_user_is_accepted(raw_client):
    headers = {"Authorization": f"Bearer {_token('allowed@test.com')}"}
    resp = raw_client.get("/api/seasons", headers=headers)
    assert resp.status_code == 200
    assert resp.json() == []


def test_non_allow_listed_user_is_forbidden(raw_client):
    headers = {"Authorization": f"Bearer {_token('stranger@test.com')}"}
    resp = raw_client.get("/api/seasons", headers=headers)
    assert resp.status_code == 403


def test_missing_token_is_unauthorised(raw_client):
    assert raw_client.get("/api/seasons").status_code == 401


def test_invalid_signature_is_unauthorised(raw_client):
    headers = {"Authorization": f"Bearer {_token('allowed@test.com', secret='wrong-secret')}"}
    resp = raw_client.get("/api/seasons", headers=headers)
    assert resp.status_code == 401


def test_health_is_public(raw_client):
    assert raw_client.get("/health").json() == {"status": "ok"}
