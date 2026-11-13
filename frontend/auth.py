"""Frontend authentication: Supabase GoTrue (production) or local provider (dev).

The provider is chosen from the environment (see ``auth_mode``): when Supabase
is configured we talk to GoTrue; otherwise, with ``LOCAL_AUTH=true``, we talk
to the backend's ``/auth/*`` endpoints, which return GoTrue-shaped sessions —
so storage/refresh logic is shared. With neither, auth is bypassed entirely
(backend runs with ``DEV_AUTH_BYPASS``).

The access token lives in ``st.session_state`` and is forwarded to the backend
on every request (see ``api_client``). Tokens are refreshed best-effort before
they expire.

UI strings are Italian by project convention; code/comments stay English.
"""

import os
from datetime import UTC, datetime, timedelta

import httpx
import streamlit as st

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_ANON_KEY = os.environ.get("SUPABASE_ANON_KEY", "")
BACKEND_URL = os.environ.get("BACKEND_URL", "http://localhost:8000")
LOCAL_AUTH = os.environ.get("LOCAL_AUTH", "").strip().lower() in {"1", "true", "yes", "on"}

TOKEN_KEY = "_refdash_access_token"
REFRESH_KEY = "_refdash_refresh_token"
EXPIRES_KEY = "_refdash_expires_at"
EMAIL_KEY = "_refdash_email"
# Role/section fetched from /api/me after login (see common.current_role).
ROLE_KEY = "_refdash_role"
SECTION_KEY = "_refdash_section"

_CONNECTION_ERROR = "Impossibile contattare il servizio di autenticazione."

# Italian messages for the local provider's status codes (register + login).
_LOCAL_ERRORS = {
    401: "Credenziali non valide.",
    403: "E-mail non autorizzata a usare RefDash.",
    409: "E-mail già registrata.",
    422: "Dati non validi: la password deve avere almeno 8 caratteri.",
    429: "Troppi tentativi, riprova più tardi.",
}


def auth_mode() -> str:
    """Pick the auth provider from the environment: supabase | local | bypass."""
    if SUPABASE_URL and SUPABASE_ANON_KEY:
        return "supabase"
    if LOCAL_AUTH:
        return "local"
    return "bypass"


def auth_enabled() -> bool:
    """True when a real login is required (Supabase or local provider)."""
    return auth_mode() != "bypass"


def _store_session(data: dict) -> None:
    st.session_state[TOKEN_KEY] = data.get("access_token")
    st.session_state[REFRESH_KEY] = data.get("refresh_token")
    expires_in = int(data.get("expires_in", 3600))
    st.session_state[EXPIRES_KEY] = datetime.now(UTC) + timedelta(seconds=expires_in)
    user = data.get("user") or {}
    email = user.get("email", "")
    if email and email != st.session_state.get(EMAIL_KEY):
        # New identity: drop the cached role so it is re-fetched from /api/me.
        st.session_state.pop(ROLE_KEY, None)
        st.session_state.pop(SECTION_KEY, None)
    st.session_state[EMAIL_KEY] = email


def _error_detail(resp: httpx.Response) -> str:
    """Best-effort human message from a GoTrue or FastAPI error response."""
    try:
        body = resp.json()
    except ValueError:
        return ""
    if isinstance(body, dict):
        detail = body.get("error_description") or body.get("msg") or body.get("message")
        if detail:
            return str(detail)
        # FastAPI: {"detail": "..."} or {"detail": [validation errors]}.
        fastapi_detail = body.get("detail")
        if isinstance(fastapi_detail, str):
            return fastapi_detail
    return ""


def login(email: str, password: str) -> tuple[bool, str]:
    """Attempt a password login. Returns (success, error_message)."""
    if auth_mode() == "local":
        url = f"{BACKEND_URL}/auth/login"
        headers = {"Content-Type": "application/json"}
    else:
        url = f"{SUPABASE_URL}/auth/v1/token?grant_type=password"
        headers = {"apikey": SUPABASE_ANON_KEY, "Content-Type": "application/json"}
    try:
        resp = httpx.post(
            url,
            headers=headers,
            json={"email": email.strip(), "password": password},
            timeout=15.0,
        )
    except httpx.HTTPError:
        return False, _CONNECTION_ERROR
    if resp.status_code == 200:
        _store_session(resp.json())
        return True, ""
    if auth_mode() == "local" and resp.status_code in _LOCAL_ERRORS:
        return False, _LOCAL_ERRORS[resp.status_code]
    return False, _error_detail(resp) or "Credenziali non valide."


def register(email: str, password: str) -> tuple[str, str]:
    """Create an account. Returns (status, message).

    status: "session" (registered and logged in), "confirm" (registered,
    e-mail confirmation required — Supabase only), "error".
    """
    if auth_mode() == "local":
        try:
            resp = httpx.post(
                f"{BACKEND_URL}/auth/register",
                headers={"Content-Type": "application/json"},
                json={"email": email.strip(), "password": password},
                timeout=15.0,
            )
        except httpx.HTTPError:
            return "error", _CONNECTION_ERROR
        if resp.status_code == 200:
            _store_session(resp.json())
            return "session", ""
        message = _LOCAL_ERRORS.get(resp.status_code) or _error_detail(resp)
        return "error", message or "Errore durante la registrazione."

    # Supabase branch.
    try:
        resp = httpx.post(
            f"{SUPABASE_URL}/auth/v1/signup",
            headers={"apikey": SUPABASE_ANON_KEY, "Content-Type": "application/json"},
            json={"email": email.strip(), "password": password},
            timeout=15.0,
        )
    except httpx.HTTPError:
        return "error", _CONNECTION_ERROR
    if resp.status_code == 200:
        body = resp.json()
        if body.get("access_token"):
            # E-mail confirmation disabled: GoTrue returns a session directly.
            _store_session(body)
            return "session", ""
        # Confirmation enabled: the user must click the link in the e-mail.
        return "confirm", ""
    return "error", _error_detail(resp) or "Errore durante la registrazione."


