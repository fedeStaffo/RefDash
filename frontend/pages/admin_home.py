"""Admin landing page (organi tecnici): hero, section KPIs, usage cards."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st  # noqa: E402

from frontend import api_client, common  # noqa: E402

if not common.require_role("admin"):
    st.stop()

section = (common.current_section() or "").title()
st.markdown(
    f"""
    <div class="refdash-hero">
        <h1>⚽ RefDash</h1>
        <p>Sezione {section} — panoramica dei rimborsi degli arbitri,
        dalle Schede Tecniche importate.</p>
    </div>
    """,
    unsafe_allow_html=True,
)
st.write("")

if not common.require_backend():
    st.stop()

# --- Section KPIs -----------------------------------------------------------
summary = api_client.admin_section_summary()
if summary["total_matches"] == 0 and summary["referee_count"] == 0:
    st.info("Nessun dato per la sezione: gli arbitri non hanno ancora importato le loro schede.")
else:
    r1 = st.columns(4)
    r1[0].metric("Arbitri", summary["referee_count"])
    r1[1].metric("Gare", summary["total_matches"])
    r1[2].metric("Rimborsi ricevuti", summary["received_count"])
    r1[3].metric("Rimborsi in attesa", summary["pending_count"])

    r2 = st.columns(4)
    r2[0].metric("Atteso totale", common.euro(summary["expected_total"]))
    r2[1].metric("Incassato", common.euro(summary["received_total"]))
    r2[2].metric("In attesa", common.euro(summary["pending_total"]))
    r2[3].metric("% incassata", f"{summary['collected_pct']:.0f}%")

st.write("")

# --- How to use it ----------------------------------------------------------
st.markdown("#### Come funziona")
cards = [
    (
        "📊",
        "Dashboard",
        "Grafici della sezione: stato dei rimborsi, andamento mensile, categorie, "
        "ruoli e molto altro.",
    ),
    (
        "🔍",
        "Ricerca associati",
        "Tabella di tutti gli arbitri della sezione con filtri per nome, età, "
        "qualifica e rimborsi in attesa.",
    ),
    (
        "📥",
        "Dati auto-dichiarati",
        "I numeri arrivano dalle schede importate e dalle modifiche manuali "
        "degli arbitri: non sono un documento contabile ufficiale.",
    ),
]
cols = st.columns(3)
for col, (icon, title, desc) in zip(cols, cards, strict=False):
    col.markdown(
        f"<div class='refdash-card'><div class='ic'>{icon}</div>"
        f"<h4>{title}</h4><p>{desc}</p></div>",
        unsafe_allow_html=True,
    )

st.write("")
st.caption(
    "Gli arbitri che non hanno ancora importato una Scheda Tecnica (nessun profilo "
    "con sezione) non compaiono nelle statistiche. Usa il menu a sinistra per navigare."
)

common.home_footer()
