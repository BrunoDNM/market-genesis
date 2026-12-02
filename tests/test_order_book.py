"""Testes do livro de ofertas: prioridade, fills, cancelamento e rejeições."""

import pytest

from src.order_book import (
    InvalidOrderError,
    OrderBook,
    OrderNotActiveError,
    OrderStatus,
    Side,
    UnauthorizedCancelError,
)


def test_price_priority_best_price_first() -> None:
    book = OrderBook()
    book.place_limit_order("seller_high", Side.SELL, 102, 5)
    book.place_limit_order("seller_low", Side.SELL, 100, 7)

    buyer = book.place_limit_order("buyer", Side.BUY, 102, 10)

    assert buyer.status is OrderStatus.FILLED
    assert [(trade.price, trade.quantity) for trade in book.trades] == [(100, 7), (102, 3)]
    assert [trade.seller_agent_id for trade in book.trades] == ["seller_low", "seller_high"]
    book.check_invariants()


def test_time_priority_at_same_price() -> None:
    book = OrderBook()
    first = book.place_limit_order("seller_1", Side.SELL, 100, 4)
    second = book.place_limit_order("seller_2", Side.SELL, 100, 6)

    book.place_limit_order("buyer", Side.BUY, 100, 7)

    assert len(book.trades) == 2
    assert book.trades[0].maker_order_id == first.order_id
    assert book.trades[0].seller_agent_id == "seller_1"
    assert book.trades[0].quantity == 4
    assert book.trades[1].maker_order_id == second.order_id
    assert book.trades[1].quantity == 3
    assert second.remaining_quantity == 3
    book.check_invariants()


def test_partial_execution_and_residual_incoming_order() -> None:
    book = OrderBook()
    resting = book.place_limit_order("seller", Side.SELL, 100, 4)

    incoming = book.place_limit_order("buyer", Side.BUY, 100, 10)

    assert resting.status is OrderStatus.FILLED
    assert incoming.status is OrderStatus.PARTIALLY_FILLED
    assert incoming.filled_quantity == 4
    assert incoming.remaining_quantity == 6
    assert book.best_bid == 100
    assert book.best_ask is None
    assert [order.order_id for order in book.get_open_orders("buyer")] == [incoming.order_id]
    book.check_invariants()


def test_partial_execution_residual_resting_order() -> None:
    book = OrderBook()
    resting = book.place_limit_order("seller", Side.SELL, 100, 10)

    incoming = book.place_limit_order("buyer", Side.BUY, 100, 3)

    assert incoming.status is OrderStatus.FILLED
    assert resting.status is OrderStatus.PARTIALLY_FILLED
    assert resting.filled_quantity == 3
    assert resting.remaining_quantity == 7
    assert book.best_ask == 100
    assert book.get_open_orders("seller")[0] is resting

    book.place_limit_order("buyer_2", Side.BUY, 100, 7)
    assert resting.status is OrderStatus.FILLED
    assert len(book.get_open_orders("seller")) == 0
    book.check_invariants()


def test_cancel_order_and_permissions() -> None:
    book = OrderBook()
    order = book.place_limit_order("agent_a", Side.BUY, 99, 12)

    with pytest.raises(UnauthorizedCancelError):
        book.cancel_order(order.order_id, agent_id="agent_b")
    assert order.status is OrderStatus.NEW
    assert book.best_bid == 99

    canceled = book.cancel_order(order.order_id, agent_id="agent_a")
    assert canceled.status is OrderStatus.CANCELED
    assert canceled.filled_quantity == 0
    assert book.best_bid is None
    assert not book.get_open_orders("agent_a")
    book.check_invariants()

    with pytest.raises(OrderNotActiveError):
        book.cancel_order(order.order_id, agent_id="agent_a")


