"""DataFrames, agregações e exportações do Market Genesis."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from .agents import AGENT_TYPE_LABELS

if TYPE_CHECKING:
    from .simulation import Simulation


TRADE_COLUMNS = [
    "trade_id",
    "timestamp",
    "price",
    "quantity",
    "notional",
    "buyer_agent_id",
    "buyer_type",
    "seller_agent_id",
    "seller_type",
    "buy_order_id",
    "sell_order_id",
    "maker_order_id",
    "taker_order_id",
]


def trades_dataframe(simulation: "Simulation") -> pd.DataFrame:
    agent_types = {agent.agent_id: agent.agent_type for agent in simulation.agents}
    rows = []
    for trade in simulation.trades:
        row = trade.to_dict()
        row["buyer_type"] = AGENT_TYPE_LABELS.get(agent_types.get(trade.buyer_agent_id, ""), "Desconhecido")
        row["seller_type"] = AGENT_TYPE_LABELS.get(agent_types.get(trade.seller_agent_id, ""), "Desconhecido")
        rows.append(row)
    if not rows:
        return pd.DataFrame(columns=TRADE_COLUMNS)
    return pd.DataFrame(rows)[TRADE_COLUMNS]


def market_history_dataframe(simulation: "Simulation") -> pd.DataFrame:
    columns = [
        "event_index",
        "time",
        "fundamental_price",
        "best_bid",
        "best_ask",
        "spread",
        "mid_price",
        "last_price",
        "mark_price",
        "volume",
        "trade_count",
        "bid_depth",
        "ask_depth",
        "imbalance",
    ]
    if not simulation.market_history:
        return pd.DataFrame(columns=columns)
    return pd.DataFrame(simulation.market_history)[columns]


def equity_history_dataframe(simulation: "Simulation") -> pd.DataFrame:
    columns = [
        "event_index",
        "time",
        "agent_id",
        "agent_type",
        "cash",
        "inventory",
        "equity",
        "mark_price",
        "equity_x2",
        "insolvent",
        "inactive_capital",
    ]
    if not simulation.equity_history:
        return pd.DataFrame(columns=columns)
    frame = pd.DataFrame(simulation.equity_history)[columns]
    frame["agent_type_label"] = frame["agent_type"].map(AGENT_TYPE_LABELS)
    return frame


def agents_dataframe(simulation: "Simulation") -> pd.DataFrame:
    mark = simulation.mark_price
    initial_mark = float(simulation.config.initial_fundamental_price)
    rows = []
    for agent in simulation.agents:
        row = agent.to_dict(mark)
        row["equity"] = float(row["equity"])
        row["agent_type_label"] = agent.type_label
        row["initial_equity"] = agent.initial_cash + agent.initial_inventory * initial_mark
        row["pnl"] = row["equity"] - row["initial_equity"]
        row["mark_price"] = mark
        rows.append(row)
    frame = pd.DataFrame(rows)
    return frame[
        [
            "agent_id",
            "agent_type_label",
            "agent_type",
            "cash",
            "reserved_cash",
            "available_cash",
            "inventory",
            "reserved_inventory",
            "available_inventory",
            "equity",
            "pnl",
            "trade_count",
            "volume_traded",
            "mark_price",
        ]
    ]


def depth_dataframe(simulation: "Simulation", levels: int = 12) -> pd.DataFrame:
    rows = simulation.exchange.book.depth(levels)
    if not rows:
        return pd.DataFrame(columns=["side", "side_label", "price", "quantity", "orders"])
    frame = pd.DataFrame(rows)
    frame["side_label"] = frame["side"].map({"buy": "Compra", "sell": "Venda"})
    return frame[["side", "side_label", "price", "quantity", "orders"]]


def participation_dataframe(simulation: "Simulation") -> pd.DataFrame:
    types_present = {agent.agent_type for agent in simulation.agents}
    if not types_present:
        return pd.DataFrame(
            columns=[
                "agent_type",
                "agent_type_label",
                "agents",
                "trades",
                "buy_volume",
                "sell_volume",
                "flow_volume",
                "share_of_flow",
            ]
        )

    type_by_agent = {agent.agent_id: agent.agent_type for agent in simulation.agents}
    records = {
        agent_type: {
            "agent_type": agent_type,
            "agent_type_label": AGENT_TYPE_LABELS.get(agent_type, agent_type),
            "agents": sum(1 for agent in simulation.agents if agent.agent_type == agent_type),
            "trade_ids": set(),
            "buy_volume": 0,
            "sell_volume": 0,
        }
        for agent_type in types_present
    }
    for trade in simulation.trades:
        buyer_type = type_by_agent.get(trade.buyer_agent_id)
        seller_type = type_by_agent.get(trade.seller_agent_id)
        if buyer_type in records:
            records[buyer_type]["trade_ids"].add(trade.trade_id)
            records[buyer_type]["buy_volume"] += trade.quantity
        if seller_type in records:
            records[seller_type]["trade_ids"].add(trade.trade_id)
            records[seller_type]["sell_volume"] += trade.quantity

    rows = []
    for record in records.values():
        buy_volume = int(record["buy_volume"])
        sell_volume = int(record["sell_volume"])
        rows.append(
            {
                "agent_type": record["agent_type"],
                "agent_type_label": record["agent_type_label"],
                "agents": int(record["agents"]),
                "trades": len(record["trade_ids"]),
                "buy_volume": buy_volume,
                "sell_volume": sell_volume,
                "flow_volume": buy_volume + sell_volume,
            }
        )
    frame = pd.DataFrame(rows)
    total_flow = float(frame["flow_volume"].sum())
    frame["share_of_flow"] = frame["flow_volume"] / total_flow if total_flow > 0 else 0.0
    order = {agent_type: index for index, agent_type in enumerate(AGENT_TYPE_LABELS)}
    frame["_order"] = frame["agent_type"].map(order).fillna(99)
    frame = frame.sort_values(["_order", "agent_type_label"]).drop(columns="_order")
    return frame.reset_index(drop=True)


def volume_history_dataframe(simulation: "Simulation") -> pd.DataFrame:
    market = market_history_dataframe(simulation)
    if market.empty:
        return pd.DataFrame(columns=["event_index", "time", "interval_volume", "cumulative_volume"])
    market = market.copy()
    market["interval_volume"] = market["volume"].diff().fillna(market["volume"])
    market["cumulative_volume"] = market["volume"]
    return market[["event_index", "time", "interval_volume", "cumulative_volume"]]


def session_metrics(simulation: "Simulation") -> dict:
    summary = simulation.session_summary
    summary["progress"] = simulation.progress
    summary["mark_price"] = simulation.mark_price
    return summary


def trade_statistics(simulation: "Simulation") -> dict:
    """Estatísticas descritivas dos preços executados.

    NumPy é usado para VWAP e dispersão; não há inferência sobre o futuro nem
    qualquer relação com preços de mercado reais.
    """
    if not simulation.trades:
        return {
            "vwap": None,
            "min_price": None,
            "max_price": None,
            "price_std": None,
        }
    prices = np.asarray([trade.price for trade in simulation.trades], dtype=float)
    quantities = np.asarray([trade.quantity for trade in simulation.trades], dtype=float)
    return {
        "vwap": float(np.average(prices, weights=quantities)),
        "min_price": int(np.min(prices)),
        "max_price": int(np.max(prices)),
        "price_std": float(np.std(prices)),
    }


def trades_to_csv(simulation: "Simulation") -> str:
    return trades_dataframe(simulation).to_csv(index=False)


def market_history_to_csv(simulation: "Simulation") -> str:
    return market_history_dataframe(simulation).to_csv(index=False)


def results_to_csv(simulation: "Simulation") -> str:
    agents = agents_dataframe(simulation)
    summary = simulation.session_summary
    metadata = {
        "session_id": summary["session_id"],
        "created_at": summary["created_at"],
        "seed": summary["seed"],
        "status": summary["status"],
        "event_count": summary["event_count"],
        "total_events": summary["total_events"],
        "fundamental_anchor": summary["fundamental_anchor"],
        "fundamental_price": summary["fundamental_price"],
        "last_price": summary["last_price"],
        "session_trade_count": summary["trade_count"],
        "session_total_volume": summary["total_volume"],
        "initial_total_cash": summary["initial_total_cash"],
        "total_cash": summary["total_cash"],
        "initial_total_inventory": summary["initial_total_inventory"],
        "total_inventory": summary["total_inventory"],
    }
    for column, value in reversed(list(metadata.items())):
        agents.insert(0, column, value)
    return agents.to_csv(index=False)
