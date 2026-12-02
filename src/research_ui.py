"""Experiment inspection in the existing Streamlit interface."""

import json
import os
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st


def experiment_panel():
    st.subheader("Experimentos com várias sementes")
    source = st.radio("Origem", ["Relatórios locais", "MySQL"], horizontal=True)
    if source == "Relatórios locais":
        root = Path(__file__).resolve().parents[1] / "reports"
        choices = sorted(p for p in root.glob("*/manifest.json") if (p.parent / "runs.csv").exists())
        if not choices:
            st.info("Execute python -m src.experiments para gerar distribuições e intervalos de confiança.")
            return
        selected = st.selectbox("Experimento", choices, format_func=lambda p: p.parent.name)
        manifest = json.loads(selected.read_text())
        runs = pd.read_csv(selected.parent / "runs.csv")
        effects = pd.read_csv(selected.parent / "effects.csv")
    else:
        if not st.checkbox("Consultar MySQL configurado por MG_MYSQL_*"):
            return
        import pymysql

        try:
            connection = pymysql.connect(
                host=os.getenv("MG_MYSQL_HOST", "127.0.0.1"),
                port=int(os.getenv("MG_MYSQL_PORT", "3306")),
                user=os.getenv("MG_MYSQL_USER", "market_genesis"),
                password=os.getenv("MG_MYSQL_PASSWORD", ""),
                database=os.getenv("MG_MYSQL_DATABASE", "market_genesis"),
                unix_socket=os.getenv("MG_MYSQL_SOCKET"),
                connect_timeout=3,
            )
            try:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT experiment_id, manifest_json FROM research_experiments ORDER BY experiment_id"
                    )
                    manifests = {row[0]: json.loads(row[1]) for row in cursor.fetchall()}
                    if not manifests:
                        st.info("Nenhum experimento salvo")
                        return
                    experiment_id = st.selectbox("ID", list(manifests))
                    manifest = {"experiment_id": experiment_id, **manifests[experiment_id]}
                    cursor.execute(
                        "SELECT scenario, seed, summary_json FROM research_runs WHERE experiment_id=%s",
                        (experiment_id,),
                    )
                    runs = pd.DataFrame(
                        {"scenario": r[0], "seed": r[1], **json.loads(r[2])} for r in cursor.fetchall()
                    )
                    cursor.execute(
                        "SELECT effects_json FROM research_aggregates WHERE experiment_id=%s",
                        (experiment_id,),
                    )
                    row = cursor.fetchone()
                    effects = pd.DataFrame(json.loads(row[0])) if row else pd.DataFrame()
            finally:
                connection.close()
        except pymysql.MySQLError as exc:
            st.error(
                f"Consulta MySQL falhou ({type(exc).__name__}). Verifique configuração e disponibilidade."
            )
            return
    st.caption(
        f"{len(runs)} episódios sintéticos · {len(manifest['seeds'])} sementes · horizonte {manifest['horizon']} · motor {manifest['engine']}"
    )
    metric = st.selectbox(
        "Métrica entre sementes", ["volatility", "mean_spread", "mean_depth", "two_sided_fraction", "volume"]
    )
    st.plotly_chart(px.box(runs, x="scenario", y=metric, points="all"), width="stretch")
    st.caption(
        "Cada ponto representa uma semente. Spreads são condicionais a livro bilateral; consulte a fração de disponibilidade. IC 95% por bootstrap pareado entre sementes, sem correção por comparações múltiplas."
    )
    if not effects.empty:
        st.dataframe(effects[effects.metric == metric], hide_index=True, width="stretch")
    with st.expander("Distribuições por execução e proveniência"):
        st.dataframe(runs, hide_index=True)
        st.json(manifest)
        st.download_button("Baixar resultados", runs.to_csv(index=False), file_name="experiment_runs.csv")
