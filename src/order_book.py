"""Livro de ofertas limitadas com prioridade preço-tempo.

O módulo é independente das carteiras dos agentes. A liquidação financeira
fica em :mod:`src.exchange`, o que permite testar o mecanismo de matching de
forma isolada.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from numbers import Integral
from typing import Deque, Iterator

# Shared Python/OCaml domain; products fit signed 64-bit monetary storage.
MAX_VALUE = 2**31 - 1


class Side(str, Enum):
    BUY = "buy"
    SELL = "sell"

    @property
    def opposite(self) -> "Side":
        return Side.SELL if self is Side.BUY else Side.BUY

    @property
    def label_pt(self) -> str:
        return "Compra" if self is Side.BUY else "Venda"


class OrderStatus(str, Enum):
    NEW = "new"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELED = "canceled"
    REJECTED = "rejected"

    @property
    def is_active(self) -> bool:
        return self in (OrderStatus.NEW, OrderStatus.PARTIALLY_FILLED)

    @property
    def label_pt(self) -> str:
        labels = {
            OrderStatus.NEW: "Aberta",
            OrderStatus.PARTIALLY_FILLED: "Parcialmente executada",
            OrderStatus.FILLED: "Executada",
            OrderStatus.CANCELED: "Cancelada",
            OrderStatus.REJECTED: "Rejeitada",
        }
        return labels[self]


class OrderBookError(Exception):
    """Erro base do livro de ofertas."""


class InvalidOrderError(OrderBookError, ValueError):
    """Preço, quantidade, lado ou agente inválido."""


class OrderNotFoundError(OrderBookError, KeyError):
    """Ordem inexistente no livro."""


class OrderNotActiveError(OrderBookError):
    """A ordem já foi executada, cancelada ou rejeitada."""


class UnauthorizedCancelError(OrderBookError, PermissionError):
    """Tentativa de cancelar ordem de outro agente."""


def coerce_side(value: Side | str) -> Side:
    if isinstance(value, Side):
        return value
    try:
        return Side(value)
    except (ValueError, TypeError) as exc:
        raise InvalidOrderError(f"Lado inválido: {value!r}") from exc


def positive_int(value: object, field: str, *, allow_zero: bool = False) -> int:
    """Valida e converte um inteiro positivo, rejeitando ``bool`` e floats."""
    if isinstance(value, bool) or not isinstance(value, Integral):
        raise InvalidOrderError(f"{field} deve ser um número inteiro.")
    converted = int(value)
    minimum = 0 if allow_zero else 1
    if converted < minimum:
        comparison = "não negativo" if allow_zero else "positivo"
        raise InvalidOrderError(f"{field} deve ser {comparison}.")
    if converted > MAX_VALUE:
        raise InvalidOrderError(f"{field} excede {MAX_VALUE}.")
    return converted


def _validate_agent_id(agent_id: str) -> str:
    if not isinstance(agent_id, str) or not agent_id.strip():
        raise InvalidOrderError("O identificador do agente é obrigatório.")
    return agent_id.strip()


@dataclass
class Order:
    """Ordem limitada.

    ``price`` está em ticks inteiros e ``sequence`` define a prioridade
    temporal de forma determinística (menor sequência = mais antiga).
    """

    order_id: str
    agent_id: str
    side: Side
    price: int
    quantity: int
    sequence: int
    timestamp: int = 0
    filled_quantity: int = 0
    status: OrderStatus = OrderStatus.NEW
    reason: str = ""
    order_type: str = "limit"

    def __post_init__(self) -> None:
        if not isinstance(self.order_id, str) or not self.order_id:
            raise InvalidOrderError("order_id é obrigatório.")
        self.agent_id = _validate_agent_id(self.agent_id)
        self.side = coerce_side(self.side)
        self.price = positive_int(self.price, "Preço")
        self.quantity = positive_int(self.quantity, "Quantidade")
        self.sequence = positive_int(self.sequence, "Sequência")
        self.timestamp = positive_int(self.timestamp, "Timestamp", allow_zero=True)
        self.filled_quantity = positive_int(self.filled_quantity, "Quantidade executada", allow_zero=True)
        if self.filled_quantity > self.quantity:
            raise InvalidOrderError("Quantidade executada não pode exceder a ordem.")
        if not isinstance(self.status, OrderStatus):
            self.status = OrderStatus(self.status)

    @property
    def remaining_quantity(self) -> int:
        return self.quantity - self.filled_quantity

    @property
    def is_active(self) -> bool:
        return self.status.is_active and self.remaining_quantity > 0

    @property
    def notional(self) -> int:
        return self.price * self.quantity

    def to_dict(self) -> dict:
        return {
            "order_id": self.order_id,
            "agent_id": self.agent_id,
            "side": self.side.value,
            "price": self.price,
            "quantity": self.quantity,
            "filled_quantity": self.filled_quantity,
            "remaining_quantity": self.remaining_quantity,
            "sequence": self.sequence,
            "timestamp": self.timestamp,
            "status": self.status.value,
            "reason": self.reason,
            "order_type": self.order_type,
        }


@dataclass(frozen=True)
class Trade:
    """Negociação executada entre duas ordens de agentes diferentes."""

    trade_id: int
    timestamp: int
    price: int
    quantity: int
    buy_order_id: str
    sell_order_id: str
    buyer_agent_id: str
    seller_agent_id: str
    maker_order_id: str
    taker_order_id: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "trade_id", positive_int(self.trade_id, "trade_id"))
        object.__setattr__(self, "timestamp", positive_int(self.timestamp, "Timestamp", allow_zero=True))
        object.__setattr__(self, "price", positive_int(self.price, "Preço do trade"))
        object.__setattr__(self, "quantity", positive_int(self.quantity, "Quantidade do trade"))
        if self.buyer_agent_id == self.seller_agent_id:
            raise InvalidOrderError("Autonegociação não é permitida.")
        if self.quantity <= 0:
            raise InvalidOrderError("A quantidade negociada deve ser positiva.")

    @property
    def notional(self) -> int:
        return self.price * self.quantity

    def to_dict(self) -> dict:
        return {
            "trade_id": self.trade_id,
            "timestamp": self.timestamp,
            "price": self.price,
            "quantity": self.quantity,
            "notional": self.notional,
            "buy_order_id": self.buy_order_id,
            "sell_order_id": self.sell_order_id,
            "buyer_agent_id": self.buyer_agent_id,
            "seller_agent_id": self.seller_agent_id,
            "maker_order_id": self.maker_order_id,
            "taker_order_id": self.taker_order_id,
        }


@dataclass
class PriceLevel:
    """Fila FIFO de ordens em um preço."""

    price: int
    orders: Deque[Order] = field(default_factory=deque)

    @property
    def quantity(self) -> int:
        return sum(order.remaining_quantity for order in self.orders)

    @property
    def order_count(self) -> int:
        return len(self.orders)


class OrderBook:
    """Livro de ofertas com matching contínuo e prioridade preço-tempo.

    Regra de autonegociação: a ordem entrante é rejeitada antes de qualquer
    execução se, ao percorrer a fila oposta, encontraria uma ordem do mesmo
    agente antes de ser totalmente preenchida. Isso preserva integralmente a
    prioridade preço-tempo e nunca gera execução entre o mesmo agente.
    """

    def __init__(self) -> None:
        self._bids: dict[int, Deque[Order]] = {}
        self._asks: dict[int, Deque[Order]] = {}
        self._orders: dict[str, Order] = {}
        self._active_orders: dict[str, Order] = {}
        self._next_sequence = 1
        self._next_trade_id = 1
        self.trades: list[Trade] = []
        self.events: list[dict] = []
        self.volume = 0

    def _event(self, kind: str, order: Order, **extra) -> None:
        self.events.append(
            {
                "event_id": len(self.events) + 1,
                "kind": kind,
                "order_id": order.order_id,
                "timestamp": order.timestamp,
                **extra,
            }
        )

    def market_protection(self, side: Side | str) -> int:
        """Worst currently visible quote; market orders are protected IOC."""
        side = coerce_side(side)
        prices = [row["price"] for row in self.depth(MAX_VALUE) if row["side"] == side.opposite.value]
        return (max(prices) if side is Side.BUY else min(prices)) if prices else 1

    def place_market_order(self, agent_id, side, quantity, *, timestamp=0, protection_price=None) -> Order:
        price = self.market_protection(side) if protection_price is None else protection_price
        return self.place_limit_order(agent_id, side, price, quantity, timestamp=timestamp, _market=True)

    # Consultas básicas
    @property
    def best_bid(self) -> int | None:
        return max(self._bids) if self._bids else None

    @property
    def best_ask(self) -> int | None:
        return min(self._asks) if self._asks else None

    @property
    def spread(self) -> int | None:
        if self.best_bid is None or self.best_ask is None:
            return None
        return self.best_ask - self.best_bid

    @property
    def mid_price(self) -> float | None:
        if self.best_bid is None or self.best_ask is None:
            return None
        return (self.best_bid + self.best_ask) / 2

    @property
    def last_trade_price(self) -> int | None:
        return self.trades[-1].price if self.trades else None

    @property
    def sequence(self) -> int:
        return self._next_sequence

    @property
    def orders(self) -> tuple[Order, ...]:
        return tuple(self._orders.values())

    @property
    def active_orders(self) -> tuple[Order, ...]:
        return tuple(self._active_orders.values())

    def get_order(self, order_id: str) -> Order:
        try:
            return self._orders[order_id]
        except KeyError as exc:
            raise OrderNotFoundError(f"Ordem não encontrada: {order_id}") from exc

    def get_best_bid_order(self) -> Order | None:
        if not self._bids:
            return None
        return self._bids[max(self._bids)][0]

    def get_best_ask_order(self) -> Order | None:
        if not self._asks:
            return None
        return self._asks[min(self._asks)][0]

    def get_open_orders(self, agent_id: str | None = None) -> list[Order]:
        orders = self._active_orders.values()
        if agent_id is not None:
            orders = [order for order in orders if order.agent_id == agent_id]
        return sorted(orders, key=lambda order: order.sequence)

    # Inserção e matching
    def place_limit_order(
        self,
        agent_id: str,
        side: Side | str,
        price: int,
        quantity: int,
        *,
        timestamp: int = 0,
        _market: bool = False,
    ) -> Order:
        """Cria, valida e executa uma ordem limitada.

        A ordem retornada pode estar ``NEW``, ``PARTIALLY_FILLED``, ``FILLED``
        ou ``REJECTED`` (autonegociação). Entradas estruturalmente inválidas
        geram :class:`InvalidOrderError` e não modificam o livro.
        """
        agent_id = _validate_agent_id(agent_id)
        side = coerce_side(side)
        price = positive_int(price, "Preço")
        quantity = positive_int(quantity, "Quantidade")
        timestamp = positive_int(timestamp, "Timestamp", allow_zero=True)

        sequence = self._next_sequence
        self._next_sequence += 1
        order = Order(
            order_id=f"O{sequence:08d}",
            agent_id=agent_id,
            side=side,
            price=price,
            quantity=quantity,
            sequence=sequence,
            timestamp=timestamp,
            order_type="market" if _market else "limit",
        )
        self._orders[order.order_id] = order
        self._event("submitted", order)

        if self._would_self_trade(order):
            order.status = OrderStatus.REJECTED
            order.reason = "autonegociação bloqueada"
            self._event("rejected", order)
            return order

        self._match(order)
        if order.remaining_quantity > 0 and _market:
            order.status = OrderStatus.CANCELED
            order.reason = "residual IOC"
            self._event("canceled", order)
        elif order.remaining_quantity > 0:
            self._insert_active_order(order)
            order.status = OrderStatus.PARTIALLY_FILLED if order.filled_quantity > 0 else OrderStatus.NEW
        else:
            order.status = OrderStatus.FILLED
        return order

    def cancel_order(
        self,
        order_id: str,
        *,
        agent_id: str | None = None,
        reason: str = "cancelada pelo agente",
        timestamp: int | None = None,
    ) -> Order:
        """Cancela uma ordem ativa e devolve a ordem atualizada."""
        order = self.get_order(order_id)
        if timestamp is not None:
            timestamp = positive_int(timestamp, "Timestamp", allow_zero=True)
        if agent_id is not None and order.agent_id != agent_id:
            raise UnauthorizedCancelError(f"A ordem {order_id} pertence a outro agente.")
        if not order.is_active:
            raise OrderNotActiveError(f"A ordem {order_id} não está ativa (status={order.status.value}).")
        self._remove_active_order(order)
        order.status = OrderStatus.CANCELED
        order.reason = reason
        self._event("canceled", order, timestamp=order.timestamp if timestamp is None else timestamp)
        return order

    def _would_self_trade(self, incoming: Order) -> bool:
        remaining = incoming.quantity
        for resting in self._iter_opposite(incoming.side, incoming.price):
            if resting.agent_id == incoming.agent_id:
                return True
            remaining -= resting.remaining_quantity
            if remaining <= 0:
                return False
        return False

    def _iter_opposite(self, side: Side, limit_price: int) -> Iterator[Order]:
        """Percorre o lado oposto em prioridade preço-tempo."""
        if side is Side.BUY:
            for price in sorted(self._asks):
                if price > limit_price:
                    break
                yield from tuple(self._asks[price])
        else:
            for price in sorted(self._bids, reverse=True):
                if price < limit_price:
                    break
                yield from tuple(self._bids[price])

    def _match(self, incoming: Order) -> None:
        while incoming.remaining_quantity > 0:
            if incoming.side is Side.BUY:
                best_price = self.best_ask
                if best_price is None or incoming.price < best_price:
                    break
                resting = self._asks[best_price][0]
            else:
                best_price = self.best_bid
                if best_price is None or incoming.price > best_price:
                    break
                resting = self._bids[best_price][0]

            if resting.agent_id == incoming.agent_id:
                # A verificação prévia deve tornar este caso inalcançável.
                raise OrderBookError("Autonegociação detectada durante o matching.")

            quantity = min(incoming.remaining_quantity, resting.remaining_quantity)
            incoming.filled_quantity += quantity
            resting.filled_quantity += quantity

            if incoming.side is Side.BUY:
                buy_order, sell_order = incoming, resting
                maker, taker = resting, incoming
            else:
                buy_order, sell_order = resting, incoming
                maker, taker = resting, incoming

            trade = Trade(
                trade_id=self._next_trade_id,
                timestamp=incoming.timestamp,
                price=resting.price,
                quantity=quantity,
                buy_order_id=buy_order.order_id,
                sell_order_id=sell_order.order_id,
                buyer_agent_id=buy_order.agent_id,
                seller_agent_id=sell_order.agent_id,
                maker_order_id=maker.order_id,
                taker_order_id=taker.order_id,
            )
            self._next_trade_id += 1
            self.trades.append(trade)
            self.volume += quantity
            self._event("trade", incoming, trade_id=trade.trade_id)

            resting.status = (
                OrderStatus.FILLED if resting.remaining_quantity == 0 else OrderStatus.PARTIALLY_FILLED
            )
            incoming.status = (
                OrderStatus.FILLED if incoming.remaining_quantity == 0 else OrderStatus.PARTIALLY_FILLED
            )

            if not resting.is_active:
                self._remove_active_order(resting)
            elif resting.remaining_quantity <= 0:
                raise OrderBookError("Ordem residual inconsistente no livro.")

    def _insert_active_order(self, order: Order) -> None:
        levels = self._bids if order.side is Side.BUY else self._asks
        level = levels.setdefault(order.price, deque())
        level.append(order)
        self._active_orders[order.order_id] = order

    def _remove_active_order(self, order: Order) -> None:
        levels = self._bids if order.side is Side.BUY else self._asks
        level = levels.get(order.price)
        if level is not None:
            try:
                level.remove(order)
            except ValueError as exc:
                raise OrderBookError(f"Ordem {order.order_id} ausente no nível de preço.") from exc
            if not level:
                del levels[order.price]
        self._active_orders.pop(order.order_id, None)

        # Mantém o status coerente caso a remoção seja apenas de um fill.
        if order.remaining_quantity == 0:
            order.status = OrderStatus.FILLED

    def _iter_priority(self) -> Iterator[Order]:
        """Itera todas as ordens ativas em prioridade global simplificada."""
        for order in sorted(self._active_orders.values(), key=lambda item: item.sequence):
            yield order

    def depth(self, levels: int = 15) -> list[dict]:
        """Retorna os níveis agregados, bids do maior para o menor e asks do menor."""
        levels = positive_int(levels, "Níveis")
        rows: list[dict] = []
        for price in sorted(self._bids, reverse=True)[:levels]:
            queue = self._bids[price]
            rows.append(
                {
                    "side": Side.BUY.value,
                    "price": price,
                    "quantity": sum(order.remaining_quantity for order in queue),
                    "orders": len(queue),
                }
            )
        for price in sorted(self._asks)[:levels]:
            queue = self._asks[price]
            rows.append(
                {
                    "side": Side.SELL.value,
                    "price": price,
                    "quantity": sum(order.remaining_quantity for order in queue),
                    "orders": len(queue),
                }
            )
        return rows

    # Invariantes (úteis em testes e depuração)
    def check_invariants(self) -> None:
        """Valida a coerência estrutural do livro e das ordens ativas."""
        active_from_levels: dict[str, Order] = {}
        for levels, side in ((self._bids, Side.BUY), (self._asks, Side.SELL)):
            for price, queue in levels.items():
                if not queue:
                    raise OrderBookError(f"Nível vazio no lado {side.value}.")
                if any(order.side is not side for order in queue):
                    raise OrderBookError("Ordem no lado incorreto do livro.")
                if any(order.price != price for order in queue):
                    raise OrderBookError("Ordem em nível de preço incorreto.")
                sequences = [order.sequence for order in queue]
                if sequences != sorted(sequences):
                    raise OrderBookError("Prioridade FIFO violada.")
                for order in queue:
                    if order.remaining_quantity <= 0:
                        raise OrderBookError("Ordem residual no livro.")
                    if order.order_id in active_from_levels:
                        raise OrderBookError("Ordem duplicada no livro.")
                    active_from_levels[order.order_id] = order
        if set(active_from_levels) != set(self._active_orders):
            raise OrderBookError("Índice de ordens ativas inconsistente.")
        for order in self._active_orders.values():
            if not order.is_active:
                raise OrderBookError("Ordem inativa no índice de ativas.")
            if self._orders.get(order.order_id) is not order:
                raise OrderBookError("Ordem ativa desconhecida no histórico.")
        if self.best_bid is not None and self.best_ask is not None:
            if self.best_bid >= self.best_ask:
                raise OrderBookError("Livro cruzado: bid >= ask.")
        fills: dict[str, int] = {}
        for trade in self.trades:
            buy = self.get_order(trade.buy_order_id)
            sell = self.get_order(trade.sell_order_id)
            if (
                buy.side is not Side.BUY
                or sell.side is not Side.SELL
                or buy.agent_id != trade.buyer_agent_id
                or sell.agent_id != trade.seller_agent_id
                or not sell.price <= trade.price <= buy.price
            ):
                raise OrderBookError("Trade incompatível com as ordens.")
            for order_id in (trade.buy_order_id, trade.sell_order_id):
                fills[order_id] = fills.get(order_id, 0) + trade.quantity
        for order in self.orders:
            if fills.get(order.order_id, 0) != order.filled_quantity:
                raise OrderBookError("Fills não reconciliam com trades.")
        if self.volume != sum(t.quantity for t in self.trades):
            raise OrderBookError("Volume inconsistente.")
