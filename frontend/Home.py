"""RefDash — Streamlit frontend entrypoint and role-based router.

Pages are registered explicitly via ``st.navigation`` (the automatic pages/
discovery is off): referees get the full app, admins (organi tecnici) only get
the section statistics page. ``st.set_page_config`` runs ONLY here — page
files must not call it. Launch with: streamlit run frontend/Home.py
"""

import sys
from pathlib import Path

# Make the project root importable so `from frontend import ...` works
# regardless of the working directory Streamlit is launched from.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st  # noqa: E402
import streamlit.components.v1 as components  # noqa: E402

from frontend import auth, common  # noqa: E402

st.set_page_config(page_title="RefDash", page_icon="⚽", layout="wide")
common.inject_css()

# --- Supabase e-mail links (invite / signup confirmation) ------------------
# GoTrue delivers tokens in the URL fragment, which Python cannot read; the
# script below converts them into query params. We then move them into
# st.session_state and clear the URL immediately, so tokens never linger in a
# shareable/reloadable address (see SECURITY_AUDIT.md, finding A1).
_PENDING_LINK_KEY = "_refdash_pending_link"
_LINK_ERROR_KEY = "_refdash_link_error"

if auth.auth_mode() == "supabase":
    components.html(
        """
        <script>
        const hash = window.parent.location.hash.substring(1);
        if (hash && (hash.includes('type=invite') || hash.includes('type=signup'))) {
            window.parent.location.replace('/?' + hash);
        }
        </script>
        """,
        height=0,
    )

    _params = st.query_params
    if _params.get("type", "") in ("invite", "signup") and _params.get("access_token", ""):
        st.session_state[_PENDING_LINK_KEY] = {
            "type": _params.get("type", ""),
            "access_token": _params.get("access_token", ""),
            "refresh_token": _params.get("refresh_token", ""),
        }
        st.query_params.clear()
        st.rerun()

_pending = st.session_state.get(_PENDING_LINK_KEY)
if _pending and auth.auth_mode() == "supabase":
    if _pending["type"] == "signup":
        # Post-registration e-mail confirmation: just log the user in.
        _user = auth.fetch_user(_pending["access_token"])
        st.session_state.pop(_PENDING_LINK_KEY, None)
        if _user:
            auth.store_link_session(_pending["access_token"], _pending["refresh_token"], _user)
        else:
            # st.rerun() discards any UI queued in this run: persist the error
            # in session state and render it on the next run, above the login.
            st.session_state[_LINK_ERROR_KEY] = (
                "Link di conferma non valido o scaduto. Accedi o registrati di nuovo."
            )
        st.rerun()

    # type == "invite": the user must choose a password first.
    _, _col, _ = st.columns([1, 1.4, 1])
    with _col:
        st.markdown("## Benvenuto in RefDash")
        st.caption("Imposta la tua password per completare la registrazione.")
        with st.form("set_password_form"):
            _pw1 = st.text_input("Nuova password (min 8 caratteri)", type="password")
            _pw2 = st.text_input("Conferma password", type="password")
            _submitted = st.form_submit_button(
                "Imposta password", type="primary", use_container_width=True
            )
        if _submitted:
            if len(_pw1) < 8:
                st.error("La password deve contenere almeno 8 caratteri.")
            elif _pw1 != _pw2:
                st.error("Le password non coincidono.")
            else:
                _ok, _err, _user = auth.set_password(_pending["access_token"], _pw1)
                if _ok:
                    auth.store_link_session(
                        _pending["access_token"], _pending["refresh_token"], _user
                    )
                    st.session_state.pop(_PENDING_LINK_KEY, None)
                    st.rerun()
                else:
                    st.error(_err or "Errore durante l'impostazione della password.")
    st.stop()

_link_error = st.session_state.pop(_LINK_ERROR_KEY, None)
if _link_error:
    st.error(_link_error)

if not common.require_login():
    st.stop()

# --- Role-based navigation --------------------------------------------------
# Admins (organi tecnici) do not referee: they get the section pages only.
if common.current_role() == "admin":
    pages = [
        st.Page("pages/admin_home.py", title="Home", icon="🏛️", default=True),
        st.Page("pages/admin_dashboard.py", title="Dashboard", icon="📊"),
        st.Page("pages/admin_associati.py", title="Ricerca associati", icon="🔍"),
    ]
else:
    pages = [
        st.Page("pages/home.py", title="Home", icon="⚽", default=True),
        st.Page("pages/1_Dashboard.py", title="Dashboard", icon="📊"),
        st.Page("pages/2_Gare.py", title="Gare", icon="📋"),
        st.Page("pages/3_Rimborsi.py", title="Rimborsi", icon="💶"),
        st.Page("pages/4_Importa.py", title="Importa", icon="📥"),
        st.Page("pages/5_Profilo.py", title="Profilo", icon="👤"),
        st.Page("pages/6_Dati.py", title="Dati", icon="🗄️"),
    ]

common.sidebar_brand()
nav = st.navigation(pages)
common.sidebar_logout()
nav.run()
