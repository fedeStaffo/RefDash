"""Import page: upload a season PDF and show the import summary."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx  # noqa: E402
import streamlit as st  # noqa: E402

from frontend import api_client, common  # noqa: E402

if not common.require_role("referee"):
    st.stop()

common.page_header("📥 Importa", "Carica la Scheda Tecnica PDF di una stagione")

if not common.require_backend():
    st.stop()

st.markdown(
    """
Carica il PDF della *Scheda Tecnica* (una stagione per file). RefDash riconosce
automaticamente le gare, i ruoli, le categorie e gli importi dei rimborsi.

> Re-importare lo stesso PDF aggiorna i dati anagrafici delle gare **senza
> cancellare** i rimborsi che hai già segnato come ricevuti.
"""
)

uploaded = st.file_uploader("Seleziona il PDF", type=["pdf"])

if uploaded is not None and st.button("Importa", type="primary"):
    with st.spinner("Analisi del PDF in corso…"):
        try:
            summary = api_client.import_pdf(uploaded.name, uploaded.getvalue())
        except httpx.HTTPStatusError as exc:
            detail = exc.response.json().get("detail", str(exc))
            # 409 = identity conflict: the backend sends {"code", "message"}.
            code = detail.get("code") if isinstance(detail, dict) else None
            if code == "identity_mismatch":
                st.error(
                    "⛔ La scheda appartiene a un altro arbitro: puoi importare solo "
                    "le tue Schede Tecniche. Per cambiare l'identità del profilo devi "
                    "prima cancellare i tuoi dati dalla pagina **🗄️ Dati**."
                )
            elif code == "identity_taken":
                st.error(
                    "⛔ Questa identità risulta già registrata da un altro account: "
                    "non è possibile importare la stessa Scheda Tecnica su due account."
                )
            elif isinstance(detail, dict):
                st.error(f"Importazione fallita: {detail.get('message', detail)}")
            else:
                st.error(f"Importazione fallita: {detail}")
        except httpx.HTTPError as exc:
            st.error(f"Errore di connessione: {exc}")
        else:
            st.success(f"Importazione completata per la stagione {summary['season_label']}.")
            c1, c2, c3, c4, c5 = st.columns(5)
            c1.metric("Gare lette", summary["total_parsed"])
            c2.metric("Nuove", summary["imported"])
            c3.metric("Aggiornate", summary["updated"])
            c4.metric("Invariate", summary["skipped"])
            c5.metric(
                "Escluse", summary["excluded"], help="Sostituzioni/rifiutate: non sono prestazioni"
            )
            st.info("Vai su **📋 Gare** o **📊 Dashboard** per consultare i dati.")
