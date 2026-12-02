"""Testes de persistência SQLite, métricas e exportações CSV."""

from src.metrics import (
    agents_dataframe,
    depth_dataframe,
    equity_history_dataframe,
    market_history_to_csv,
    participation_dataframe,
    results_to_csv,
    trades_dataframe,
    trades_to_csv,
)
from src.simulation import Simulation, SimulationConfig
from src.storage import Storage


def run_simulation() -> Simulation:
    simulation = Simulation(SimulationConfig(seed=2025, total_events=160))
    simulation.run_to_end()
    return simulation


def test_sqlite_persists_session_orders_and_trades(tmp_path) -> None:
    simulation = run_simulation()
    storage = Storage(tmp_path / "test.db")
    storage.sync_simulation(simulation)

    sessions = storage.list_sessions()
    assert len(sessions) == 1
    session = storage.get_session(simulation.session_id)
    assert session is not None
    assert session["seed"] == 2025
    assert session["event_count"] == 160
    assert session["total_trades"] == simulation.trade_count
    assert session["total_volume"] == simulation.total_volume
    assert session["status"] == "finished"

    trades = storage.get_trades(simulation.session_id)
    orders = storage.get_orders(simulation.session_id)
    assert len(trades) == simulation.trade_count
    assert len(orders) == len(simulation.exchange.book.orders)
    assert all(row["quantity"] > 0 for row in trades)
    assert all(row["buyer_agent_id"] != row["seller_agent_id"] for row in trades)

    storage.sync_simulation(simulation)
    assert len(storage.get_trades(simulation.session_id)) == simulation.trade_count


def test_metrics_and_csv_exports_have_expected_shapes() -> None:
    simulation = run_simulation()
    trades = trades_dataframe(simulation)
    agents = agents_dataframe(simulation)
    equity = equity_history_dataframe(simulation)
    participation = participation_dataframe(simulation)
    depth = depth_dataframe(simulation)

    assert len(trades) == simulation.trade_count
    assert len(agents) == len(simulation.agents)
    assert len(equity) == (simulation.event_count + 1) * len(simulation.agents)
    assert set(participation["agent_type"]) == {"random", "fundamentalist", "trend"}
    assert not depth.empty
    assert (depth["quantity"] > 0).all()

    trades_csv = trades_to_csv(simulation)
    results_csv = results_to_csv(simulation)
    market_csv = market_history_to_csv(simulation)
    assert trades_csv.startswith("trade_id,timestamp,price,quantity,notional,buyer_agent_id")
    assert "agent_id" in results_csv
    assert "event_index" in market_csv
    assert len(trades_csv.splitlines()) == simulation.trade_count + 1
    assert len(results_csv.splitlines()) == len(simulation.agents) + 1
