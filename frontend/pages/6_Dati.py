"""Data page: CSV export and full reset of all data."""

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from frontend import api_client, common  # noqa: E402

common.show_flash()

if not common.require_role("referee"):
    st.stop()

common.page_header("🗄️ Dati", "Esporta o azzera i tuoi dati")

if not common.require_backend():
    st.stop()

today = date.today().isoformat()

# --- Export ---------------------------------------------------------------
st.subheader("Esporta")

try:
    matches = api_client.list_matches()
except httpx.HTTPError:
    matches = []

st.markdown("**Gare in CSV**")
st.caption("Tutte le gare in formato tabellare, comodo per Excel o analisi esterne.")
if matches:
    df = pd.DataFrame(matches)
    columns = {
        "season_label": "Stagione",
        "match_date": "Data",
        "role": "Ruolo",
        "category": "Categoria",
        "category_code": "Codice",
        "matchday": "Giornata",
        "leg": "Fase",
        "home_team": "Casa",
        "away_team": "Ospite",
        "result": "Risultato",
        "declared_amount": "Dichiarato",
        "reimbursement_received": "Ricevuto",
        "received_date": "Data incasso",
        "received_amount": "Incassato",
        "notes": "Note",
    }
    df = df[list(columns)].rename(columns=columns)
    csv_bytes = df.to_csv(index=False).encode("utf-8-sig")
    st.download_button(
        "⬇️ Scarica CSV",
        data=csv_bytes,
        file_name=f"refdash-gare-{today}.csv",
        mime="text/csv",
    )
else:
    st.info("Nessuna gara da esportare.")

st.divider()


# --- Danger zone ----------------------------------------------------------
@st.dialog("Conferma cancellazione")
def _confirm_reset() -> None:
    st.write("Verranno eliminati **tutti i dati** (gare, stagioni e profilo).")
    st.caption("Operazione irreversibile. Hai scaricato un backup?")
    c1, c2 = st.columns(2)
    if c1.button("Annulla", width="stretch"):
        st.rerun()
    if c2.button("Cancella tutto", type="primary", width="stretch"):
        try:
            counts = api_client.delete_all_data()
        except Exception as exc:  # noqa: BLE001
            st.error(f"Errore: {exc}")
        else:
            common.flash(f"Database azzerato: {counts['matches']} gare eliminate")
            st.rerun()


st.subheader("⚠️ Zona pericolosa")
st.markdown(
    "Questa operazione **cancella tutti i dati** (gare, stagioni e profilo) in "
    "modo **irreversibile**. Scarica prima un backup qui sopra."
)
if st.button("🗑️ Cancella tutti i dati", type="primary"):
    _confirm_reset()
