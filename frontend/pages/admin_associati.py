"""Admin referee directory (organi tecnici): searchable/filterable section table.

Anagraphics + contacts + reimbursement aggregates per referee — never
match-level data and never notes.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from frontend import api_client, common  # noqa: E402

if not common.require_role("admin"):
    st.stop()

section = common.current_section() or ""
common.page_header(
    f"🔍 Ricerca associati — Sezione {section.title()}",
    "Anagrafica e situazione rimborsi degli arbitri della sezione",
)

if not common.require_backend():
    st.stop()

season = common.admin_season_selector()

referees = api_client.admin_section_referees(season=season)
if not referees:
    st.info("Nessun arbitro con dati nella sezione: nessuna Scheda Tecnica importata.")
    st.stop()

rdf = pd.DataFrame(referees)

# --- Filters ------------------------------------------------------------------
f1, f2, f3, f4 = st.columns([1.4, 1.4, 1.2, 1])
name_query = f1.text_input("Cerca per nome", placeholder="es. Rossi")
qualifications = sorted(rdf["qualification"].dropna().unique())
selected_quals = f2.multiselect("Qualifica", options=qualifications)
ages = rdf["age"].dropna()
if not ages.empty:
    age_lo, age_hi = int(ages.min()), int(ages.max())
    if age_lo < age_hi:
        age_range = f3.slider("Età", min_value=age_lo, max_value=age_hi, value=(age_lo, age_hi))
    else:
        age_range = (age_lo, age_hi)
        f3.caption(f"Età: {age_lo} anni (unico valore)")
else:
    age_range = None
    f3.caption("Età non disponibile")
only_pending = f4.checkbox("Solo con rimborsi in attesa")

filtered = rdf
if name_query:
    filtered = filtered[filtered["full_name"].str.contains(name_query, case=False, na=False)]
if selected_quals:
    filtered = filtered[filtered["qualification"].isin(selected_quals)]
if age_range and age_range != (int(ages.min()), int(ages.max())):
    # An untouched slider keeps rows with unknown age; narrowing it filters them out.
    filtered = filtered[filtered["age"].between(age_range[0], age_range[1])]
if only_pending:
    filtered = filtered[filtered["pending_count"] > 0]

st.caption(f"{len(filtered)} arbitri su {len(rdf)}")

# --- Table --------------------------------------------------------------------
if filtered.empty:
    st.info("Nessun arbitro corrisponde ai filtri selezionati.")
else:

    def _date_it(series: pd.Series) -> pd.Series:
        return pd.to_datetime(series).dt.strftime("%d/%m/%Y")

    display = pd.DataFrame(
        {
            "Arbitro": filtered["full_name"],
            "Età": filtered["age"].map(lambda v: int(v) if pd.notna(v) else None),
            "Qualifica": filtered["qualification"].fillna("—"),
            "Anzianità": filtered["seniority"],
            "Scad. cert. medico": _date_it(filtered["medical_cert_expiry"]).fillna("—"),
            "Email": filtered["email"].fillna("—"),
            "Telefono": filtered["phone"].fillna("—"),
            "Gare": filtered["matches_count"],
            "Atteso": filtered["expected_total"].map(common.euro),
            "Incassato": filtered["received_total"].map(common.euro),
            "In attesa": filtered["pending_total"].map(common.euro),
            "N. in attesa": filtered["pending_count"],
        }
    )
    st.dataframe(display, hide_index=True, width="stretch")

st.caption(
    "ℹ️ Dati auto-dichiarati dagli arbitri (schede importate e modifiche manuali). "
    "Gli arbitri senza Scheda Tecnica importata non compaiono nell'elenco."
)
