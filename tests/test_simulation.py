"""Testes de reprodutibilidade, integridade e conservação do motor."""

import pytest

from src.metrics import agents_dataframe, participation_dataframe, trades_dataframe
from src.simulation import (
    Simulation,
    SimulationConfig,
    SimulationStateError,
    SimulationStatus,
)


def config(total_events: int = 300, seed: int = 123) -> SimulationConfig:
    return SimulationConfig(seed=seed, total_events=total_events)


def state_signature(simulation: Simulation) -> dict:
    return {
        "event_count": simulation.event_count,
        "fundamental": simulation.fundamental_price,
        "trades": [trade.to_dict() for trade in simulation.trades],
        "agents": [
            (
                agent.agent_id,
                agent.cash,
                agent.inventory,
                agent.reserved_cash,
                agent.reserved_inventory,
                agent.trade_count,
            )
            for agent in simulation.agents
        ],
        "orders": [order.to_dict() for order in simulation.exchange.book.orders],
        "active_orders": [order.order_id for order in simulation.exchange.book.active_orders],
        "market_history": simulation.market_history,
    }


def test_default_configuration_produces_observable_trading() -> None:
    simulation = Simulation(config(total_events=300, seed=42))
    simulation.run_to_end()

    assert simulation.status == SimulationStatus.FINISHED
    assert simulation.event_count == 300
    assert simulation.trade_count > 50
    assert simulation.total_volume > 0
    assert len(trades_dataframe(simulation)) == simulation.trade_count
    participation = participation_dataframe(simulation)
    assert set(participation["agent_type"]) == {"random", "fundamentalist", "trend"}
    assert (participation["flow_volume"] > 0).all()


def test_fixed_seed_is_reproducible_across_chunked_execution() -> None:
    first = Simulation(config(total_events=220, seed=777))
    second = Simulation(config(total_events=220, seed=777))

    first.run_to_end()
    second.start()
    second.run_events(37)
    second.run_events(83)
    second.run_events(100)

    assert first.event_count == second.event_count == 220
    assert first.status == second.status == SimulationStatus.FINISHED
    assert state_signature(first) == state_signature(second)


def test_different_seeds_produce_different_paths() -> None:
    first = Simulation(config(total_events=120, seed=10))
    second = Simulation(config(total_events=120, seed=11))
    first.run_to_end()
    second.run_to_end()
    assert state_signature(first)["trades"] != state_signature(second)["trades"]


def test_pause_resume_and_restart() -> None:
    simulation = Simulation(config(total_events=120, seed=2024))
    assert simulation.status == SimulationStatus.READY
    assert not simulation.pause()

    simulation.start()
    simulation.run_events(20)
    assert simulation.status == SimulationStatus.RUNNING
    assert simulation.pause()
    assert simulation.status == SimulationStatus.PAUSED
    with pytest.raises(SimulationStateError):
        simulation.run_events(1)

    assert simulation.resume()
    simulation.run_events(10)
    assert simulation.event_count == 30

    simulation.restart()
    assert simulation.status == SimulationStatus.READY
    assert simulation.event_count == 0
    assert simulation.trade_count == 0
    assert all(agent.trade_count == 0 for agent in simulation.agents)

    fresh = Simulation(config(total_events=120, seed=2024))
    simulation.start()
    fresh.start()
    simulation.run_events(40)
    fresh.run_events(40)
    assert state_signature(simulation)["trades"] == state_signature(fresh)["trades"]


