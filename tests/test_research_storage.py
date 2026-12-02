import hashlib
import os

import pandas as pd
import pytest

from src.experiments import aggregate_runs, scenarios
from src.research_metrics import summarize
from src.research_storage import ResearchStore, canonical, export_parquet
from src.simulation import Simulation, SimulationConfig


def test_legacy_sqlite_migration_keeps_market_order_type(tmp_path):
    import sqlite3
    from src.storage import SCHEMA, Storage

    path = tmp_path / "legacy.db"
    with sqlite3.connect(path) as connection:
        connection.executescript(SCHEMA.replace("    order_type TEXT NOT NULL DEFAULT 'limit',\n", ""))
    storage = Storage(path)
    sim = Simulation(SimulationConfig())
    seller, buyer = sim.agents[:2]
    sim.exchange.place_order(seller.agent_id, "sell", 100, 3)
    sim.exchange.place_market_order(buyer.agent_id, "buy", 5)
    storage.sync_simulation(sim)
    assert [o["order_type"] for o in storage.get_orders(sim.session_id)] == ["limit", "market"]


@pytest.fixture(params=["sqlite", "mysql"])
def store(request, tmp_path):
    if request.param == "mysql" and os.getenv("MARKET_GENESIS_MYSQL_TEST") != "1":
        pytest.skip("Set MARKET_GENESIS_MYSQL_TEST=1 with a disposable MySQL database")
    instance = ResearchStore(request.param, tmp_path / "research.db")
    yield instance
    instance.close()


@pytest.mark.parametrize("engine", ["python", "ocaml"])
def test_run_idempotence_parquet_and_transaction_rollback(store, tmp_path, monkeypatch, engine):
    sim = Simulation(SimulationConfig(total_events=100, seed=8, engine=engine))
    sim.run_to_end()
    summary = summarize(sim)
    artifacts = export_parquet(sim, tmp_path / "artifacts")
    manifest = {"protocol": "test", "config": sim.config.to_dict()}
    experiment_id = hashlib.sha256(canonical(manifest).encode()).hexdigest()
    run_id = experiment_id
    for _ in range(2):
        store.save_run(experiment_id, manifest, run_id, "test", sim, summary, artifacts, "test-fingerprint")
    assert len(store.list_runs(experiment_id)) == 1
    assert store.list_runs(experiment_id)[0] == pytest.approx(
        {"scenario": "test", "seed": 8, **summary}, rel=1e-15, abs=0
    )
    assert len(pd.read_parquet(artifacts["trades"])) == len(sim.trades)
    assert pd.read_parquet(artifacts["trades"])["notional"].sum() == sum(t.notional for t in sim.trades)
    store.save_aggregates(experiment_id, [{"mean": 1}], [])
    original_insert = store._insert

    def fail(cursor, table, values):
        if table == "research_runs":
            raise RuntimeError("injected failure after DELETE")
        original_insert(cursor, table, values)

    monkeypatch.setattr(store, "_insert", fail)
    with pytest.raises(RuntimeError, match="injected"):
        store.save_run(experiment_id, manifest, run_id, "test", sim, summary, artifacts, "test-fingerprint")
    assert len(store.list_runs(experiment_id)) == 1
    assert store.list_runs(experiment_id)[0] == pytest.approx(
        {"scenario": "test", "seed": 8, **summary}, rel=1e-15, abs=0
    )
    with pytest.raises(ValueError, match="collision"):
        store.save_run(
            experiment_id, manifest, run_id, "test", sim, summary, artifacts, "different-fingerprint"
        )


def test_protocol_controls_population_capital_horizon_and_one_factor():
    configs = scenarios(100, "python")
    assert all(c.num_agents == 20 and c.max_time == 100 for c in configs.values())
    assert len({c.initial_cash for c in configs.values()}) == 1
    assert len({c.initial_inventory for c in configs.values()}) == 1
    a, b = configs["fundamental_control"].to_dict(), configs["negative_shock"].to_dict()
    assert {key for key in a if a[key] != b[key]} == {"shocks"}
    a, b = configs["makers_04"].to_dict(), configs["latency_03"].to_dict()
    assert {key for key in a if a[key] != b[key]} == {"send_latency", "cancel_latency"}


def test_effects_pair_seeds_even_when_rows_are_reordered():
    frame = pd.DataFrame(
        [
            {
                "scenario": s,
                "seed": i,
                "volatility": i + offset,
                "mean_spread": i + offset,
                "mean_depth": i + offset,
                "two_sided_fraction": 0.5,
                "volume": 10,
            }
            for s, offset in [("zi_only", 0), ("trend_02", 2)]
            for i in [3, 1, 2]
        ]
    ).sample(frac=1, random_state=2)
    _, effects = aggregate_runs(frame)
    selected = next(e for e in effects if e["treatment"] == "trend_02" and e["metric"] == "volatility")
    assert selected["mean"] == selected["ci_low"] == selected["ci_high"] == 2
    assert selected["n"] == 3
