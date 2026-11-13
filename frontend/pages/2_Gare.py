"""Matches page: filter, edit inline (incl. marking reimbursements), add, delete."""

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from frontend import api_client, common  # noqa: E402

common.show_flash()

if not common.require_role("referee"):
    st.stop()

common.page_header("📋 Gare", "Consulta e modifica le gare; segna i rimborsi ricevuti")

if not common.require_backend():
    st.stop()

season = common.season_selector()
role = common.role_selector()

received_filter = st.sidebar.selectbox("Rimborso", ["Tutti", "Ricevuti", "In attesa"], index=0)
received_param = {"Tutti": None, "Ricevuti": True, "In attesa": False}[received_filter]

matches = api_client.list_matches(season=season, role=role, received=received_param)

if not matches:
    st.info("Nessuna gara trovata con i filtri attuali. Importa un PDF o cambia i filtri.")
    st.stop()

df = pd.DataFrame(matches)
# Italian-friendly working copy; keep `id` to map edits back to the API.
df["match_date"] = pd.to_datetime(df["match_date"]).dt.date
df["received_date"] = pd.to_datetime(df["received_date"]).dt.date
display_cols = [
    "id",
    "match_date",
    "role",
    "category",
    "home_team",
    "away_team",
    "result",
    "declared_amount",
    "reimbursement_received",
    "received_date",
    "received_amount",
    "notes",
]
df = df[display_cols]

st.caption(
    "Modifica direttamente nella tabella: spunta **Ricevuto** per segnare un "
    "rimborso incassato, poi premi **💾 Salva modifiche**."
)

edited = st.data_editor(
    df,
    key="matches_editor",
    width="stretch",
    hide_index=True,
    num_rows="fixed",
    column_config={
        "id": st.column_config.NumberColumn("ID", disabled=True, width="small"),
        "match_date": st.column_config.DateColumn("Data", format="DD/MM/YYYY"),
        "role": st.column_config.SelectboxColumn("Ruolo", options=list(common.ROLE_LABELS)),
        "category": st.column_config.TextColumn("Categoria"),
        "home_team": st.column_config.TextColumn("Casa"),
        "away_team": st.column_config.TextColumn("Ospite"),
        "result": st.column_config.TextColumn("Risultato", width="small"),
        "declared_amount": st.column_config.NumberColumn(
            "Dichiarato €", format="%.2f", disabled=True
        ),
        "reimbursement_received": st.column_config.CheckboxColumn("Ricevuto"),
        "received_date": st.column_config.DateColumn("Data incasso", format="DD/MM/YYYY"),
        "received_amount": st.column_config.NumberColumn("Incassato €", format="%.2f"),
        "notes": st.column_config.TextColumn("Note"),
    },
)

if st.button("💾 Salva modifiche", type="primary"):
    state = st.session_state["matches_editor"]
    edited_rows = state.get("edited_rows", {})
    if not edited_rows:
        st.info("Nessuna modifica da salvare.")
    else:
        editable = {
            "role",
            "category",
            "home_team",
            "away_team",
            "result",
            "reimbursement_received",
            "received_date",
            "received_amount",
            "notes",
        }
        ok, errors = 0, 0
        for row_idx, changes in edited_rows.items():
            match_id = int(df.iloc[int(row_idx)]["id"])
            payload = {}
            for field_name, value in changes.items():
                if field_name not in editable:
                    continue
                if isinstance(value, date):
                    value = value.isoformat()
                payload[field_name] = value
            # When a reimbursement is marked received without an explicit date,
            # default the received date to today for convenience.
            if payload.get("reimbursement_received") and "received_date" not in payload:
                payload["received_date"] = date.today().isoformat()
            try:
                api_client.update_match(match_id, payload)
                ok += 1
            except Exception:  # noqa: BLE001
                errors += 1
        if errors:
            st.error(f"{errors} modifiche non salvate; {ok} salvate.")
        elif ok:
            common.flash(f"Salvate {ok} modifiche")
            st.rerun()


# --- Delete a match -------------------------------------------------------
@st.dialog("Conferma eliminazione")
def _confirm_delete_match(match_id: int, label: str) -> None:
    st.write(f"Eliminare definitivamente la gara **{label}**?")
    st.caption("L'operazione è irreversibile.")
    c1, c2 = st.columns(2)
    if c1.button("Annulla", width="stretch"):
        st.rerun()
    if c2.button("Elimina", type="primary", width="stretch"):
        api_client.delete_match(match_id)
        common.flash("Gara eliminata")
        st.rerun()


with st.expander("🗑️ Elimina una gara"):
    options = {
        f"#{m['id']} · {m['match_date']} · {m['home_team']} - {m['away_team']}": m["id"]
        for m in matches
    }
    to_delete = st.selectbox("Seleziona la gara da eliminare", list(options))
    if st.button("Elimina definitivamente"):
        _confirm_delete_match(options[to_delete], to_delete)

# --- Add a new match ------------------------------------------------------
with st.expander("➕ Aggiungi una gara manualmente"):
    with st.form("add_match"):
        c1, c2, c3 = st.columns(3)
        season_label = c1.text_input("Stagione", value=season or "2025/2026")
        new_role = c2.selectbox("Ruolo", list(common.ROLE_LABELS))
        new_date = c3.date_input("Data", value=date.today())
        c4, c5, c6 = st.columns(3)
        new_category = c4.text_input("Categoria", value="PROMOZIONE")
        new_home = c5.text_input("Squadra casa")
        new_away = c6.text_input("Squadra ospite")
        c7, c8 = st.columns(2)
        new_result = c7.text_input("Risultato", value="")
        new_amount = c8.number_input("Importo dichiarato €", min_value=0.0, step=1.0, value=0.0)
        if st.form_submit_button("Aggiungi", type="primary"):
            payload = {
                "season_label": season_label,
                "role": new_role,
                "match_date": new_date.isoformat(),
                "category": new_category,
                "home_team": new_home,
                "away_team": new_away,
                "result": new_result or None,
                "declared_amount": new_amount or None,
            }
            try:
                api_client.create_match(payload)
                common.flash("Gara aggiunta")
                st.rerun()
            except Exception as exc:  # noqa: BLE001
                st.error(f"Errore: {exc}")
