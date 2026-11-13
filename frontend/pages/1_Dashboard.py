"""Dashboard page: complete set of statistics and Plotly charts."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd  # noqa: E402
import plotly.express as px  # noqa: E402
import streamlit as st  # noqa: E402

from frontend import api_client, common  # noqa: E402

if not common.require_role("referee"):
    st.stop()

common.page_header("📊 Dashboard", "Statistiche complete su gare e rimborsi")

if not common.require_backend():
    st.stop()

season = common.season_selector()
role = common.role_selector()

summary = api_client.stats_summary(season=season, role=role)
if summary["total_matches"] == 0:
    st.info("Nessun dato. Importa un PDF dalla pagina **📥 Importa**.")
    st.stop()

# --- KPI cards ------------------------------------------------------------
r1 = st.columns(4)
r1[0].metric("Gare", summary["total_matches"])
r1[1].metric("Rimborsi ricevuti", summary["received_count"])
r1[2].metric("Rimborsi in attesa", summary["pending_count"])
r1[3].metric("% incassata", f"{summary['collected_pct']:.0f}%")

r2 = st.columns(4)
r2[0].metric("Atteso totale", common.euro(summary["expected_total"]))
r2[1].metric("Incassato", common.euro(summary["received_total"]))
r2[2].metric("In attesa", common.euro(summary["pending_total"]))
r2[3].metric("Importo medio", common.euro(summary["avg_amount"]))

st.divider()

# --- Reimbursement state donut + monthly expected vs received -------------
left, right = st.columns(2)

with left:
    st.subheader("Stato rimborsi")
    by_status = api_client.stats_by_status(season=season, role=role)
    if by_status:
        sdf = pd.DataFrame(by_status)
        sdf["Stato"] = sdf["state"].map(common.REIMBURSEMENT_STATE_LABELS).fillna(sdf["state"])
        fig = px.pie(
            sdf,
            names="Stato",
            values="count",
            hole=0.55,
            color="Stato",
            color_discrete_map={
                "Ricevuto": common.COLOR_RECEIVED,
                "In attesa": common.COLOR_PENDING,
                "Non applicabile": common.COLOR_NEUTRAL,
            },
        )
        fig.update_traces(textposition="inside", textinfo="percent+label")
        st.plotly_chart(common.style_fig(fig), width="stretch", config=common.PLOTLY_CONFIG)

with right:
    st.subheader("Atteso vs incassato per mese")
    by_month = api_client.stats_by_month(season=season, role=role)
    if by_month:
        mdf = pd.DataFrame(by_month)
        long = mdf.melt(
            id_vars="month",
            value_vars=["expected_total", "received_total"],
            var_name="tipo",
            value_name="importo",
        )
        long["tipo"] = long["tipo"].map({"expected_total": "Atteso", "received_total": "Incassato"})
        fig = px.bar(
            long,
            x="month",
            y="importo",
            color="tipo",
            barmode="group",
            labels={"month": "Mese", "importo": "Importo €", "tipo": ""},
            color_discrete_map={
                "Atteso": common.COLOR_EXPECTED,
                "Incassato": common.COLOR_RECEIVED,
            },
        )
        st.plotly_chart(common.style_fig(fig), width="stretch", config=common.PLOTLY_CONFIG)

st.divider()

# --- Matches by category and by role --------------------------------------
left2, right2 = st.columns(2)

with left2:
    st.subheader("Gare per categoria")
    by_cat = api_client.stats_by_category(season=season, role=role)
    if by_cat:
        cdf = pd.DataFrame(by_cat)
        fig = px.bar(
            cdf,
            x="count",
            y="category",
            orientation="h",
            labels={"count": "Gare", "category": ""},
            text="count",
            color="expected_total",
            color_continuous_scale="Tealgrn",
        )
        fig.update_layout(
            yaxis={"categoryorder": "total ascending"},
            coloraxis_colorbar_title="Atteso €",
        )
        st.plotly_chart(
            common.style_fig(fig, height=380), width="stretch", config=common.PLOTLY_CONFIG
        )

with right2:
    st.subheader("Gare per ruolo")
    by_role = api_client.stats_by_role(season=season)
    if by_role:
        rdf = pd.DataFrame(by_role)
        rdf["Ruolo"] = rdf["role"].map(common.ROLE_LABELS).fillna(rdf["role"])
        fig = px.bar(
            rdf,
            x="Ruolo",
            y="count",
            text="count",
            labels={"count": "Gare"},
            color="Ruolo",
            color_discrete_sequence=common.CHART_SEQUENCE,
        )
        fig.update_layout(showlegend=False)
        st.plotly_chart(common.style_fig(fig), width="stretch", config=common.PLOTLY_CONFIG)
        st.caption("Importo medio per ruolo")
        st.dataframe(
            rdf.assign(
                **{
                    "Importo medio": rdf["avg_amount"].map(common.euro),
                    "Atteso totale": rdf["expected_total"].map(common.euro),
                }
            )[["Ruolo", "count", "Importo medio", "Atteso totale"]].rename(
                columns={"count": "Gare"}
            ),
            hide_index=True,
            width="stretch",
        )

st.divider()

# --- Temporal trends ------------------------------------------------------
st.subheader("Andamento temporale")
by_month = api_client.stats_by_month(season=season, role=role)
if by_month:
    mdf = pd.DataFrame(by_month).sort_values("month")
    mdf["cumulato_incassato"] = mdf["received_total"].cumsum()
    t1, t2 = st.columns(2)
    with t1:
        fig = px.line(
            mdf,
            x="month",
            y="count",
            markers=True,
            labels={"month": "Mese", "count": "Gare"},
        )
        fig.update_traces(line_color=common.COLOR_EXPECTED)
        st.plotly_chart(
            common.style_fig(fig, height=300), width="stretch", config=common.PLOTLY_CONFIG
        )
    with t2:
        fig = px.area(
            mdf,
            x="month",
            y="cumulato_incassato",
            labels={"month": "Mese", "cumulato_incassato": "Incassato cumulato €"},
        )
        fig.update_traces(line_color=common.COLOR_RECEIVED, fillcolor="rgba(16,185,129,.18)")
        st.plotly_chart(
            common.style_fig(fig, height=300), width="stretch", config=common.PLOTLY_CONFIG
        )

st.divider()

# --- Andata/Ritorno + top teams (computed from the full match list) -------
matches = api_client.list_matches(season=season, role=role)
mdf = pd.DataFrame(matches)
b1, b2 = st.columns(2)

with b1:
    st.subheader("Andata vs Ritorno")
    leg_df = mdf[mdf["leg"].notna()].copy() if not mdf.empty else mdf
    if not leg_df.empty:
        leg_df["Fase"] = leg_df["leg"].map(common.LEG_LABELS)
        counts = leg_df["Fase"].value_counts().reset_index()
        counts.columns = ["Fase", "Gare"]
        fig = px.pie(
            counts,
            names="Fase",
            values="Gare",
            hole=0.45,
            color_discrete_sequence=[common.COLOR_EXPECTED, common.COLOR_PENDING],
        )
        fig.update_traces(textposition="inside", textinfo="percent+label")
        st.plotly_chart(
            common.style_fig(fig, height=300), width="stretch", config=common.PLOTLY_CONFIG
        )
    else:
        st.caption("Nessuna gara di campionato (con andata/ritorno) nei dati filtrati.")

with b2:
    st.subheader("Squadre più frequenti")
    if not mdf.empty:
        teams = pd.concat([mdf["home_team"], mdf["away_team"]])
        top = teams.value_counts().head(10).reset_index()
        top.columns = ["Squadra", "Incontri"]
        fig = px.bar(
            top,
            x="Incontri",
            y="Squadra",
            orientation="h",
            text="Incontri",
            color_discrete_sequence=[common.PRIMARY],
        )
        fig.update_layout(yaxis={"categoryorder": "total ascending"})
        st.plotly_chart(
            common.style_fig(fig, height=380), width="stretch", config=common.PLOTLY_CONFIG
        )
