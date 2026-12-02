"""Testes da exchange: reservas, liquidação e conservação."""

import pytest

from src.agents import FundamentalistAgent, RandomTraderAgent
from src.exchange import (
    Exchange,
    InsufficientCashError,
    InsufficientInventoryError,
    OrderRejectedError,
)
from src.order_book import OrderStatus, Side


def make_agent(agent_id: str, cash: int = 1_000, inventory: int = 100):
    return RandomTraderAgent(agent_id, cash=cash, inventory=inventory, rng_seed=1)


def make_exchange(*agents) -> Exchange:
    exchange = Exchange()
    for agent in agents:
        exchange.register_agent(agent)
    return exchange


def test_buy_reserves_cash_and_blocks_overspending() -> None:
    agent = make_agent("buyer", cash=1_000, inventory=10)
    exchange = make_exchange(agent)

    exchange.place_order("buyer", Side.BUY, 10, 20)
    assert agent.cash == 1_000
    assert agent.reserved_cash == 200
    assert agent.available_cash == 800

    with pytest.raises(InsufficientCashError):
        exchange.place_order("buyer", Side.BUY, 10, 100)
    assert agent.reserved_cash == 200
    assert agent.cash == 1_000
    assert len(exchange.get_open_orders("buyer")) == 1
    exchange.check_global_invariants()


def test_sell_reserves_inventory_and_blocks_short_selling() -> None:
    agent = make_agent("seller", cash=100, inventory=15)
    exchange = make_exchange(agent)

    exchange.place_order("seller", Side.SELL, 10, 10)
    assert agent.inventory == 15
    assert agent.reserved_inventory == 10
    assert agent.available_inventory == 5

    with pytest.raises(InsufficientInventoryError):
        exchange.place_order("seller", Side.SELL, 10, 6)
    assert agent.reserved_inventory == 10
    assert agent.inventory == 15
    exchange.check_global_invariants()


def test_cash_and_inventory_conservation_on_trade() -> None:
    buyer = make_agent("buyer", cash=1_000, inventory=100)
    seller = make_agent("seller", cash=1_000, inventory=100)
    exchange = make_exchange(buyer, seller)
    initial_cash = exchange.total_cash()
    initial_inventory = exchange.total_inventory()

    buy_order = exchange.place_order("buyer", Side.BUY, 10, 20)
    sell_order = exchange.place_order("seller", Side.SELL, 9, 15)

    assert buy_order.status is OrderStatus.PARTIALLY_FILLED
    assert sell_order.status is OrderStatus.FILLED
    assert len(exchange.trades) == 1
    trade = exchange.trades[0]
    assert trade.price == 10
    assert trade.quantity == 15
    assert buyer.cash == 850
    assert buyer.inventory == 115
    assert seller.cash == 1_150
    assert seller.inventory == 85
    assert exchange.total_cash() == initial_cash
    assert exchange.total_inventory() == initial_inventory
    assert buyer.trade_history[-1]["side"] == "buy"
    assert seller.trade_history[-1]["side"] == "sell"
    assert buyer.reserved_cash == 50
    exchange.check_global_invariants()


def test_cancel_releases_only_remaining_reservation() -> None:
    buyer = make_agent("buyer", cash=1_000, inventory=100)
    seller = make_agent("seller", cash=1_000, inventory=100)
    exchange = make_exchange(buyer, seller)

    buy_order = exchange.place_order("buyer", Side.BUY, 10, 10)
    exchange.place_order("seller", Side.SELL, 10, 4)

    assert buy_order.filled_quantity == 4
    assert buyer.reserved_cash == 60
    assert buyer.cash == 960
    assert buyer.inventory == 104

    exchange.cancel_order("buyer", buy_order.order_id)
    assert buy_order.status is OrderStatus.CANCELED
    assert buyer.reserved_cash == 0
    assert buyer.available_cash == 960
    exchange.check_global_invariants()


def test_self_trade_is_rejected_without_moving_resources() -> None:
    agent = make_agent("agent_a", cash=1_000, inventory=100)
    exchange = make_exchange(agent)

    ask = exchange.place_order("agent_a", Side.SELL, 10, 5)
    with pytest.raises(OrderRejectedError):
        exchange.place_order("agent_a", Side.BUY, 11, 5)

    assert not exchange.trades
    assert agent.cash == 1_000
    assert agent.inventory == 100
    assert agent.reserved_cash == 0
    assert agent.reserved_inventory == 5
    assert ask.status is OrderStatus.NEW
    assert exchange.book.get_order(ask.order_id).status is OrderStatus.NEW
    exchange.check_global_invariants()


def test_partial_fill_never_makes_cash_or_inventory_negative() -> None:
    agent = make_agent("a", cash=100, inventory=10)
    other = FundamentalistAgent("b", cash=100, inventory=10, rng_seed=2)
    exchange = make_exchange(agent, other)

    exchange.place_order("a", Side.SELL, 7, 10)
    exchange.place_order("b", Side.BUY, 8, 10)
    exchange.place_order("a", Side.BUY, 7, 8)
    exchange.place_order("b", Side.SELL, 6, 8)

    assert all(agent.cash >= 0 for agent in exchange.agents.values())
    assert all(agent.inventory >= 0 for agent in exchange.agents.values())
    assert all(trade.quantity > 0 for trade in exchange.trades)
    assert exchange.total_cash() == 200
    assert exchange.total_inventory() == 20
    exchange.check_global_invariants()
