"""Dashboard Streamlit do Market Genesis."""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.metrics import (
    agents_dataframe,
    depth_dataframe,
    equity_history_dataframe,
    market_history_dataframe,
    market_history_to_csv,
    participation_dataframe,
    results_to_csv,
    trade_statistics,
    trades_dataframe,
    trades_to_csv,
    volume_history_dataframe,
)
from src.simulation import Simulation, SimulationConfig, SimulationStatus
from src.storage import DEFAULT_DB_PATH, Storage
from src.agents import AGENT_TYPE_LABELS
from src.research_ui import experiment_panel

# ---------------------------------------------------------------------------
# Configuração e estilo
# ---------------------------------------------------------------------------
DEFAULT_CONFIG = SimulationConfig(
    seed=42,
    initial_fundamental_price=100,
    total_events=1000,
    initial_cash=50_000,
    initial_inventory=500,
    num_random_traders=4,
    num_fundamentalists=3,
    num_trend_followers=3,
    fundamental_mean_reversion=0.02,
    fundamental_volatility=1.4,
)
DB_PATH = Path(os.environ.get("MARKET_GENESIS_DB", str(DEFAULT_DB_PATH))).expanduser()

STATUS_LABELS = {
    SimulationStatus.READY: "Pronta",
    SimulationStatus.RUNNING: "Em execução",
    SimulationStatus.PAUSED: "Pausada",
    SimulationStatus.FINISHED: "Concluída",
}
STATUS_ICONS = {
    SimulationStatus.READY: "○",
    SimulationStatus.RUNNING: "🟢",
    SimulationStatus.PAUSED: "⏸",
    SimulationStatus.FINISHED: "✓",
}
TYPE_COLORS = {
    "zi": "#7C3AED",
    "noise": "#D946EF",
    "market_maker": "#0EA5E9",
    "random": "#636EFA",
    "fundamentalist": "#00A878",
    "trend": "#F97316",
}
TYPE_LABELS = {
    **AGENT_TYPE_LABELS,
    "random": "Random Trader",
    "fundamentalist": "Fundamentalist",
    "trend": "Trend Follower",
}
BID_COLOR = "#16A34A"
ASK_COLOR = "#DC2626"
FUNDAMENTAL_COLOR = "#64748B"
TRADE_COLOR = "#0F172A"


