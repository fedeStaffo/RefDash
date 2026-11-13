"""Thin httpx wrapper around the FastAPI backend.

All functions raise httpx.HTTPStatusError on non-2xx responses so the Streamlit
pages can surface a clear error message to the user.
"""

import os

import httpx
import streamlit as st

BACKEND_URL = os.environ.get("BACKEND_URL", "http://localhost:8000")
TIMEOUT = 30.0


def _auth_headers() -> dict[str, str]:
    """Attach the Supabase access token (if the user is logged in)."""
    token = st.session_state.get("_refdash_access_token")
    return {"Authorization": f"Bearer {token}"} if token else {}


def _client() -> httpx.Client:
    return httpx.Client(base_url=BACKEND_URL, timeout=TIMEOUT, headers=_auth_headers())


def _raise_for_status(resp: httpx.Response) -> None:
    """Raise on HTTP errors; on 401 log out and rerun to show the login form."""
    if resp.status_code == 401:
        from frontend import auth

        auth.logout()
        st.rerun()
    resp.raise_for_status()


def health() -> bool:
    try:
        with _client() as client:
            return client.get("/health").status_code == 200
    except httpx.HTTPError:
        return False


def import_pdf(filename: str, data: bytes) -> dict:
    with _client() as client:
        resp = client.post(
            "/api/import/pdf",
            files={"file": (filename, data, "application/pdf")},
        )
        _raise_for_status(resp)
        return resp.json()


def list_seasons() -> list[dict]:
    with _client() as client:
        resp = client.get("/api/seasons")
        _raise_for_status(resp)
        return resp.json()


def list_matches(**filters) -> list[dict]:
    params = {k: v for k, v in filters.items() if v is not None}
    with _client() as client:
        resp = client.get("/api/matches", params=params)
        _raise_for_status(resp)
        return resp.json()


def update_match(match_id: int, payload: dict) -> dict:
    with _client() as client:
        resp = client.patch(f"/api/matches/{match_id}", json=payload)
        _raise_for_status(resp)
        return resp.json()


def create_match(payload: dict) -> dict:
    with _client() as client:
        resp = client.post("/api/matches", json=payload)
        _raise_for_status(resp)
        return resp.json()


def delete_match(match_id: int) -> None:
    with _client() as client:
        resp = client.delete(f"/api/matches/{match_id}")
        _raise_for_status(resp)


def get_profile() -> dict | None:
    with _client() as client:
        resp = client.get("/api/profile")
        _raise_for_status(resp)
        return resp.json()


def update_profile(payload: dict) -> dict:
    with _client() as client:
        resp = client.patch("/api/profile", json=payload)
        _raise_for_status(resp)
        return resp.json()


def delete_all_data() -> dict:
    with _client() as client:
        resp = client.delete("/api/data")
        _raise_for_status(resp)
        return resp.json()


def stats_summary(**filters) -> dict:
    return _get_stats("summary", filters)


def stats_by_status(**filters) -> list[dict]:
    return _get_stats("by-status", filters)


def stats_by_category(**filters) -> list[dict]:
    return _get_stats("by-category", filters)


def stats_by_role(**filters) -> list[dict]:
    return _get_stats("by-role", filters)


def stats_by_month(**filters) -> list[dict]:
    return _get_stats("by-month", filters)


def _get_stats(path: str, filters: dict):
    params = {k: v for k, v in filters.items() if v is not None}
    with _client() as client:
        resp = client.get(f"/api/stats/{path}", params=params)
        _raise_for_status(resp)
        return resp.json()


def get_me() -> dict:
    """Identity/role of the current user: {email, role, section}."""
    with _client() as client:
        resp = client.get("/api/me")
        _raise_for_status(resp)
        return resp.json()


# --- Admin (section) endpoints ---------------------------------------------


def admin_section_summary(**filters) -> dict:
    return _get_admin("summary", filters)


def admin_section_referees(**filters) -> list[dict]:
    return _get_admin("referees", filters)


def admin_section_by_month(**filters) -> list[dict]:
    return _get_admin("by-month", filters)


def admin_section_by_status(**filters) -> list[dict]:
    return _get_admin("by-status", filters)


def admin_section_by_category(**filters) -> list[dict]:
    return _get_admin("by-category", filters)


def admin_section_by_role(**filters) -> list[dict]:
    return _get_admin("by-role", filters)


def admin_section_seasons() -> list[str]:
    return _get_admin("seasons", {})


def _get_admin(path: str, filters: dict):
    params = {k: v for k, v in filters.items() if v is not None}
    with _client() as client:
        resp = client.get(f"/api/admin/section/{path}", params=params)
        _raise_for_status(resp)
        return resp.json()
