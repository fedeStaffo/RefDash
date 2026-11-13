"""Shared frontend helpers, styling, and Italian UI labels.

Code is in English; every user-facing string here is in Italian by project
convention.
"""

import tomllib
from pathlib import Path

import httpx
import streamlit as st

from frontend import api_client, auth

# --- Italian display labels for enum values -------------------------------

ROLE_LABELS = {
    "AR": "Arbitro",
    "AA1": "Assistente 1",
    "AA2": "Assistente 2",
    "TU": "Tutor",
}

REIMBURSEMENT_STATE_LABELS = {
    "RECEIVED": "Ricevuto",
    "PENDING": "In attesa",
    "NOT_APPLICABLE": "Non applicabile",
}

LEG_LABELS = {"A": "Andata", "R": "Ritorno"}

# --- Shared visual palette (kept in sync with .streamlit/config.toml) ------

PRIMARY = "#10b981"
COLOR_RECEIVED = "#10b981"
COLOR_PENDING = "#f59e0b"
COLOR_EXPECTED = "#3b82f6"
COLOR_NEUTRAL = "#94a3b8"
CHART_SEQUENCE = ["#10b981", "#3b82f6", "#f59e0b", "#8b5cf6", "#ef4444", "#14b8a6", "#64748b"]

# Plotly chart display config: clean, no clutter.
PLOTLY_CONFIG = {"displayModeBar": False, "responsive": True}


def style_fig(fig, height: int = 320):
    """Apply a consistent, clean look to a Plotly figure."""
    fig.update_layout(
        height=height,
        margin=dict(t=10, b=10, l=10, r=10),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="-apple-system, Segoe UI, Roboto, sans-serif", color="#334155"),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        hoverlabel=dict(font_size=12),
    )
    fig.update_xaxes(showgrid=False, zeroline=False)
    fig.update_yaxes(showgrid=True, gridcolor="#eef2f7", zeroline=False)
    return fig


