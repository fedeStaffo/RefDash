"""Landing page for referees (hero, quick stats, feature cards)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st  # noqa: E402

from frontend import api_client, common  # noqa: E402

if not common.require_role("referee"):
    st.stop()

st.markdown(
    """
    <div class="refdash-hero">
        <h1>⚽ RefDash</h1>
        <p>Gestione dei rimborsi arbitrali e statistiche delle gare,
        direttamente dalla tua Scheda Tecnica.</p>
    </div>
    """,
    unsafe_allow_html=True,
)
st.write("")

if not common.require_backend():
    st.stop()

# --- Quick stats ----------------------------------------------------------
try:
    seasons = api_client.list_seasons()
except Exception:  # noqa: BLE001
    seasons = []

if seasons:
    summary = api_client.stats_summary()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Stagioni", len(seasons))
    c2.metric("Gare", summary["total_matches"])
    c3.metric("Incassato", common.euro(summary["received_total"]))
    c4.metric("In attesa", common.euro(summary["pending_total"]))
else:
    st.info("👋 Nessun dato presente. Vai su **📥 Importa** per caricare il primo PDF.")

st.write("")

# --- What it does ---------------------------------------------------------
st.markdown("#### Come funziona")
cards = [
    (
        "📥",
        "Importa",
        "Carica il PDF di una stagione: gare, ruoli e importi riconosciuti in automatico.",
    ),
    ("📋", "Gare", "Consulta e modifica le gare; segna quali rimborsi hai ricevuto."),
    ("💶", "Rimborsi", "Vista dedicata ai pacchi ancora in attesa di pagamento."),
    ("📊", "Dashboard", "Statistiche per categoria, ruolo, mese e stato dei rimborsi."),
]
cols = st.columns(4)
for col, (icon, title, desc) in zip(cols, cards, strict=False):
    col.markdown(
        f"<div class='refdash-card'><div class='ic'>{icon}</div>"
        f"<h4>{title}</h4><p>{desc}</p></div>",
        unsafe_allow_html=True,
    )

st.write("")
st.caption(
    "Il PDF indica l'importo del rimborso ma non se è stato incassato: in RefDash "
    "lo segni tu, gara per gara. Usa il menu a sinistra per navigare."
)

common.home_footer()
