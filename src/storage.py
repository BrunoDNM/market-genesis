"""Persistência local em SQLite para sessões, ordens e operações."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .simulation import Simulation


DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "market_genesis.db"


SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    seed INTEGER NOT NULL,
    status TEXT NOT NULL,
    event_count INTEGER NOT NULL,
    total_events INTEGER NOT NULL,
    num_agents INTEGER NOT NULL,
    fundamental_anchor INTEGER NOT NULL,
    fundamental_price INTEGER NOT NULL,
    last_price INTEGER,
    best_bid INTEGER,
    best_ask INTEGER,
    total_trades INTEGER NOT NULL,
    total_volume INTEGER NOT NULL,
    initial_cash INTEGER NOT NULL,
    initial_inventory INTEGER NOT NULL,
    initial_total_cash INTEGER NOT NULL,
    initial_total_inventory INTEGER NOT NULL,
    config_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    session_id TEXT NOT NULL,
    order_id TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    agent_id TEXT NOT NULL,
    side TEXT NOT NULL,
    price INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    filled_quantity INTEGER NOT NULL,
    status TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    timestamp INTEGER NOT NULL,
    order_type TEXT NOT NULL DEFAULT 'limit',
    PRIMARY KEY (session_id, order_id),
    FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS trades (
    session_id TEXT NOT NULL,
    trade_id INTEGER NOT NULL,
    timestamp INTEGER NOT NULL,
    price INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    notional INTEGER NOT NULL,
    buy_order_id TEXT NOT NULL,
    sell_order_id TEXT NOT NULL,
    buyer_agent_id TEXT NOT NULL,
    seller_agent_id TEXT NOT NULL,
    maker_order_id TEXT NOT NULL,
    taker_order_id TEXT NOT NULL,
    PRIMARY KEY (session_id, trade_id),
    FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS agent_states (
    session_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    agent_type TEXT NOT NULL,
    cash INTEGER NOT NULL,
    reserved_cash INTEGER NOT NULL,
    inventory INTEGER NOT NULL,
    reserved_inventory INTEGER NOT NULL,
    initial_cash INTEGER NOT NULL,
    initial_inventory INTEGER NOT NULL,
    equity REAL NOT NULL,
    trade_count INTEGER NOT NULL,
    volume_traded INTEGER NOT NULL,
    params_json TEXT NOT NULL,
    PRIMARY KEY (session_id, agent_id),
    FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_orders_session ON orders(session_id, sequence);
CREATE INDEX IF NOT EXISTS idx_trades_session ON trades(session_id, trade_id);
CREATE INDEX IF NOT EXISTS idx_sessions_created ON sessions(created_at);
"""


class Storage:
    def __init__(self, db_path: str | Path | None = None) -> None:
        configured = db_path or os.environ.get("MARKET_GENESIS_DB")
        self.db_path = Path(configured).expanduser() if configured else DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _init_db(self) -> None:
        with self._connect() as connection:
            connection.executescript(SCHEMA)
            columns = {r[1] for r in connection.execute("PRAGMA table_info(orders)")}
            if "order_type" not in columns:
                connection.execute("ALTER TABLE orders ADD COLUMN order_type TEXT NOT NULL DEFAULT 'limit'")
            connection.commit()

    def sync_simulation(self, simulation: "Simulation") -> None:
        """Salva/atualiza a sessão, todas as ordens e todos os trades."""
        now = datetime.now(timezone.utc).isoformat()
        summary = simulation.session_summary
        config_json = json.dumps(simulation.config.to_dict(), ensure_ascii=False, sort_keys=True)
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO sessions (
                    session_id, created_at, updated_at, seed, status, event_count,
                    total_events, num_agents, fundamental_anchor, fundamental_price,
                    last_price, best_bid, best_ask, total_trades, total_volume,
                    initial_cash, initial_inventory, initial_total_cash,
                    initial_total_inventory, config_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    updated_at=excluded.updated_at,
                    status=excluded.status,
                    event_count=excluded.event_count,
                    fundamental_price=excluded.fundamental_price,
                    last_price=excluded.last_price,
                    best_bid=excluded.best_bid,
                    best_ask=excluded.best_ask,
                    total_trades=excluded.total_trades,
                    total_volume=excluded.total_volume
                """,
                (
                    simulation.session_id,
                    simulation.created_at,
                    now,
                    summary["seed"],
                    summary["status"],
                    summary["event_count"],
                    summary["total_events"],
                    summary["agents"],
                    summary["fundamental_anchor"],
                    summary["fundamental_price"],
                    summary["last_price"],
                    summary["best_bid"],
                    summary["best_ask"],
                    summary["trade_count"],
                    summary["total_volume"],
                    simulation.config.initial_cash,
                    simulation.config.initial_inventory,
                    summary["initial_total_cash"],
                    summary["initial_total_inventory"],
                    config_json,
                ),
            )

            orders = [
                (
                    simulation.session_id,
                    order.order_id,
                    order.sequence,
                    order.agent_id,
                    order.side.value,
                    order.price,
                    order.quantity,
                    order.filled_quantity,
                    order.status.value,
                    order.reason,
                    order.timestamp,
                    order.order_type,
                )
                for order in simulation.exchange.book.orders
            ]
            if orders:
                connection.executemany(
                    """
                    INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(session_id, order_id) DO UPDATE SET
                        filled_quantity=excluded.filled_quantity,
                        status=excluded.status,
                        reason=excluded.reason
                    """,
                    orders,
                )

            trades = [
                (
                    simulation.session_id,
                    trade.trade_id,
                    trade.timestamp,
                    trade.price,
                    trade.quantity,
                    trade.notional,
                    trade.buy_order_id,
                    trade.sell_order_id,
                    trade.buyer_agent_id,
                    trade.seller_agent_id,
                    trade.maker_order_id,
                    trade.taker_order_id,
                )
                for trade in simulation.trades
            ]
            if trades:
                connection.executemany(
                    """
                    INSERT INTO trades VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(session_id, trade_id) DO NOTHING
                    """,
                    trades,
                )

            mark = simulation.mark_price
            agent_rows = [
                (
                    simulation.session_id,
                    agent.agent_id,
                    agent.agent_type,
                    agent.cash,
                    agent.reserved_cash,
                    agent.inventory,
                    agent.reserved_inventory,
                    agent.initial_cash,
                    agent.initial_inventory,
                    agent.equity(mark),
                    agent.trade_count,
                    agent.volume_traded,
                    json.dumps(agent.params, ensure_ascii=False, sort_keys=True),
                )
                for agent in simulation.agents
            ]
            connection.executemany(
                """
                INSERT INTO agent_states VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id, agent_id) DO UPDATE SET
                    cash=excluded.cash,
                    reserved_cash=excluded.reserved_cash,
                    inventory=excluded.inventory,
                    reserved_inventory=excluded.reserved_inventory,
                    equity=excluded.equity,
                    trade_count=excluded.trade_count,
                    volume_traded=excluded.volume_traded
                """,
                agent_rows,
            )
            connection.commit()

    def list_sessions(self, limit: int = 20) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT session_id, created_at, updated_at, seed, status, event_count,
                       total_events, num_agents, fundamental_price, last_price,
                       total_trades, total_volume
                FROM sessions
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (max(1, int(limit)),),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_session(self, session_id: str) -> dict | None:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        return dict(row) if row else None

    def get_trades(self, session_id: str) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM trades WHERE session_id = ?
                ORDER BY trade_id
                """,
                (session_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_orders(self, session_id: str) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM orders WHERE session_id = ?
                ORDER BY sequence
                """,
                (session_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def delete_session(self, session_id: str) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
            connection.commit()
