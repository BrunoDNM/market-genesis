"""Exchange: ponte entre o livro de ofertas e as carteiras dos agentes.

Toda ordem de compra reserva caixa pelo preço-limite; toda ordem de venda
reserva ações. As reservas impedem alavancagem e vendas a descoberto. A
liquidação de cada trade transfere caixa do comprador para o vendedor e ações
na direção oposta. Não há taxas.
"""

from __future__ import annotations

from numbers import Integral

from .agents import Agent
from .order_book import (
    InvalidOrderError,
    Order,
    OrderBook,
    OrderBookError,
    OrderStatus,
    Side,
    Trade,
    coerce_side,
    positive_int,
)


class ExchangeError(Exception):
    """Erro base de rejeição/operação na exchange."""


class InsufficientCashError(ExchangeError):
    """O agente não tem caixa disponível suficiente."""


class InsufficientInventoryError(ExchangeError):
    """O agente não tem estoque disponível suficiente."""


class OrderRejectedError(ExchangeError):
    """A ordem foi rejeitada pelo livro (por exemplo, autonegociação)."""

    def __init__(self, reason: str, *, order: Order | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.order = order


class ExchangeInvariantError(ExchangeError):
    """Reservas ou carteiras inconsistentes após uma operação."""


class Exchange:
    def __init__(self, order_book: OrderBook | None = None) -> None:
        self.book = order_book or OrderBook()
        self.agents: dict[str, Agent] = {}
        self._initial_cash = 0
        self._initial_inventory = 0
        self.execution_records: list[dict] = []

    # Cadastro e consultas
    def register_agent(self, agent: Agent) -> None:
        if agent.agent_id in self.agents:
            raise ValueError(f"Agente duplicado: {agent.agent_id}")
        self.agents[agent.agent_id] = agent
        self._initial_cash += agent.cash
        self._initial_inventory += agent.inventory

    def get_agent(self, agent_id: str) -> Agent:
        try:
            return self.agents[agent_id]
        except KeyError as exc:
            raise ExchangeError(f"Agente desconhecido: {agent_id}") from exc

    @property
    def best_bid(self) -> int | None:
        return self.book.best_bid

    @property
    def best_ask(self) -> int | None:
        return self.book.best_ask

    @property
    def spread(self) -> int | None:
        return self.book.spread

    @property
    def mid_price(self) -> float | None:
        return self.book.mid_price

    @property
    def last_trade_price(self) -> int | None:
        return self.book.last_trade_price

    @property
    def trades(self) -> list[Trade]:
        return self.book.trades

    @property
    def total_volume(self) -> int:
        return self.book.volume

    def recent_trade_prices(self, limit: int = 20) -> tuple[int, ...]:
        if isinstance(limit, bool) or not isinstance(limit, Integral) or limit < 1:
            raise ValueError("limit deve ser um inteiro positivo.")
        return tuple(trade.price for trade in self.book.trades[-int(limit) :])

    def get_open_orders(self, agent_id: str) -> list[Order]:
        return self.book.get_open_orders(agent_id)

    def get_agent_orders(self, agent_id: str) -> list[Order]:
        return sorted(
            (order for order in self.book.orders if order.agent_id == agent_id),
            key=lambda order: order.sequence,
        )

    # Envio e cancelamento
    def place_order(
        self,
        agent_id: str,
        side: Side | str,
        price: int,
        quantity: int,
        *,
        timestamp: int = 0,
        _market: bool = False,
    ) -> Order:
        """Envia uma ordem limitada, reservando recursos do agente.

        Erros de validação e falta de recursos são levantados antes de a ordem
        entrar no livro. Autonegociação é rejeitada pelo livro e convertida em
        :class:`OrderRejectedError`, liberando integralmente a reserva.
        """
        agent = self.get_agent(agent_id)
        try:
            side = coerce_side(side)
            price = positive_int(price, "Preço")
            quantity = positive_int(quantity, "Quantidade")
            timestamp = positive_int(timestamp, "Timestamp", allow_zero=True)
        except InvalidOrderError:
            agent.orders_attempted += 1
            agent.orders_rejected += 1
            raise

        agent.orders_attempted += 1
        reserved_cash = 0
        reserved_inventory = 0
        if side is Side.BUY:
            required = price * quantity
            if agent.available_cash < required:
                agent.orders_rejected += 1
                raise InsufficientCashError(
                    f"Caixa insuficiente: necessário {required}, disponível {agent.available_cash}."
                )
            reserved_cash = required
            agent.reserved_cash += reserved_cash
        else:
            if agent.available_inventory < quantity:
                agent.orders_rejected += 1
                raise InsufficientInventoryError(
                    f"Estoque insuficiente: necessário {quantity}, disponível {agent.available_inventory}."
                )
            reserved_inventory = quantity
            agent.reserved_inventory += reserved_inventory

        try:
            trades_before = len(self.book.trades)
            pre_mid = self.book.mid_price
            order = self.book.place_limit_order(
                agent_id=agent_id,
                side=side,
                price=price,
                quantity=quantity,
                timestamp=timestamp,
                _market=_market,
            )
        except Exception:
            self._release_reservation(agent, side, price, quantity)
            agent.orders_rejected += 1
            raise

        if order.status is OrderStatus.REJECTED:
            self._release_reservation(agent, side, price, quantity)
            agent.orders_rejected += 1
            raise OrderRejectedError(order.reason or "ordem rejeitada", order=order)

        fills = self.book.trades[trades_before:]
        self._settle_trades(fills)
        if order.status is OrderStatus.CANCELED:
            self._release_reservation(agent, side, price, order.remaining_quantity)
        self._assert_agent_invariants(agent)
        if fills:
            volume = sum(t.quantity for t in fills)
            vwap = sum(t.notional for t in fills) / volume
            sign = 1 if side is Side.BUY else -1
            post_mid = self.book.mid_price
            self.execution_records.append(
                {
                    "timestamp": timestamp,
                    "order_id": order.order_id,
                    "quantity": volume,
                    "vwap": vwap,
                    "pre_mid": pre_mid,
                    "post_mid": post_mid,
                    "effective_cost_ticks": sign * (vwap - pre_mid) if pre_mid is not None else None,
                    "immediate_impact_ticks": sign * (post_mid - pre_mid)
                    if pre_mid is not None and post_mid is not None
                    else None,
                }
            )
        return order

    def place_market_order(self, agent_id, side, quantity, *, timestamp=0, protection_price=None) -> Order:
        price = self.book.market_protection(side) if protection_price is None else protection_price
        return self.place_order(agent_id, side, price, quantity, timestamp=timestamp, _market=True)

    def _settle_trades(self, trades: list[Trade]) -> None:
        for trade in trades:
            buyer = self.get_agent(trade.buyer_agent_id)
            seller = self.get_agent(trade.seller_agent_id)
            buy_order = self.book.get_order(trade.buy_order_id)
            self.book.get_order(trade.sell_order_id)

            buyer_reserved_release = buy_order.price * trade.quantity
            if buyer.reserved_cash < buyer_reserved_release:
                raise ExchangeInvariantError("Reserva de caixa do comprador insuficiente na liquidação.")
            if seller.reserved_inventory < trade.quantity:
                raise ExchangeInvariantError("Reserva de estoque do vendedor insuficiente na liquidação.")
            if buyer.cash < trade.notional:
                raise ExchangeInvariantError("Caixa do comprador insuficiente na liquidação.")
            if seller.inventory < trade.quantity:
                raise ExchangeInvariantError("Estoque do vendedor insuficiente na liquidação.")

            buyer.reserved_cash -= buyer_reserved_release
            buyer.cash -= trade.notional
            buyer.inventory += trade.quantity
            seller.reserved_inventory -= trade.quantity
            seller.inventory -= trade.quantity
            seller.cash += trade.notional

            buyer.record_fill(
                trade=trade,
                side=Side.BUY,
                order_id=trade.buy_order_id,
                cash_after=buyer.cash,
                inventory_after=buyer.inventory,
            )
            seller.record_fill(
                trade=trade,
                side=Side.SELL,
                order_id=trade.sell_order_id,
                cash_after=seller.cash,
                inventory_after=seller.inventory,
            )
            self._assert_agent_invariants(buyer)
            self._assert_agent_invariants(seller)

    def cancel_order(self, agent_id: str, order_id: str, *, timestamp: int | None = None) -> Order:
        agent = self.get_agent(agent_id)
        try:
            order = self.book.get_order(order_id)
        except OrderBookError as exc:
            raise ExchangeError(str(exc)) from exc
        if order.agent_id != agent_id:
            raise ExchangeError(f"A ordem {order_id} não pertence ao agente.")
        if not order.is_active:
            raise ExchangeError(f"A ordem {order_id} não está ativa.")
        remaining = order.remaining_quantity
        try:
            order = self.book.cancel_order(order_id, agent_id=agent_id, timestamp=timestamp)
        except OrderBookError as exc:
            raise ExchangeError(str(exc)) from exc
        if order.side is Side.BUY:
            agent.reserved_cash -= order.price * remaining
            if agent.reserved_cash < 0:
                raise ExchangeInvariantError("Reserva de caixa negativa no cancelamento.")
        else:
            agent.reserved_inventory -= remaining
            if agent.reserved_inventory < 0:
                raise ExchangeInvariantError("Reserva de estoque negativa no cancelamento.")
        return order

    def cancel_all_orders(self, agent_id: str) -> list[Order]:
        canceled: list[Order] = []
        for order in self.get_open_orders(agent_id):
            canceled.append(self.cancel_order(agent_id, order.order_id))
        return canceled

    # Reservas e invariantes
    @staticmethod
    def _release_reservation(agent: Agent, side: Side, price: int, quantity: int) -> None:
        if side is Side.BUY:
            agent.reserved_cash -= price * quantity
            if agent.reserved_cash < 0:
                raise ExchangeInvariantError("Liberação excedeu reserva de caixa.")
        else:
            agent.reserved_inventory -= quantity
            if agent.reserved_inventory < 0:
                raise ExchangeInvariantError("Liberação excedeu reserva de estoque.")

    @staticmethod
    def _assert_agent_invariants(agent: Agent) -> None:
        if agent.cash < 0:
            raise ExchangeInvariantError(f"Caixa negativo para {agent.agent_id}.")
        if agent.inventory < 0:
            raise ExchangeInvariantError(f"Estoque negativo para {agent.agent_id}.")
        if agent.reserved_cash < 0 or agent.reserved_cash > agent.cash:
            raise ExchangeInvariantError(f"Reserva de caixa inválida para {agent.agent_id}.")
        if agent.reserved_inventory < 0 or agent.reserved_inventory > agent.inventory:
            raise ExchangeInvariantError(f"Reserva de estoque inválida para {agent.agent_id}.")

    def total_cash(self) -> int:
        return sum(agent.cash for agent in self.agents.values())

    def total_inventory(self) -> int:
        return sum(agent.inventory for agent in self.agents.values())

    def total_reserved_cash(self) -> int:
        return sum(agent.reserved_cash for agent in self.agents.values())

    def check_global_invariants(self) -> None:
        if self.total_cash() != self._initial_cash or self.total_inventory() != self._initial_inventory:
            raise ExchangeInvariantError("Conservação global de caixa/ações violada.")
        for agent in self.agents.values():
            self._assert_agent_invariants(agent)
        self.book.check_invariants()
        expected_cash = {a.agent_id: a.initial_cash for a in self.agents.values()}
        expected_inventory = {a.agent_id: a.initial_inventory for a in self.agents.values()}
        for trade in self.trades:
            expected_cash[trade.buyer_agent_id] -= trade.notional
            expected_cash[trade.seller_agent_id] += trade.notional
            expected_inventory[trade.buyer_agent_id] += trade.quantity
            expected_inventory[trade.seller_agent_id] -= trade.quantity
        reserved_cash = dict.fromkeys(self.agents, 0)
        reserved_inventory = dict.fromkeys(self.agents, 0)
        unknown_agent = False
        for order in self.book.active_orders:
            if order.agent_id not in self.agents:
                unknown_agent = True
                continue
            if order.side is Side.BUY:
                reserved_cash[order.agent_id] += order.price * order.remaining_quantity
            else:
                reserved_inventory[order.agent_id] += order.remaining_quantity
        for agent in self.agents.values():
            if (
                agent.cash != expected_cash[agent.agent_id]
                or agent.inventory != expected_inventory[agent.agent_id]
            ):
                raise ExchangeInvariantError("Carteira não reconcilia com os trades.")
            if agent.reserved_cash != reserved_cash[agent.agent_id]:
                raise ExchangeInvariantError(
                    f"Reserva de caixa de {agent.agent_id} não corresponde às ordens abertas."
                )
            if agent.reserved_inventory != reserved_inventory[agent.agent_id]:
                raise ExchangeInvariantError(
                    f"Reserva de estoque de {agent.agent_id} não corresponde às ordens abertas."
                )
        if unknown_agent:
            raise ExchangeInvariantError("Ordem de agente desconhecido.")

    # Compatibilidade com nomes usuais da API.
    submit_order = place_order