def euro(value: float | None) -> str:
    """Format a number as an Italian-style euro amount."""
    if value is None:
        return "—"
    return f"€ {value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def inject_css() -> None:
    """Inject the shared stylesheet that gives the app a polished look."""
    st.markdown(
        """
        <style>
        /* Hide Streamlit's header chrome (Deploy button + "..." main menu):
           they expose dev/deploy actions and must not appear when the app is
           shared. Done via CSS (not config.toml toolbarMode) so it applies
           unconditionally, also when running locally as app developer. */
        [data-testid="stAppDeployButton"],
        [data-testid="stMainMenu"],
        #MainMenu {
            display: none !important;
        }

        /* Tighter top padding for more content room */
        .block-container { padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1300px; }

        /* Metric cards */
        [data-testid="stMetric"] {
            background: #ffffff;
            border: 1px solid #e7ecf3;
            border-radius: 16px;
            padding: 18px 20px;
            box-shadow: 0 1px 2px rgba(15,23,42,.05), 0 6px 16px rgba(15,23,42,.04);
            transition: transform .12s ease, box-shadow .12s ease;
        }
        [data-testid="stMetric"]:hover {
            transform: translateY(-2px);
            box-shadow: 0 4px 10px rgba(15,23,42,.08), 0 12px 28px rgba(15,23,42,.06);
        }
        [data-testid="stMetricLabel"] p {
            font-size: .82rem; font-weight: 600; color: #64748b;
            text-transform: uppercase; letter-spacing: .04em;
        }
        [data-testid="stMetricValue"] { font-weight: 700; color: #0f172a; }

        /* Headings */
        h1 { font-weight: 800; letter-spacing: -.02em; }
        h2, h3 { font-weight: 700; color: #0f172a; }

        /* Sidebar */
        [data-testid="stSidebar"] { background: #f8fafc; border-right: 1px solid #e7ecf3; }
        [data-testid="stSidebar"] .block-container { padding-top: 1.2rem; }

        /* Home footer (author / version) */
        .refdash-footer {
            text-align: center; color: #94a3b8; font-size: .82rem; line-height: 1.6;
            margin-top: 2.5rem; padding-top: 1rem; border-top: 1px solid #e7ecf3;
        }

        /* Buttons */
        .stButton > button {
            border-radius: 10px; font-weight: 600; border: 1px solid #e2e8f0;
        }
        .stButton > button[kind="primary"] {
            background: #10b981; border-color: #10b981;
        }
        .stButton > button[kind="primary"]:hover {
            background: #059669; border-color: #059669;
        }

        /* DataFrames / editors */
        [data-testid="stDataFrame"], [data-testid="stDataEditor"] {
            border-radius: 12px; border: 1px solid #e7ecf3; overflow: hidden;
        }

        /* Hero banner (home) */
        .refdash-hero {
            background: linear-gradient(135deg, #065f46 0%, #10b981 55%, #34d399 100%);
            color: #ffffff; border-radius: 20px; padding: 30px 34px; margin-bottom: 8px;
            box-shadow: 0 10px 30px rgba(16,185,129,.25);
        }
        .refdash-hero h1 { color: #fff; margin: 0 0 6px 0; font-size: 2.1rem; }
        .refdash-hero p { color: rgba(255,255,255,.92); font-size: 1.02rem; margin: 0; }

        /* Feature cards (home) */
        .refdash-card {
            background:#fff; border:1px solid #e7ecf3; border-radius:16px;
            padding:18px 20px; height:100%;
            box-shadow:0 1px 2px rgba(15,23,42,.05);
        }
        .refdash-card .ic { font-size:1.6rem; }
        .refdash-card h4 { margin:.4rem 0 .2rem 0; font-weight:700; color:#0f172a; }
        .refdash-card p { color:#64748b; font-size:.9rem; margin:0; }

        /* Subtle page subtitle */
        .refdash-subtitle { color:#64748b; font-size:1rem; margin-top:-.4rem; }

        /* Green self-dismissing toast (~1s) shown after a successful action */
        @keyframes refdashToast {
            0%   { opacity: 0; transform: translateY(-10px); }
            12%  { opacity: 1; transform: translateY(0); }
            75%  { opacity: 1; transform: translateY(0); }
            100% { opacity: 0; transform: translateY(-10px); }
        }
        .refdash-toast {
            position: fixed; top: 4.6rem; right: 1.6rem; z-index: 9999;
            background: #10b981; color: #ffffff; font-weight: 600; font-size: .92rem;
            padding: .7rem 1.1rem; border-radius: 12px;
            box-shadow: 0 10px 28px rgba(16,185,129,.38);
            animation: refdashToast 1s ease forwards;
            pointer-events: none;
        }
        /* Pull the toast's Streamlit wrapper out of the layout flow so the
           page never shifts when the toast appears. */
        [data-testid="stElementContainer"]:has(.refdash-toast) {
            position: absolute !important;
            width: 0 !important; height: 0 !important;
            margin: 0 !important; padding: 0 !important;
            overflow: visible !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


APP_AUTHOR = "Federico Staffolani"


def _read_version() -> str:
    """Read the app version from pyproject.toml (single source of truth)."""
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    try:
        with open(pyproject, "rb") as fh:
            return tomllib.load(fh)["project"]["version"]
    except (OSError, KeyError):
        return "0.0.0"


APP_VERSION = _read_version()


def sidebar_brand() -> None:
    """Render the RefDash brand block at the top of the sidebar."""
    st.sidebar.markdown(
        "<div style='font-size:1.35rem;font-weight:800;letter-spacing:-.02em;"
        "color:#065f46;margin-bottom:.2rem;'>⚽ RefDash</div>"
        "<div style='color:#94a3b8;font-size:.8rem;margin-bottom:1rem;'>"
        "Rimborsi & statistiche</div>",
        unsafe_allow_html=True,
    )
    if auth.auth_enabled() and auth.is_authenticated():
        st.sidebar.caption(f"👤 {auth.current_email()}")

    st.sidebar.markdown("---")


def sidebar_logout() -> None:
    """Render a logout button at the bottom of the sidebar. Call after sidebar_brand()."""
    if not auth.auth_enabled() or not auth.is_authenticated():
        return
    st.sidebar.markdown("<div style='flex:1'></div>", unsafe_allow_html=True)
    if st.sidebar.button("🚪 Esci", key="_logout", use_container_width=True):
        auth.logout()
        st.rerun()


_HIDE_SIDEBAR_CSS = """
<style>
[data-testid="stSidebar"],
[data-testid="stSidebarCollapsedControl"] { display: none !important; }
</style>
"""


def require_login() -> bool:
    """Show the login form and return False if the user is not authenticated.

    Hides the sidebar entirely when not logged in so navigation is not
    accessible to unauthenticated users.  No-op (returns True) in local dev
    where Supabase is not configured.
    """
    if auth.is_authenticated():
        return True
    st.markdown(_HIDE_SIDEBAR_CSS, unsafe_allow_html=True)
    auth.login_form()
    return False


def current_role() -> str:
    """Role of the logged-in user ("referee" | "admin"), cached in session state.

    Falls back to "referee" (without caching) when the backend is unreachable,
    so the app still renders and pages surface the backend error themselves.
    """
    role = st.session_state.get(auth.ROLE_KEY)
    if role:
        return role
    try:
        me = api_client.get_me()
    except httpx.HTTPError:
        return "referee"
    st.session_state[auth.ROLE_KEY] = me["role"]
    st.session_state[auth.SECTION_KEY] = me.get("section")
    return me["role"]


def current_section() -> str | None:
    """Section administered by the logged-in admin (None for referees)."""
    current_role()  # ensure the /api/me lookup happened
    return st.session_state.get(auth.SECTION_KEY)


def require_role(role: str) -> bool:
    """Defense-in-depth page guard: the nav already only registers the right
    pages per role, this blocks a page file run outside its intended role."""
    if current_role() == role:
        return True
    st.error("Pagina non disponibile per questo account.")
    return False


_FLASH_KEY = "_refdash_flash"


def flash(message: str = "Salvato") -> None:
    """Queue a green success toast to show on the next run (after st.rerun)."""
    st.session_state[_FLASH_KEY] = message


def show_flash() -> None:
    """Render the queued success toast, if any. Call once near the top of a page."""
    message = st.session_state.pop(_FLASH_KEY, None)
    if message:
        st.markdown(f"<div class='refdash-toast'>✅ {message}</div>", unsafe_allow_html=True)


def home_footer() -> None:
    """Render the author/version footer (used only on the Home page)."""
    st.markdown(
        f"<div class='refdash-footer'>Autore: {APP_AUTHOR} · Ver {APP_VERSION}</div>",
        unsafe_allow_html=True,
    )


def require_backend() -> bool:
    """Show an error banner and return False if the backend is unreachable."""
    if api_client.health():
        return True
    st.error(
        f"Backend non raggiungibile su {api_client.BACKEND_URL}. "
        "Avvia il backend con `bash scripts/run_backend.sh`."
    )
    return False


def season_selector() -> str | None:
    """Sidebar season selector. Returns the selected season label or None (all)."""
    try:
        seasons = [s["label"] for s in api_client.list_seasons()]
    except httpx.HTTPError:
        seasons = []
    options = ["Tutte le stagioni", *seasons]
    choice = st.sidebar.selectbox("Stagione", options, index=0)
    return None if choice == "Tutte le stagioni" else choice


def role_selector() -> str | None:
    """Sidebar role filter. Returns the role code or None (all)."""
    labels = {"Tutti i ruoli": None, **{v: k for k, v in ROLE_LABELS.items()}}
    choice = st.sidebar.selectbox("Ruolo", list(labels.keys()), index=0)
    return labels[choice]


def admin_season_selector() -> str | None:
    """Sidebar season selector for admins (seasons come from the section)."""
    try:
        seasons = api_client.admin_section_seasons()
    except httpx.HTTPError:
        seasons = []
    options = ["Tutte le stagioni", *seasons]
    choice = st.sidebar.selectbox("Stagione", options, index=0)
    return None if choice == "Tutte le stagioni" else choice


def page_header(title: str, subtitle: str = "") -> None:
    st.markdown(f"## {title}")
    if subtitle:
        st.markdown(f"<div class='refdash-subtitle'>{subtitle}</div>", unsafe_allow_html=True)
    st.write("")