def fetch_user(access_token: str) -> dict | None:
    """Fetch the Supabase user for a token (also validates the token)."""
    try:
        resp = httpx.get(
            f"{SUPABASE_URL}/auth/v1/user",
            headers={"apikey": SUPABASE_ANON_KEY, "Authorization": f"Bearer {access_token}"},
            timeout=15.0,
        )
    except httpx.HTTPError:
        return None
    return resp.json() if resp.status_code == 200 else None


def set_password(access_token: str, new_password: str) -> tuple[bool, str, dict]:
    """Set the password for an invited user. Returns (ok, error, user)."""
    try:
        resp = httpx.put(
            f"{SUPABASE_URL}/auth/v1/user",
            headers={
                "apikey": SUPABASE_ANON_KEY,
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
            json={"password": new_password},
            timeout=15.0,
        )
    except httpx.HTTPError:
        return False, _CONNECTION_ERROR, {}
    if resp.status_code == 200:
        return True, "", resp.json()
    return False, _error_detail(resp) or "Errore durante l'impostazione della password.", {}


def store_link_session(access_token: str, refresh_token: str, user: dict) -> None:
    """Persist tokens arriving from a Supabase e-mail link (invite/confirm)."""
    _store_session(
        {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "expires_in": 3600,
            "user": user,
        }
    )


def _refresh() -> bool:
    """Refresh the access token using the stored refresh token."""
    refresh_token = st.session_state.get(REFRESH_KEY)
    if not refresh_token:
        return False
    if auth_mode() == "local":
        url = f"{BACKEND_URL}/auth/refresh"
        headers = {"Content-Type": "application/json"}
    else:
        url = f"{SUPABASE_URL}/auth/v1/token?grant_type=refresh_token"
        headers = {"apikey": SUPABASE_ANON_KEY, "Content-Type": "application/json"}
    try:
        resp = httpx.post(url, headers=headers, json={"refresh_token": refresh_token}, timeout=15.0)
    except httpx.HTTPError:
        return False
    if resp.status_code == 200:
        _store_session(resp.json())
        return True
    return False


def logout() -> None:
    # Role/section must go too, or a re-login as a different account would
    # keep showing the previous account's navigation.
    for key in (TOKEN_KEY, REFRESH_KEY, EXPIRES_KEY, EMAIL_KEY, ROLE_KEY, SECTION_KEY):
        st.session_state.pop(key, None)


def current_email() -> str:
    return st.session_state.get(EMAIL_KEY, "")


def is_authenticated() -> bool:
    """True if we hold a valid (or refreshable) access token."""
    if auth_mode() == "bypass":
        return True  # local dev: backend uses DEV_AUTH_BYPASS
    if not st.session_state.get(TOKEN_KEY):
        return False
    expires_at = st.session_state.get(EXPIRES_KEY)
    if expires_at and datetime.now(UTC) >= expires_at - timedelta(seconds=60):
        if not _refresh():
            logout()
            return False
    return True


def _login_tab() -> None:
    with st.form("login_form"):
        email = st.text_input("E-mail")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Accedi", type="primary", use_container_width=True)
    if submitted:
        ok, error = login(email, password)
        if ok:
            st.rerun()
        else:
            st.error(error)


def _register_tab() -> None:
    with st.form("register_form"):
        email = st.text_input("E-mail")
        password = st.text_input("Password (min 8 caratteri)", type="password")
        confirm = st.text_input("Conferma password", type="password")
        submitted = st.form_submit_button("Registrati", type="primary", use_container_width=True)
    if not submitted:
        return
    # Client-side pre-checks (the same rules are enforced server-side).
    if not email.strip() or "@" not in email:
        st.error("Inserisci un indirizzo e-mail valido.")
    elif len(password) < 8:
        st.error("La password deve contenere almeno 8 caratteri.")
    elif password != confirm:
        st.error("Le password non coincidono.")
    else:
        status, message = register(email, password)
        if status == "session":
            st.rerun()
        elif status == "confirm":
            st.info("Registrazione riuscita: controlla la tua e-mail per confermare l'account.")
        else:
            st.error(message)


def login_form() -> None:
    """Render the centred login/registration screen (call when unauthenticated)."""
    _, col, _ = st.columns([1, 1.4, 1])
    with col:
        st.markdown("## 🔐 Accesso RefDash")
        st.caption("Accedi o registrati con l'e-mail autorizzata dal gestore.")
        tab_login, tab_register = st.tabs(["Accedi", "Registrati"])
        with tab_login:
            _login_tab()
        with tab_register:
            _register_tab()