st.set_page_config(
    page_title="Market Genesis",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .block-container {padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1500px;}
    .mg-hero {
        background: linear-gradient(120deg, #0f172a 0%, #1e3a5f 55%, #0f766e 100%);
        color: #f8fafc; padding: 1.35rem 1.6rem; border-radius: 18px;
        margin-bottom: 1rem; box-shadow: 0 10px 30px rgba(15, 23, 42, .16);
    }
    .mg-hero h1 {margin: 0; font-size: 2.0rem; letter-spacing: -.03em;}
    .mg-hero p {margin: .35rem 0 0; color: #cbd5e1; max-width: 900px;}
    .mg-kicker {font-size: .75rem; text-transform: uppercase; letter-spacing: .14em;
        color: #5eead4; font-weight: 700; margin-bottom: .35rem;}
    .mg-card {border: 1px solid rgba(100, 116, 139, .25); border-radius: 14px;
        padding: .8rem 1rem; background: rgba(148, 163, 184, .06);}
    .mg-note {color: #64748b; font-size: .83rem;}
    [data-testid="stMetricValue"] {font-size: 1.45rem;}
    [data-testid="stSidebar"] {min-width: 340px;}
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource
def get_storage(db_path: str) -> Storage:
    return Storage(db_path)


def fmt_int(value) -> str:
    return "—" if value is None else f"{int(value):,}".replace(",", ".")


def fmt_float(value, decimals: int = 2) -> str:
    return (
        "—"
        if value is None
        else f"{value:,.{decimals}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    )


def persist(simulation: Simulation) -> None:
    try:
        get_storage(str(DB_PATH)).sync_simulation(simulation)
    except Exception as exc:  # pragma: no cover - defensivo para o dashboard
        st.sidebar.warning(f"Não foi possível salvar no SQLite: {exc}")


def create_simulation(config: SimulationConfig) -> Simulation:
    simulation = Simulation(config)
    st.session_state.simulation = simulation
    persist(simulation)
    return simulation


def apply_price_chart(simulation: Simulation) -> go.Figure:
    market = market_history_dataframe(simulation)
    trades = trades_dataframe(simulation)
    fig = go.Figure()
    if not market.empty:
        fig.add_trace(
            go.Scatter(
                x=market["event_index"],
                y=market["best_bid"],
                mode="lines",
                name="Melhor bid",
                line=dict(color=BID_COLOR, width=1.2, dash="dot"),
                connectgaps=False,
            )
        )
        fig.add_trace(
            go.Scatter(
                x=market["event_index"],
                y=market["best_ask"],
                mode="lines",
                name="Melhor ask",
                line=dict(color=ASK_COLOR, width=1.2, dash="dot"),
                connectgaps=False,
            )
        )
        fig.add_trace(
            go.Scatter(
                x=market["event_index"],
                y=market["fundamental_price"],
                mode="lines",
                name="Valor fundamental",
                line=dict(color=FUNDAMENTAL_COLOR, width=1.7, dash="dash"),
            )
        )
    if not trades.empty:
        fig.add_trace(
            go.Scatter(
                x=trades["timestamp"],
                y=trades["price"],
                mode="lines+markers",
                name="Preços negociados",
                line=dict(color=TRADE_COLOR, width=2),
                marker=dict(size=5, color=TRADE_COLOR),
                customdata=trades[["quantity", "buyer_agent_id", "seller_agent_id"]],
                hovertemplate=(
                    "Evento %{x}<br>Preço %{y} ticks<br>Qtd %{customdata[0]}"
                    "<br>Comprador %{customdata[1]}<br>Vendedor %{customdata[2]}<extra></extra>"
                ),
            )
        )
    fig.update_layout(
        title="Preço negociado e valor fundamental",
        xaxis_title="Evento da simulação",
        yaxis_title="Preço (ticks)",
        template="plotly_white",
        height=410,
        margin=dict(l=20, r=20, t=55, b=25),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
        hovermode="x unified",
    )
    return fig


def spread_chart(simulation: Simulation) -> go.Figure:
    market = market_history_dataframe(simulation)
    fig = go.Figure()
    if not market.empty:
        fig.add_trace(
            go.Scatter(
                x=market["event_index"],
                y=market["spread"],
                mode="lines",
                line=dict(color="#7C3AED", width=2),
                fill="tozeroy",
                fillcolor="rgba(124, 58, 237, .12)",
                name="Spread",
                connectgaps=False,
            )
        )
    fig.update_layout(
        title="Spread ao longo do tempo",
        xaxis_title="Evento",
        yaxis_title="Ticks",
        template="plotly_white",
        height=285,
        margin=dict(l=20, r=20, t=55, b=25),
        showlegend=False,
    )
    return fig


def volume_chart(simulation: Simulation) -> go.Figure:
    volume = volume_history_dataframe(simulation)
    fig = go.Figure()
    if not volume.empty:
        fig.add_trace(
            go.Scatter(
                x=volume["event_index"],
                y=volume["cumulative_volume"],
                mode="lines",
                line=dict(color="#0891B2", width=2),
                fill="tozeroy",
                fillcolor="rgba(8, 145, 178, .13)",
                name="Volume acumulado",
                hovertemplate="Evento %{x}<br>Volume %{y} ações<extra></extra>",
            )
        )
    fig.update_layout(
        title="Volume acumulado",
        xaxis_title="Evento",
        yaxis_title="Ações",
        template="plotly_white",
        height=285,
        margin=dict(l=20, r=20, t=55, b=25),
        showlegend=False,
    )
    return fig


def depth_chart(simulation: Simulation) -> go.Figure:
    depth = depth_dataframe(simulation, levels=15)
    fig = go.Figure()
    if not depth.empty:
        for side, color, label in (
            ("buy", BID_COLOR, "Compras"),
            ("sell", ASK_COLOR, "Vendas"),
        ):
            subset = depth[depth["side"] == side].sort_values("price")
            if subset.empty:
                continue
            x_values = subset["quantity"] if side == "sell" else -subset["quantity"]
            fig.add_trace(
                go.Bar(
                    x=x_values,
                    y=subset["price"],
                    orientation="h",
                    name=label,
                    marker_color=color,
                    opacity=0.82,
                    customdata=subset[["quantity", "orders", "price"]],
                    hovertemplate=(
                        "%{customdata[0]} ações em %{customdata[1]} ordem(ns)"
                        "<br>Preço %{customdata[2]} ticks<extra></extra>"
                    ),
                )
            )
        fig.update_xaxes(
            title="Quantidade (compras à esquerda, vendas à direita)",
            tickformat="d",
        )
    fig.update_layout(
        title="Profundidade do livro",
        yaxis_title="Preço (ticks)",
        template="plotly_white",
        height=410,
        barmode="relative",
        margin=dict(l=20, r=20, t=55, b=25),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
    )
    return fig


def equity_chart(simulation: Simulation) -> go.Figure:
    equity = equity_history_dataframe(simulation)
    fig = go.Figure()
    if not equity.empty:
        palette = [
            "#2563EB",
            "#0D9488",
            "#EA580C",
            "#7C3AED",
            "#DB2777",
            "#4D7C0F",
            "#0891B2",
            "#9333EA",
            "#B45309",
            "#475569",
            "#DC2626",
            "#15803D",
            "#4338CA",
            "#A21CAF",
            "#0369A1",
        ]
        for index, agent in enumerate(simulation.agents):
            subset = equity[equity["agent_id"] == agent.agent_id]
            fig.add_trace(
                go.Scatter(
                    x=subset["event_index"],
                    y=subset["equity"],
                    mode="lines",
                    name=f"{agent.agent_id} · {agent.type_label}",
                    line=dict(color=palette[index % len(palette)], width=1.7),
                    opacity=0.82,
                    hovertemplate=(
                        f"{agent.agent_id} · {agent.type_label}<br>"
                        "Evento %{x}<br>Patrimônio %{y:,.0f}<extra></extra>"
                    ),
                )
            )
    fig.update_layout(
        title="Evolução do patrimônio dos agentes (mark-to-market)",
        xaxis_title="Evento",
        yaxis_title="Patrimônio (ticks)",
        template="plotly_white",
        height=430,
        margin=dict(l=20, r=20, t=55, b=25),
        legend=dict(orientation="h", yanchor="bottom", y=-0.28, x=0, font=dict(size=9)),
    )
    return fig


def participation_chart(participation: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    if not participation.empty:
        fig.add_trace(
            go.Bar(
                x=participation["agent_type_label"],
                y=participation["buy_volume"],
                name="Volume comprado",
                marker_color=BID_COLOR,
            )
        )
        fig.add_trace(
            go.Bar(
                x=participation["agent_type_label"],
                y=participation["sell_volume"],
                name="Volume vendido",
                marker_color=ASK_COLOR,
            )
        )
    fig.update_layout(
        title="Participação por tipo de agente",
        xaxis_title="Estratégia",
        yaxis_title="Ações negociadas",
        template="plotly_white",
        height=335,
        barmode="group",
        margin=dict(l=20, r=20, t=55, b=25),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
    )
    return fig


def orders_dataframe(simulation: Simulation) -> pd.DataFrame:
    rows = []
    for order in simulation.exchange.book.orders:
        row = order.to_dict()
        row["side_label"] = order.side.label_pt
        row["status_label"] = order.status.label_pt
        rows.append(row)
    if not rows:
        return pd.DataFrame(
            columns=[
                "order_id",
                "sequence",
                "agent_id",
                "side_label",
                "price",
                "quantity",
                "filled_quantity",
                "remaining_quantity",
                "status_label",
                "reason",
                "timestamp",
            ]
        )
    frame = pd.DataFrame(rows).sort_values("sequence", ascending=False)
    return frame[
        [
            "order_id",
            "sequence",
            "agent_id",
            "side_label",
            "price",
            "quantity",
            "filled_quantity",
            "remaining_quantity",
            "status_label",
            "reason",
            "timestamp",
        ]
    ]


# ---------------------------------------------------------------------------
# Sessão
# ---------------------------------------------------------------------------
storage = get_storage(str(DB_PATH))
if "simulation" not in st.session_state:
    create_simulation(DEFAULT_CONFIG)
simulation: Simulation = st.session_state.simulation
storage = get_storage(str(storage.db_path))

# ---------------------------------------------------------------------------
# Barra lateral: configuração
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("## 📈 Market Genesis")
    st.caption("Bolsa artificial · livro de ofertas · dados 100% simulados")
    st.divider()

    st.markdown("### Nova simulação")
    seed = st.number_input(
        "Semente aleatória",
        min_value=0,
        max_value=2_147_483_647,
        value=int(DEFAULT_CONFIG.seed),
        step=1,
        help="A mesma semente + a mesma configuração gera a mesma trajetória.",
    )
    col_a, col_b = st.columns(2)
    initial_price = col_a.number_input(
        "Preço inicial (ticks)",
        min_value=1,
        max_value=1_000_000,
        value=DEFAULT_CONFIG.initial_fundamental_price,
        step=1,
    )
    total_events = col_b.number_input(
        "Total de eventos",
        min_value=50,
        max_value=20_000,
        value=DEFAULT_CONFIG.total_events,
        step=50,
    )

    st.markdown("**Agentes**")
    count_a, count_b, count_c = st.columns(3)
    n_random = count_a.number_input(
        "Random", min_value=0, max_value=30, value=DEFAULT_CONFIG.num_random_traders, step=1
    )
    n_fund = count_b.number_input(
        "Fundam.", min_value=0, max_value=30, value=DEFAULT_CONFIG.num_fundamentalists, step=1
    )
    n_trend = count_c.number_input(
        "Trend", min_value=0, max_value=30, value=DEFAULT_CONFIG.num_trend_followers, step=1
    )
    extra_a, extra_b, extra_c = st.columns(3)
    n_zi = extra_a.number_input("ZI", min_value=0, max_value=100, value=0)
    n_noise = extra_b.number_input("Noise", min_value=0, max_value=100, value=0)
    n_makers = extra_c.number_input("Makers", min_value=0, max_value=100, value=0)
    engine = st.selectbox("Motor", ["python", "ocaml"])
    send_latency = st.number_input("Latência de envio", min_value=0, max_value=100, value=0)
    cancel_latency = st.number_input("Latência de cancelamento", min_value=0, max_value=100, value=0)
    total_agents = int(n_random + n_fund + n_trend + n_zi + n_noise + n_makers)
    if total_agents > 0:
        st.caption(
            f"{total_agents} agentes · "
            f"Random {n_random / total_agents:.0%} · "
            f"Fundamentalist {n_fund / total_agents:.0%} · "
            f"Trend {n_trend / total_agents:.0%}"
        )
    else:
        st.error("Adicione pelo menos um agente.")

    with st.expander("Parâmetros avançados"):
        col_cash, col_inv = st.columns(2)
        initial_cash = col_cash.number_input(
            "Caixa por agente",
            min_value=100,
            max_value=10_000_000,
            value=DEFAULT_CONFIG.initial_cash,
            step=1000,
        )
        initial_inventory = col_inv.number_input(
            "Estoque por agente",
            min_value=1,
            max_value=100_000,
            value=DEFAULT_CONFIG.initial_inventory,
            step=50,
        )
        volatility = st.number_input(
            "Volatilidade fundamental (ticks)",
            min_value=0.0,
            max_value=20.0,
            value=float(DEFAULT_CONFIG.fundamental_volatility),
            step=0.1,
        )
        mean_reversion = st.number_input(
            "Reversão à média",
            min_value=0.0,
            max_value=1.0,
            value=float(DEFAULT_CONFIG.fundamental_mean_reversion),
            step=0.01,
            format="%.2f",
        )
        st.markdown("**Limites do Random Trader**")
        random_col_a, random_col_b = st.columns(2)
        random_max_quantity = random_col_a.number_input(
            "Qtd. máx. por ordem",
            min_value=4,
            max_value=500,
            value=24,
            step=1,
        )
        random_max_open_orders = random_col_b.number_input(
            "Máx. ordens abertas",
            min_value=1,
            max_value=20,
            value=5,
            step=1,
        )

    if st.button("Criar nova simulação", type="primary", width="stretch", disabled=total_agents == 0):
        config = SimulationConfig(
            seed=int(seed),
            initial_fundamental_price=int(initial_price),
            total_events=int(total_events),
            initial_cash=int(initial_cash),
            initial_inventory=int(initial_inventory),
            num_random_traders=int(n_random),
            num_fundamentalists=int(n_fund),
            num_trend_followers=int(n_trend),
            num_zi_traders=int(n_zi),
            num_noise_traders=int(n_noise),
            num_market_makers=int(n_makers),
            engine=engine,
            send_latency=int(send_latency),
            cancel_latency=int(cancel_latency),
            fundamental_mean_reversion=float(mean_reversion),
            fundamental_volatility=float(volatility),
            agent_params={
                "random": {
                    "max_order_quantity": int(random_max_quantity),
                    "max_open_orders": int(random_max_open_orders),
                }
            },
        )
        simulation = create_simulation(config)
        st.session_state["_flash"] = "Nova sessão criada. Use os controles para iniciar."
        st.rerun()

    st.divider()
    st.markdown("### Controles")
    batch_size = st.slider(
        "Eventos por avanço",
        min_value=10,
        max_value=500,
        value=100,
        step=10,
        help="O botão principal executa um bloco. Pause entre blocos quando quiser.",
    )
    st.progress(simulation.progress)
    st.caption(
        f"{STATUS_ICONS.get(simulation.status, '○')} "
        f"{STATUS_LABELS.get(simulation.status, simulation.status)} · "
        f"{simulation.event_count}/{simulation.config.total_events} eventos"
    )

    is_finished = simulation.status == SimulationStatus.FINISHED
    if simulation.status == SimulationStatus.READY:
        primary_label = "▶ Iniciar e avançar"
    elif simulation.status == SimulationStatus.PAUSED:
        primary_label = "▶ Retomar e avançar"
    elif simulation.status == SimulationStatus.FINISHED:
        primary_label = "✓ Episódio concluído"
    else:
        primary_label = "⏩ Avançar bloco"

    if st.button(
        primary_label,
        type="primary",
        width="stretch",
        disabled=is_finished,
    ):
        try:
            if simulation.status == SimulationStatus.READY:
                simulation.start()
            elif simulation.status == SimulationStatus.PAUSED:
                simulation.resume()
            executed = simulation.run_events(int(batch_size))
            persist(simulation)
            st.session_state["_flash"] = f"{executed} evento(s) processado(s)."
            st.rerun()
        except Exception as exc:
            st.error(f"Falha ao avançar: {exc}")

    pause_col, restart_col = st.columns(2)
    if pause_col.button(
        "⏸ Pausar",
        width="stretch",
        disabled=simulation.status != SimulationStatus.RUNNING,
    ):
        simulation.pause()
        persist(simulation)
        st.session_state["_flash"] = "Simulação pausada. O livro foi preservado."
        st.rerun()
    if restart_col.button("↺ Reiniciar", width="stretch"):
        simulation.restart()
        persist(simulation)
        st.session_state["_flash"] = "Nova sessão com a mesma configuração e semente."
        st.rerun()

    if st.button(
        "Executar até o fim",
        width="stretch",
        disabled=is_finished,
    ):
        try:
            with st.spinner("Executando episódio..."):
                simulation.run_to_end()
            persist(simulation)
            st.session_state["_flash"] = "Episódio concluído."
            st.rerun()
        except Exception as exc:
            st.error(f"Falha ao executar: {exc}")

    st.caption(
        "Preços em ticks inteiros. Nenhum dado de mercado real é usado. "
        "Pausa e reinício preservam a reprodutibilidade por semente."
    )

# ---------------------------------------------------------------------------
# Cabeçalho e métricas
# ---------------------------------------------------------------------------
st.markdown(
    """
    <div class="mg-hero">
        <div class="mg-kicker">Limit Order Book · Simulação de agentes</div>
        <h1>Market Genesis</h1>
        <p>Uma bolsa artificial onde agentes com estratégias distintas negociam um único
        ativo. Preço-tempo, reservas de caixa e estoque, eventos discretos e resultados
        reproduzíveis — sem dinheiro real, corretoras ou alavancagem.</p>
    </div>
    """,
    unsafe_allow_html=True,
)
st.info(
    "⚠️ Ambiente educacional e sintético. Os preços, agentes, trades e resultados "
    "não representam dados financeiros reais nem recomendação de investimento.",
    icon="⚠️",
)
if flash_message := st.session_state.pop("_flash", None):
    st.toast(flash_message)

summary = simulation.session_summary
status_label = STATUS_LABELS.get(simulation.status, simulation.status)

metric_row_1 = st.columns(5)
metric_row_1[0].metric(
    "Eventos",
    f"{simulation.event_count:,}".replace(",", ".")
    + f" / {simulation.config.total_events:,}".replace(",", "."),
)
metric_row_1[1].metric("Status", f"{STATUS_ICONS.get(simulation.status, '○')} {status_label}")
metric_row_1[2].metric("Último preço", fmt_int(summary["last_price"]))
metric_row_1[3].metric("Valor fundamental", fmt_int(simulation.fundamental_price))
metric_row_1[4].metric("Volume total", fmt_int(simulation.total_volume))

metric_row_2 = st.columns(5)
metric_row_2[0].metric("Melhor bid", fmt_int(summary["best_bid"]))
metric_row_2[1].metric("Melhor ask", fmt_int(summary["best_ask"]))
metric_row_2[2].metric("Spread atual", fmt_int(summary["spread"]))
metric_row_2[3].metric("Trades executados", fmt_int(simulation.trade_count))
metric_row_2[4].metric("Ordens abertas", fmt_int(summary["active_orders"]))

trade_stats = trade_statistics(simulation)
if trade_stats["vwap"] is not None:
    st.caption(
        f"VWAP simulado: {fmt_float(trade_stats['vwap'])} ticks · "
        f"mín. {fmt_int(trade_stats['min_price'])} · máx. {fmt_int(trade_stats['max_price'])} · "
        f"desvio dos preços: {fmt_float(trade_stats['price_std'])}"
    )

if simulation.event_count == 0:
    st.caption("A sessão está pronta. Clique em **Iniciar e avançar** na barra lateral.")

# ---------------------------------------------------------------------------
# Abas
# ---------------------------------------------------------------------------
tab_market, tab_agents, tab_trades, tab_data, tab_research = st.tabs(
    ["📊 Mercado", "👥 Agentes", "🧾 Trades e ordens", "💾 Sessão e dados", "Experimentos"]
)

with tab_market:
    chart_col, depth_col = st.columns([1.55, 1.0])
    with chart_col:
        st.plotly_chart(apply_price_chart(simulation), width="stretch")
    with depth_col:
        st.plotly_chart(depth_chart(simulation), width="stretch")
    lower_a, lower_b = st.columns(2)
    with lower_a:
        st.plotly_chart(spread_chart(simulation), width="stretch")
    with lower_b:
        st.plotly_chart(volume_chart(simulation), width="stretch")

    market = market_history_dataframe(simulation)
    if not market.empty:
        last = market.iloc[-1]
        st.caption(
            f"Última atualização: evento {int(last['event_index'])} · "
            f"tempo simulado {int(last['time'])} · "
            f"mid {fmt_float(last['mid_price'])} · "
            f"mark {fmt_float(last['mark_price'])}"
        )

with tab_agents:
    participation = participation_dataframe(simulation)
    chart_col, table_col = st.columns([1.1, 1.0])
    with chart_col:
        st.plotly_chart(participation_chart(participation), width="stretch")
    with table_col:
        if participation.empty:
            st.info("Sem agentes.")
        else:
            display = participation.copy()
            display["share_of_flow"] = (display["share_of_flow"] * 100).round(1).astype(str) + "%"
            display = display.rename(
                columns={
                    "agent_type_label": "Estratégia",
                    "agents": "Agentes",
                    "trades": "Trades",
                    "buy_volume": "Volume comprado",
                    "sell_volume": "Volume vendido",
                    "flow_volume": "Fluxo total",
                    "share_of_flow": "Participação",
                }
            )
            st.dataframe(
                display[
                    ["Estratégia", "Agentes", "Trades", "Volume comprado", "Volume vendido", "Participação"]
                ],
                width="stretch",
                hide_index=True,
                height=300,
            )

    st.plotly_chart(equity_chart(simulation), width="stretch")

    agent_frame = agents_dataframe(simulation)
    display_agents = agent_frame.rename(
        columns={
            "agent_id": "Agente",
            "agent_type_label": "Estratégia",
            "cash": "Caixa",
            "reserved_cash": "Caixa reservado",
            "available_cash": "Caixa disponível",
            "inventory": "Estoque",
            "reserved_inventory": "Estoque reservado",
            "available_inventory": "Estoque disponível",
            "equity": "Patrimônio",
            "pnl": "P&L",
            "trade_count": "Trades",
            "volume_traded": "Volume",
        }
    )
    st.dataframe(
        display_agents[
            [
                "Agente",
                "Estratégia",
                "Caixa",
                "Caixa disponível",
                "Estoque",
                "Estoque disponível",
                "Patrimônio",
                "P&L",
                "Trades",
                "Volume",
            ]
        ],
        width="stretch",
        hide_index=True,
        column_config={
            "Patrimônio": st.column_config.NumberColumn(format="%.2f"),
            "P&L": st.column_config.NumberColumn(format="%.2f"),
        },
    )

    with st.expander("Parâmetros das estratégias"):
        for agent_type in AGENT_TYPE_LABELS:
            agent = next((a for a in simulation.agents if a.agent_type == agent_type), None)
            if agent is not None:
                st.markdown(f"**{agent.type_label}**")
                st.json(agent.params)

with tab_trades:
    trade_frame = trades_dataframe(simulation)
    st.markdown("### Histórico de trades")
    if trade_frame.empty:
        st.info("Ainda não há trades. Inicie a simulação na barra lateral.")
    else:
        recent = trade_frame.sort_values("trade_id", ascending=False).head(300).copy()
        recent = recent.rename(
            columns={
                "trade_id": "ID",
                "timestamp": "Evento",
                "price": "Preço",
                "quantity": "Qtd.",
                "notional": "Valor",
                "buyer_agent_id": "Comprador",
                "buyer_type": "Tipo comprador",
                "seller_agent_id": "Vendedor",
                "seller_type": "Tipo vendedor",
            }
        )
        st.dataframe(
            recent[
                [
                    "ID",
                    "Evento",
                    "Preço",
                    "Qtd.",
                    "Valor",
                    "Comprador",
                    "Tipo comprador",
                    "Vendedor",
                    "Tipo vendedor",
                ]
            ],
            width="stretch",
            hide_index=True,
            height=420,
        )

    download_a, download_b, download_c = st.columns(3)
    download_a.download_button(
        "⬇ Baixar trades (CSV)",
        data=trades_to_csv(simulation),
        file_name=f"market_genesis_trades_{simulation.session_id}.csv",
        mime="text/csv",
        width="stretch",
    )
    download_b.download_button(
        "⬇ Baixar resultados (CSV)",
        data=results_to_csv(simulation),
        file_name=f"market_genesis_resultados_{simulation.session_id}.csv",
        mime="text/csv",
        width="stretch",
    )
    download_c.download_button(
        "⬇ Baixar histórico de mercado (CSV)",
        data=market_history_to_csv(simulation),
        file_name=f"market_genesis_mercado_{simulation.session_id}.csv",
        mime="text/csv",
        width="stretch",
    )

    with st.expander(f"Ordens ({len(simulation.exchange.book.orders)})"):
        orders = orders_dataframe(simulation)
        if orders.empty:
            st.info("Nenhuma ordem enviada.")
        else:
            st.dataframe(
                orders.head(400),
                width="stretch",
                hide_index=True,
                height=330,
            )

    with st.expander(f"Rejeições registradas ({len(simulation.rejections)})"):
        if not simulation.rejections:
            st.info("Nenhuma rejeição registrada.")
        else:
            st.dataframe(
                pd.DataFrame(simulation.rejections).tail(300),
                width="stretch",
                hide_index=True,
            )

with tab_data:
    st.markdown("### Sessão atual")
    summary_cols = st.columns(4)
    summary_cols[0].metric("Sessão", simulation.session_id)
    summary_cols[1].metric("Semente", int(simulation.config.seed))
    summary_cols[2].metric("Agentes", len(simulation.agents))
    summary_cols[3].metric(
        "Conservação de caixa",
        "OK" if simulation.total_cash == simulation.initial_total_cash else "Divergente",
    )
    st.caption(
        f"Caixa total: {fmt_int(simulation.total_cash)} (inicial {fmt_int(simulation.initial_total_cash)}) · "
        f"Estoque total: {fmt_int(simulation.total_inventory)} (inicial {fmt_int(simulation.initial_total_inventory)}) · "
        f"Ordens ativas: {fmt_int(len(simulation.exchange.book.active_orders))} · "
        f"Rejeitadas: {fmt_int(len(simulation.rejections))}"
    )

    config_col, info_col = st.columns(2)
    with config_col:
        st.markdown("**Configuração reproduzível**")
        st.json(simulation.config.to_dict())
    with info_col:
        st.markdown("**Armazenamento**")
        st.code(str(storage.db_path), language=None)
        st.caption(
            "Cada avanço salva a sessão, todas as ordens e todos os trades no SQLite. "
            "Sessões antigas permanecem disponíveis no histórico abaixo."
        )
        st.download_button(
            "⬇ Baixar resultados completos (CSV)",
            data=results_to_csv(simulation),
            file_name=f"market_genesis_{simulation.session_id}.csv",
            mime="text/csv",
            width="stretch",
        )

    st.divider()
    st.markdown("### Sessões salvas no SQLite")
    try:
        sessions = storage.list_sessions(30)
    except Exception as exc:
        sessions = []
        st.warning(f"Falha ao consultar sessões: {exc}")
    if not sessions:
        st.info("Nenhuma sessão salva ainda.")
    else:
        sessions_frame = pd.DataFrame(sessions).rename(
            columns={
                "session_id": "Sessão",
                "created_at": "Criada em",
                "updated_at": "Atualizada em",
                "seed": "Semente",
                "status": "Status",
                "event_count": "Eventos",
                "total_events": "Total",
                "num_agents": "Agentes",
                "fundamental_price": "Fundamental",
                "last_price": "Último preço",
                "total_trades": "Trades",
                "total_volume": "Volume",
            }
        )
        st.dataframe(sessions_frame, width="stretch", hide_index=True)

    st.divider()
    st.markdown("### Como interpretar")
    st.markdown(
        """
        - **Bid** é a maior intenção de compra aberta; **ask**, a menor intenção de venda.
        - O **spread** é `ask - bid`; livros vazios ou de um só lado deixam o valor indisponível.
        - O **patrimônio** usa o preço de marcação (mid, último trade ou fundamental) e inclui
          caixa mais estoque. Reservas de ordens abertas não alteram o patrimônio.
        - **Conservação:** sem taxas, a soma de caixa e a soma de ações entre todos os
          agentes permanecem constantes; trades apenas transferem recursos.
        - Todos os preços estão em **ticks inteiros** de um ativo fictício.
        """
    )

with tab_research:
    experiment_panel()

st.caption(
    "Market Genesis · simulador educacional de livro de ofertas. "
    "Não é um sistema de negociação real e não deve ser usado para decisões financeiras."
)
