"""Incremental OCaml adapter: accounting and strategies share one Python API."""

from __future__ import annotations

import json
from .order_book import (
    Order,
    OrderBook,
    OrderNotActiveError,
    OrderStatus,
    Side,
    Trade,
    UnauthorizedCancelError,
    _validate_agent_id,
    coerce_side,
    positive_int,
)


class OcamlOrderBook(OrderBook):
    def _new_native_book(self):
        from .ocaml_native import Book

        return Book()

    def __init__(self):
        super().__init__()
        self._native = self._new_native_book()
        self._submit_native = getattr(self._native, "_submit_validated", self._native.submit)
        self._quotes = (None, None)

    @property
    def best_bid(self):
        return self._quotes[0]

    @property
    def best_ask(self):
        return self._quotes[1]

    def _consume(self, payload):
        delta = json.loads(payload)
        self._quotes = tuple(delta["quotes"])
        for row in delta["orders"]:
            order_id = row["order_id"]
            if order_id in self._orders:
                order = self._orders[order_id]
                order.filled_quantity = row["filled_quantity"]
                order.status = OrderStatus(row["status"])
                order.reason = row["reason"]
            else:
                order = Order(**row)
                self._orders[order_id] = order
            if order.is_active:
                self._active_orders[order_id] = order
            else:
                self._active_orders.pop(order_id, None)
        for row in delta["trades"]:
            self.trades.append(Trade(**row))
            self.volume += row["quantity"]
        self.events.extend(delta["events"])
        self._next_sequence = len(self._orders) + 1
        return self._orders[delta["orders"][0]["order_id"]]

    def place_limit_order(self, agent_id, side, price, quantity, *, timestamp=0, _market=False):
        agent_id = _validate_agent_id(agent_id)
        side = coerce_side(side)
        price = positive_int(price, "Preço")
        quantity = positive_int(quantity, "Quantidade")
        timestamp = positive_int(timestamp, "Timestamp", allow_zero=True)
        if not isinstance(_market, bool):
            raise TypeError("expected bool for market")
        return self._consume(self._submit_native(agent_id, side.value, price, quantity, timestamp, _market))

    def cancel_order(self, order_id, *, agent_id=None, reason="cancelada pelo agente", timestamp=None):
        order = self.get_order(order_id)
        if agent_id is not None and order.agent_id != agent_id:
            raise UnauthorizedCancelError("A ordem pertence a outro agente")
        if not order.is_active:
            raise OrderNotActiveError("Ordem não está ativa")
        if timestamp is not None:
            timestamp = positive_int(timestamp, "Timestamp", allow_zero=True)
        return self._consume(self._native.cancel(order_id, order.agent_id, reason, timestamp))

    def get_best_bid_order(self):
        # Active entries retain arrival order through fills and cancellations.
        return next(
            (o for o in self._active_orders.values() if o.side is Side.BUY and o.price == self.best_bid),
            None,
        )

    def get_best_ask_order(self):
        return next(
            (o for o in self._active_orders.values() if o.side is Side.SELL and o.price == self.best_ask),
            None,
        )

    def depth(self, levels=15):
        return json.loads(self._native.depth(positive_int(levels, "Níveis")))

    def check_invariants(self):
        self._native.check_invariants()
        # The native book owns price levels; verify the public mirror separately.
        for o in self.orders:
            if o.is_active != (o.order_id in self._active_orders):
                raise RuntimeError("OCaml/Python active-order mirror diverged")
        if self.volume != sum(t.quantity for t in self.trades):
            raise RuntimeError("OCaml/Python volume mirror diverged")

    def close(self):
        self._native.close()


# Persisted engine labels and callers retain the original public entry point.
RustOrderBook = OcamlOrderBook


def create_book(engine="python"):
    if engine == "python":
        return OrderBook()
    if engine in {"ocaml", "rust"}:
        return OcamlOrderBook()
    raise ValueError(f"Motor desconhecido: {engine}")