def test_cancel_partially_filled_order_keeps_execution_history() -> None:
    book = OrderBook()
    resting = book.place_limit_order("seller", Side.SELL, 100, 10)
    book.place_limit_order("buyer", Side.BUY, 100, 4)
    assert resting.remaining_quantity == 6

    book.cancel_order(resting.order_id, agent_id="seller")

    assert resting.status is OrderStatus.CANCELED
    assert resting.filled_quantity == 4
    assert book.trades[0].quantity == 4
    assert book.best_ask is None
    book.check_invariants()


@pytest.mark.parametrize(
    ("price", "quantity"),
    [
        (0, 10),
        (-1, 10),
        (100, 0),
        (100, -5),
        (100.5, 10),
        (100, 2.5),
        (True, 10),
    ],
)
def test_invalid_price_or_quantity_is_rejected(price, quantity) -> None:
    book = OrderBook()
    with pytest.raises(InvalidOrderError):
        book.place_limit_order("agent", Side.BUY, price, quantity)
    assert not book.orders
    assert not book.trades


def test_invalid_side_is_rejected() -> None:
    book = OrderBook()
    with pytest.raises(InvalidOrderError):
        book.place_limit_order("agent", "hold", 100, 1)


def test_no_self_trade_and_no_unintended_partial_execution() -> None:
    book = OrderBook()
    own_ask = book.place_limit_order("agent_a", Side.SELL, 101, 5)

    incoming = book.place_limit_order("agent_a", Side.BUY, 101, 5)

    assert incoming.status is OrderStatus.REJECTED
    assert incoming.reason == "autonegociação bloqueada"
    assert not book.trades
    assert own_ask.status is OrderStatus.NEW
    assert own_ask.remaining_quantity == 5
    book.check_invariants()


def test_self_trade_check_does_not_block_fully_covered_earlier_liquidity() -> None:
    book = OrderBook()
    book.place_limit_order("other", Side.SELL, 100, 5)
    book.place_limit_order("agent_a", Side.SELL, 101, 5)

    incoming = book.place_limit_order("agent_a", Side.BUY, 101, 5)

    assert incoming.status is OrderStatus.FILLED
    assert len(book.trades) == 1
    assert book.trades[0].seller_agent_id == "other"
    assert all(trade.buyer_agent_id != trade.seller_agent_id for trade in book.trades)
    book.check_invariants()


def test_trades_have_positive_values_and_unique_ids() -> None:
    book = OrderBook()
    book.place_limit_order("seller", Side.SELL, 100, 10)
    book.place_limit_order("buyer", Side.BUY, 101, 15)
    book.place_limit_order("seller_2", Side.SELL, 99, 5)
    book.place_limit_order("buyer_2", Side.BUY, 100, 4)

    assert book.trades
    trade_ids = [trade.trade_id for trade in book.trades]
    assert len(trade_ids) == len(set(trade_ids))
    assert all(trade.quantity > 0 for trade in book.trades)
    assert all(trade.price > 0 for trade in book.trades)
    assert all(trade.buyer_agent_id != trade.seller_agent_id for trade in book.trades)
    assert all(trade.quantity <= book.get_order(trade.buy_order_id).quantity for trade in book.trades)
    book.check_invariants()


def test_depth_aggregation_and_best_prices() -> None:
    book = OrderBook()
    first = book.place_limit_order("b1", Side.BUY, 99, 10)
    book.place_limit_order("b2", Side.BUY, 99, 5)
    book.place_limit_order("b3", Side.BUY, 98, 7)
    book.place_limit_order("a1", Side.SELL, 101, 4)
    book.place_limit_order("a2", Side.SELL, 102, 9)

    assert book.best_bid == 99
    assert book.best_ask == 101
    assert book.spread == 2
    assert book.mid_price == 100.0
    depth = book.depth()
    assert depth[0] == {"side": "buy", "price": 99, "quantity": 15, "orders": 2}
    assert depth[2] == {"side": "sell", "price": 101, "quantity": 4, "orders": 1}

    assert first.sequence < book.get_open_orders("b2")[0].sequence
    assert {order.order_id for order in book.active_orders} == {
        order.order_id for order in book.get_open_orders()
    }
