"""Transactional research persistence in MySQL or isolated SQLite, plus Parquet artifacts."""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

import pandas as pd


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


class ResearchStore:
    def __init__(self, backend="sqlite", path="data/research.db"):
        if backend == "mysql":
            import pymysql

            self.connection = pymysql.connect(
                host=os.getenv("MG_MYSQL_HOST", "127.0.0.1"),
                port=int(os.getenv("MG_MYSQL_PORT", "3306")),
                user=os.getenv("MG_MYSQL_USER", "market_genesis"),
                password=os.getenv("MG_MYSQL_PASSWORD", ""),
                database=os.getenv("MG_MYSQL_DATABASE", "market_genesis"),
                unix_socket=os.getenv("MG_MYSQL_SOCKET"),
                charset="utf8mb4",
                autocommit=False,
            )
            self.placeholder = "%s"
        elif backend == "sqlite":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            self.connection = sqlite3.connect(path)
            self.connection.execute("PRAGMA foreign_keys=ON")
            self.placeholder = "?"
        else:
            raise ValueError("backend must be mysql or sqlite")
        self.backend = backend
        schema = Path(__file__).resolve().parents[1] / "sql" / "research.sql"
        with self.connection.cursor() if backend == "mysql" else self.connection as cur:
            for statement in schema.read_text().split(";"):
                if statement.strip():
                    cur.execute(statement)
        self.connection.commit()

    def _insert(self, cursor, table, values):
        cursor.execute(f"INSERT INTO {table} VALUES ({','.join([self.placeholder] * len(values))})", values)

    def save_run(
        self, experiment_id, manifest, run_id, scenario, simulation, summary, artifacts, fingerprint
    ):
        cursor = self.connection.cursor()
        p = self.placeholder
        try:
            cursor.execute(
                f"SELECT manifest_json FROM research_experiments WHERE experiment_id={p}", (experiment_id,)
            )
            row = cursor.fetchone()
            if row is None:
                self._insert(cursor, "research_experiments", (experiment_id, canonical(manifest)))
            elif canonical(json.loads(row[0])) != canonical(manifest):
                raise ValueError("experiment_id collision")
            cursor.execute(f"SELECT fingerprint FROM research_runs WHERE run_id={p}", (run_id,))
            existing = cursor.fetchone()
            if existing and existing[0] != fingerprint:
                raise ValueError("non-deterministic run collision")
            # Atomic replacement of the same deterministic run, including its dependent records.
            cursor.execute(f"DELETE FROM research_trades WHERE run_id={p}", (run_id,))
            cursor.execute(f"DELETE FROM research_runs WHERE run_id={p}", (run_id,))
            self._insert(
                cursor,
                "research_runs",
                (
                    run_id,
                    experiment_id,
                    scenario,
                    int(simulation.config.seed),
                    simulation.config.engine,
                    canonical(simulation.config.to_dict()),
                    canonical(summary),
                    canonical(artifacts),
                    fingerprint,
                ),
            )
            cursor.executemany(
                f"INSERT INTO research_trades VALUES ({','.join([p] * 8)})",
                [
                    (
                        run_id,
                        t.trade_id,
                        t.timestamp,
                        t.price,
                        t.quantity,
                        t.notional,
                        t.buyer_agent_id,
                        t.seller_agent_id,
                    )
                    for t in simulation.trades
                ],
            )
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        finally:
            cursor.close()

    def save_aggregates(self, experiment_id, aggregates, effects):
        cursor = self.connection.cursor()
        p = self.placeholder
        try:
            cursor.execute(f"DELETE FROM research_aggregates WHERE experiment_id={p}", (experiment_id,))
            self._insert(
                cursor, "research_aggregates", (experiment_id, canonical(aggregates), canonical(effects))
            )
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        finally:
            cursor.close()

    def list_runs(self, experiment_id):
        cur = self.connection.cursor()
        try:
            cur.execute(
                f"SELECT scenario, seed, summary_json FROM research_runs WHERE experiment_id={self.placeholder} ORDER BY scenario, seed",
                (experiment_id,),
            )
            return [{"scenario": row[0], "seed": row[1], **json.loads(row[2])} for row in cur.fetchall()]
        finally:
            cur.close()

    def close(self):
        self.connection.close()


def export_parquet(simulation, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    frames = {
        "market": simulation.market_history,
        "equity": simulation.equity_history,
        "events": simulation.exchange.book.events,
        "orders": [o.to_dict() for o in simulation.exchange.book.orders],
        "trades": [t.to_dict() for t in simulation.trades],
        "executions": simulation.exchange.execution_records,
        "rejections": simulation.rejections,
    }
    artifacts = {}
    for name, rows in frames.items():
        path = directory / f"{name}.parquet"
        pd.DataFrame(rows).to_parquet(path, index=False, compression="zstd")
        artifacts[name] = str(path.resolve())
    return artifacts
