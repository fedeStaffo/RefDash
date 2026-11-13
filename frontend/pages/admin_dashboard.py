"""Admin dashboard (organi tecnici): section-wide statistics and charts.

Aggregates only — never match-level data and never referee notes.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd  # noqa: E402
import plotly.express as px  # noqa: E402
import streamlit as st  # noqa: E402

from frontend import api_client, common  # noqa: E402

if not common.require_role("admin"):
    st.stop()

section = common.current_section() or ""
common.page_header(
    f"📊 Dashboard — Sezione {section.title()}",
    "Statistiche complete su gare e rimborsi della sezione",
)

if not common.require_backend():
    st.stop()

st.info(
    "ℹ️ I dati sono auto-dichiarati dagli arbitri (schede importate e modifiche "
    "manuali): non costituiscono un documento contabile ufficiale."
)

season = common.admin_season_selector()

summary = api_client.admin_section_summary(season=season)
if summary["total_matches"] == 0:
    st.info("Nessun dato per la sezione: gli arbitri non hanno ancora importato le loro schede.")
    st.stop()

# --- KPI cards ---------------------------------------------------------------
r1 = st.columns(4)
r1[0].metric("Arbitri", summary["referee_count"])
r1[1].metric("Gare", summary["total_matches"])
r1[2].metric("Incassato", common.euro(summary["received_total"]))
r1[3].metric("% incassata", f"{summary['collected_pct']:.0f}%")

st.divider()

# --- Reimbursement state donut + monthly expected vs received ----------------
left, right = st.columns(2)

with left:
    st.subheader("Stato rimborsi")
    by_status = api_client.admin_section_by_status(season=season)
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
    by_month = api_client.admin_section_by_month(season=season)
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

# --- Temporal trends ----------------------------------------------------------
st.subheader("Andamento temporale")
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

# --- Matches by category and by role ------------------------------------------
left2, right2 = st.columns(2)

with left2:
    st.subheader("Gare per categoria")
    by_cat = api_client.admin_section_by_category(season=season)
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
    by_role = api_client.admin_section_by_role(season=season)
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

# --- Per-referee views (one shared /referees call) -----------------------------
referees = api_client.admin_section_referees(season=season)
rdf = pd.DataFrame(referees)

left3, right3 = st.columns(2)

with left3:
    st.subheader("Top arbitri per importo in attesa")
    if not rdf.empty:
        top = rdf[rdf["pending_total"] > 0].nlargest(10, "pending_total")
        if not top.empty:
            fig = px.bar(
                top,
                x="pending_total",
                y="full_name",
                orientation="h",
                text=top["pending_total"].map(common.euro),
                labels={"pending_total": "In attesa €", "full_name": ""},
                color_discrete_sequence=[common.COLOR_PENDING],
            )
            fig.update_layout(yaxis={"categoryorder": "total ascending"})
            st.plotly_chart(
                common.style_fig(fig, height=380), width="stretch", config=common.PLOTLY_CONFIG
            )
        else:
            st.caption("Nessun rimborso in attesa nella sezione. 🎉")

with right3:
    st.subheader("Distribuzione qualifiche")
    if not rdf.empty:
        quals = rdf["qualification"].fillna("—").value_counts().reset_index()
        quals.columns = ["Qualifica", "Arbitri"]
        fig = px.pie(
            quals,
            names="Qualifica",
            values="Arbitri",
            hole=0.45,
            color_discrete_sequence=common.CHART_SEQUENCE,
        )
        fig.update_traces(textposition="inside", textinfo="percent+label")
        st.plotly_chart(
            common.style_fig(fig, height=380), width="stretch", config=common.PLOTLY_CONFIG
        )

if not rdf.empty and rdf["age"].notna().any():
    st.divider()
    st.subheader("Distribuzione età")
    ages = rdf[rdf["age"].notna()]
    fig = px.histogram(
        ages,
        x="age",
        nbins=12,
        labels={"age": "Età"},
        color_discrete_sequence=[common.PRIMARY],
    )
    fig.update_layout(yaxis_title="Arbitri", bargap=0.05)
    st.plotly_chart(common.style_fig(fig, height=300), width="stretch", config=common.PLOTLY_CONFIG)