def test_trade_history_integrity_and_no_negative_quantities() -> None:
    simulation = Simulation(config(total_events=320, seed=99))
    simulation.run_to_end()

    orders = {order.order_id: order for order in simulation.exchange.book.orders}
    trade_ids = [trade.trade_id for trade in simulation.trades]
    assert len(trade_ids) == len(set(trade_ids))
    assert all(trade.quantity > 0 for trade in simulation.trades)
    assert all(trade.price > 0 for trade in simulation.trades)
    assert all(trade.notional == trade.price * trade.quantity for trade in simulation.trades)
    assert all(trade.buyer_agent_id != trade.seller_agent_id for trade in simulation.trades)

    buy_fills: dict[str, int] = {}
    sell_fills: dict[str, int] = {}
    for trade in simulation.trades:
        buy_order = orders[trade.buy_order_id]
        sell_order = orders[trade.sell_order_id]
        assert buy_order.side.value == "buy"
        assert sell_order.side.value == "sell"
        assert buy_order.agent_id == trade.buyer_agent_id
        assert sell_order.agent_id == trade.seller_agent_id
        assert trade.price <= buy_order.price
        assert trade.price >= sell_order.price
        assert trade.quantity <= buy_order.quantity
        assert trade.quantity <= sell_order.quantity
        buy_fills[trade.buy_order_id] = buy_fills.get(trade.buy_order_id, 0) + trade.quantity
        sell_fills[trade.sell_order_id] = sell_fills.get(trade.sell_order_id, 0) + trade.quantity

    for order_id, filled in buy_fills.items():
        assert orders[order_id].filled_quantity == filled
    for order_id, filled in sell_fills.items():
        assert orders[order_id].filled_quantity == filled

    expected_history: dict[str, list[dict]] = {agent.agent_id: [] for agent in simulation.agents}
    for trade in simulation.trades:
        expected_history[trade.buyer_agent_id].append(
            {"trade_id": trade.trade_id, "side": "buy", "quantity": trade.quantity}
        )
        expected_history[trade.seller_agent_id].append(
            {"trade_id": trade.trade_id, "side": "sell", "quantity": trade.quantity}
        )
    for agent in simulation.agents:
        actual = [
            {"trade_id": item["trade_id"], "side": item["side"], "quantity": item["quantity"]}
            for item in agent.trade_history
        ]
        assert actual == expected_history[agent.agent_id]
        assert all(item["cash_after"] >= 0 for item in agent.trade_history)
        assert all(item["inventory_after"] >= 0 for item in agent.trade_history)
    simulation.exchange.check_global_invariants()


def test_conservation_of_cash_and_assets_without_fees() -> None:
    simulation = Simulation(config(total_events=400, seed=555))
    initial_cash = simulation.total_cash
    initial_inventory = simulation.total_inventory
    simulation.run_to_end()

    assert simulation.total_cash == initial_cash == simulation.initial_total_cash
    assert simulation.total_inventory == initial_inventory == simulation.initial_total_inventory
    assert all(agent.cash >= 0 for agent in simulation.agents)
    assert all(agent.inventory >= 0 for agent in simulation.agents)
    assert all(agent.reserved_cash >= 0 for agent in simulation.agents)
    assert all(agent.reserved_inventory >= 0 for agent in simulation.agents)
    assert simulation.exchange.total_reserved_cash() > 0  # ordens ainda abertas
    simulation.exchange.check_global_invariants()

    frame = agents_dataframe(simulation)
    assert len(frame) == len(simulation.agents)
    assert (frame["cash"] >= 0).all()
    assert (frame["inventory"] >= 0).all()


def test_agent_parameters_are_applied_from_configuration() -> None:
    simulation = Simulation(
        SimulationConfig(
            seed=12,
            total_events=80,
            num_fundamentalists=0,
            num_trend_followers=0,
            agent_params={
                "random": {
                    "max_order_quantity": 7,
                    "max_open_orders": 2,
                }
            },
        )
    )
    random_agents = [agent for agent in simulation.agents if agent.agent_type == "random"]
    assert random_agents
    assert all(agent.params["max_order_quantity"] == 7 for agent in random_agents)
    assert all(agent.params["max_open_orders"] == 2 for agent in random_agents)
    simulation.run_to_end()
    assert simulation.event_count == 80
    assert all(len(simulation.exchange.get_open_orders(agent.agent_id)) <= 2 for agent in random_agents)


def test_agent_resources_never_negative_throughout_episode() -> None:
    simulation = Simulation(config(total_events=250, seed=314))
    simulation.start()
    while simulation.remaining_events:
        simulation.run_events(17)
        for agent in simulation.agents:
            assert agent.cash >= 0
            assert agent.inventory >= 0
            assert 0 <= agent.reserved_cash <= agent.cash
            assert 0 <= agent.reserved_inventory <= agent.inventory
