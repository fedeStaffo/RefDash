"""Reimbursements page: focused view on the "pacchi" still pending."""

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

common.page_header("💶 Rimborsi", "I pacchi in attesa e quanto hai già incassato")

if not common.require_backend():
    st.stop()

season = common.season_selector()
role = common.role_selector()

summary = api_client.stats_summary(season=season, role=role)
c1, c2, c3, c4 = st.columns(4)
c1.metric("Atteso totale", common.euro(summary["expected_total"]))
c2.metric("Incassato", common.euro(summary["received_total"]))
c3.metric("In attesa", common.euro(summary["pending_total"]))
c4.metric("% incassata", f"{summary['collected_pct']:.0f}%")

st.progress(min(summary["collected_pct"] / 100, 1.0))

st.divider()
st.subheader("Pacchi in attesa")

pending = api_client.list_matches(season=season, role=role, received=False)
# Only rows with a declared amount and actually played are real pending packages.
pending = [m for m in pending if m["status"] == "PLAYED" and m["declared_amount"]]

if not pending:
    st.success("Nessun rimborso in attesa con i filtri attuali. 🎉")
    st.stop()

df = pd.DataFrame(pending)
df["match_date"] = pd.to_datetime(df["match_date"]).dt.date

# Select-all / deselect-all: changing the editor key re-initialises the
# checkbox column with the chosen default without shifting the layout.
st.session_state.setdefault("rimborsi_mark_default", False)
st.session_state.setdefault("rimborsi_editor_rev", 0)

sel_col, desel_col, _ = st.columns([1, 1, 3])
if sel_col.button("☑️ Seleziona tutto", width="stretch"):
    st.session_state.rimborsi_mark_default = True
    st.session_state.rimborsi_editor_rev += 1
if desel_col.button("⬜ Deseleziona tutto", width="stretch"):
    st.session_state.rimborsi_mark_default = False
    st.session_state.rimborsi_editor_rev += 1

df["mark"] = st.session_state.rimborsi_mark_default
view = df[["mark", "id", "match_date", "category", "home_team", "away_team", "declared_amount"]]

st.caption("Spunta i rimborsi che hai ricevuto e premi **Segna come ricevuti**.")
edited = st.data_editor(
    view,
    key=f"pending_editor_{st.session_state.rimborsi_editor_rev}",
    width="stretch",
    hide_index=True,
    column_config={
        "mark": st.column_config.CheckboxColumn("✓", width="small"),
        "id": st.column_config.NumberColumn("ID", disabled=True, width="small"),
        "match_date": st.column_config.DateColumn("Data", format="DD/MM/YYYY", disabled=True),
        "category": st.column_config.TextColumn("Categoria", disabled=True),
        "home_team": st.column_config.TextColumn("Casa", disabled=True),
        "away_team": st.column_config.TextColumn("Ospite", disabled=True),
        "declared_amount": st.column_config.NumberColumn("Importo €", format="%.2f", disabled=True),
    },
)

selected_ids = [int(r["id"]) for _, r in edited.iterrows() if r["mark"]]
col_a, col_b = st.columns([1, 2], vertical_alignment="bottom")
received_on = col_a.date_input("Data incasso", value=date.today())
mark_label = f"Segna come ricevuti ({len(selected_ids)})"
if col_b.button(mark_label, type="primary", disabled=not selected_ids, width="stretch"):
    ok = 0
    for match_id in selected_ids:
        try:
            api_client.update_match(
                match_id,
                {"reimbursement_received": True, "received_date": received_on.isoformat()},
            )
            ok += 1
        except Exception:  # noqa: BLE001
            pass
    # Reset the selection so the remaining rows are not left pre-checked.
    st.session_state.rimborsi_mark_default = False
    st.session_state.rimborsi_editor_rev += 1
    common.flash(f"Segnati {ok} rimborsi come ricevuti")
    st.rerun()
