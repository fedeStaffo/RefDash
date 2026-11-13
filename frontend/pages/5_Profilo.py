"""Profile page: view and edit the referee profile (from the PDF header)."""

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st  # noqa: E402

from frontend import api_client, common  # noqa: E402

common.show_flash()

if not common.require_role("referee"):
    st.stop()

common.page_header("👤 Profilo", "Dati dell'arbitro, dalla Scheda Tecnica")

if not common.require_backend():
    st.stop()

profile = api_client.get_profile()

if profile is None:
    st.info("Nessun profilo. Importa un PDF dalla pagina **📥 Importa**.")
    st.stop()


def _as_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


# Anagraphic fields come from the Scheda Tecnica and are locked: they are
# refreshed at every PDF import and cannot be edited manually (the backend
# rejects them too, so the section attribution for admins stays reliable).
st.markdown("##### Dati anagrafici")
st.caption(
    "I dati anagrafici provengono dalla Scheda Tecnica e si aggiornano "
    "a ogni importazione del PDF: non sono modificabili manualmente."
)
c1, c2 = st.columns(2)
c1.text_input("Nome e cognome", value=profile.get("full_name") or "", disabled=True)
c2.text_input("Sezione", value=profile.get("section") or "", disabled=True)
c3, c4 = st.columns(2)
c3.text_input("Qualifica", value=profile.get("qualification") or "", disabled=True)
c4.number_input(
    "Anzianità", min_value=0, step=1, value=int(profile.get("seniority") or 0), disabled=True
)
c5, c6 = st.columns(2)
c5.date_input(
    "Data di nascita",
    value=_as_date(profile.get("birth_date")),
    format="DD/MM/YYYY",
    disabled=True,
)
c6.text_input("Luogo di nascita", value=profile.get("birth_place") or "", disabled=True)
c7, _ = st.columns(2)
c7.date_input(
    "Scadenza certificato medico",
    value=_as_date(profile.get("medical_cert_expiry")),
    format="DD/MM/YYYY",
    disabled=True,
)

st.markdown("##### Contatti")
with st.form("profile"):
    c8, c9 = st.columns(2)
    email = c8.text_input("Email", value=profile.get("email") or "")
    phone = c9.text_input("Telefono", value=profile.get("phone") or "")

    if st.form_submit_button("Salva", type="primary"):
        payload = {"email": email or None, "phone": phone or None}
        try:
            api_client.update_profile(payload)
            common.flash("Profilo aggiornato")
            st.rerun()
        except Exception as exc:  # noqa: BLE001
            st.error(f"Errore: {exc}")

# Medical certificate expiry reminder.
expiry = _as_date(profile.get("medical_cert_expiry"))
if expiry:
    days = (expiry - date.today()).days
    if days < 0:
        st.error(f"⚠️ Certificato medico scaduto da {-days} giorni.")
    elif days < 30:
        st.warning(f"⏳ Certificato medico in scadenza tra {days} giorni.")
