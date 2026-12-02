"""Agentes simulados e estratégias de negociação.

As decisões retornam intenções puras (colocar ou cancelar ordem). O motor da
simulação é quem interage com a exchange, mantendo as estratégias fáceis de
testar e determinísticas para uma mesma semente.
"""

from __future__ import annotations

import random
import math
from dataclasses import dataclass
from numbers import Integral
from typing import Sequence

from .order_book import Order, Side, Trade


@dataclass(frozen=True)
class MarketContext:
    """Visão imutável do mercado no instante de uma decisão."""

    event_index: int
    time: int
    fundamental_price: int
    best_bid: int | None
    best_ask: int | None
    last_price: int | None
    recent_prices: tuple[int, ...]

    @property
    def mid_price(self) -> float | None:
        if self.best_bid is None or self.best_ask is None:
            return None
        return (self.best_bid + self.best_ask) / 2

    @property
    def reference_price(self) -> float:
        if self.mid_price is not None:
            return self.mid_price
        if self.last_price is not None:
            return float(self.last_price)
        return float(self.fundamental_price)


@dataclass(frozen=True)
class PlaceOrderIntent:
    side: Side
    price: int
    quantity: int
    order_type: str = "limit"


@dataclass(frozen=True)
class CancelOrderIntent:
    order_id: str


AgentDecision = PlaceOrderIntent | CancelOrderIntent | None


class Agent:
    """Carteira e estado comum a todos os tipos de agente."""

    agent_type = "base"
    type_label = "Agente"
    default_params: dict = {}

    def __init__(
        self,
        agent_id: str,
        *,
        cash: int,
        inventory: int,
        rng_seed: int,
        params: dict | None = None,
    ) -> None:
        if not isinstance(agent_id, str) or not agent_id.strip():
            raise ValueError("agent_id é obrigatório.")
        if isinstance(cash, bool) or not isinstance(cash, Integral):
            raise ValueError("O caixa inicial deve ser inteiro.")
        if isinstance(inventory, bool) or not isinstance(inventory, Integral):
            raise ValueError("O estoque inicial deve ser inteiro.")
        self.agent_id = agent_id.strip()
        self.cash = int(cash)
        self.inventory = int(inventory)
        if self.cash < 0 or self.inventory < 0:
            raise ValueError("Caixa e estoque não podem ser negativos.")
        self.initial_cash = self.cash
        self.initial_inventory = self.inventory
        self.reserved_cash = 0
        self.reserved_inventory = 0
        self.params = {**self.default_params, **(params or {})}
        self._validate_params(params or {})
        self._rng = random.Random(rng_seed)
        self.trade_history: list[dict] = []
        self.orders_attempted = 0
        self.orders_rejected = 0

    def _validate_params(self, supplied: dict) -> None:
        if set(supplied) - set(self.default_params):
            raise ValueError(f"Parâmetro desconhecido: {set(supplied) - set(self.default_params)}")
        for name, value in self.params.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"Parâmetro não finito/numérico: {name}")
            if name.endswith("probability"):
                if not 0 <= value <= 1:
                    raise ValueError(f"Probabilidade fora de [0,1]: {name}")
            elif name in {
                "min_order_quantity",
                "max_order_quantity",
                "max_open_orders",
                "lookback",
                "half_spread",
                "quote_quantity",
            }:
                if not isinstance(value, int) or value < 1:
                    raise ValueError(f"Inteiro positivo obrigatório: {name}")
            elif name in {"price_offset_ticks", "min_edge_ticks", "min_momentum_ticks", "target_inventory"}:
                if not isinstance(value, int) or value < 0:
                    raise ValueError(f"Inteiro não negativo obrigatório: {name}")
            elif value < 0:
                raise ValueError(f"Parâmetro negativo: {name}")
        if self.params.get("min_order_quantity", 1) > self.params.get("max_order_quantity", 2**31 - 1):
            raise ValueError("min_order_quantity > max_order_quantity")

    # Carteira e histórico
    @property
    def available_cash(self) -> int:
        return self.cash - self.reserved_cash

    @property
    def available_inventory(self) -> int:
        return self.inventory - self.reserved_inventory

    @property
    def trade_count(self) -> int:
        return len(self.trade_history)

    @property
    def volume_traded(self) -> int:
        return sum(item["quantity"] for item in self.trade_history)

    def equity(self, mark_price: float) -> float:
        return self.cash + self.inventory * mark_price

    def equity_in_half_ticks(self, mark_price_x2: int) -> int:
        """Exact marked wealth, even when the midpoint is a half tick."""
        return 2 * self.cash + self.inventory * mark_price_x2

    def record_fill(
        self,
        *,
        trade: Trade,
        side: Side,
        order_id: str,
        cash_after: int,
        inventory_after: int,
    ) -> None:
        """Registra a ponta da negociação que pertence a este agente."""
        if self.cash < 0 or self.inventory < 0:
            raise ValueError("Carteira negativa detectada antes do registro.")
        self.trade_history.append(
            {
                "trade_id": trade.trade_id,
                "timestamp": trade.timestamp,
                "order_id": order_id,
                "side": side.value,
                "price": trade.price,
                "quantity": trade.quantity,
                "notional": trade.notional,
                "counterparty_agent_id": (
                    trade.seller_agent_id if side is Side.BUY else trade.buyer_agent_id
                ),
                "cash_after": cash_after,
                "inventory_after": inventory_after,
            }
        )

    def to_dict(self, mark_price: float | None = None) -> dict:
        result = {
            "agent_id": self.agent_id,
            "agent_type": self.agent_type,
            "type_label": self.type_label,
            "cash": self.cash,
            "reserved_cash": self.reserved_cash,
            "available_cash": self.available_cash,
            "inventory": self.inventory,
            "reserved_inventory": self.reserved_inventory,
            "available_inventory": self.available_inventory,
            "initial_cash": self.initial_cash,
            "initial_inventory": self.initial_inventory,
            "trade_count": self.trade_count,
            "volume_traded": self.volume_traded,
            "params": dict(self.params),
        }
        if mark_price is not None:
            result["equity"] = self.equity(mark_price)
            result["equity_x2"] = self.equity_in_half_ticks(round(2 * mark_price))
        return result

    # Estratégias
    def decide(
        self,
        context: MarketContext,
        open_orders: Sequence[Order],
    ) -> AgentDecision:
        raise NotImplementedError

    def _intent(self, side: Side, price: int, desired: int) -> PlaceOrderIntent | None:
        quantity = (
            self._affordable_quantity(price, desired)
            if side is Side.BUY
            else self._available_sell_quantity(desired)
        )
        return PlaceOrderIntent(side, price, quantity) if quantity is not None else None

    def _maybe_cancel(
        self,
        open_orders: Sequence[Order],
        *,
        max_open_orders: int,
        cancel_probability: float,
    ) -> CancelOrderIntent | None:
        if not open_orders:
            return None
        should_manage = len(open_orders) >= max_open_orders
        if not should_manage and self._rng.random() >= cancel_probability:
            return None
        oldest = min(open_orders, key=lambda order: order.sequence)
        return CancelOrderIntent(oldest.order_id)

    def _affordable_quantity(self, price: int, desired: int) -> int | None:
        if price <= 0:
            return None
        desired = max(1, int(desired))
        affordable = self.available_cash // price
        quantity = min(desired, affordable)
        return quantity if quantity > 0 else None

    def _available_sell_quantity(self, desired: int) -> int | None:
        desired = max(1, int(desired))
        quantity = min(desired, self.available_inventory)
        return quantity if quantity > 0 else None


class RandomTraderAgent(Agent):
    """Envia ordens aleatórias com limites configuráveis."""

    agent_type = "random"
    type_label = "Random Trader"
    default_params = {
        "min_order_quantity": 4,
        "max_order_quantity": 24,
        "buy_probability": 0.5,
        "aggressive_probability": 0.62,
        "cancel_probability": 0.045,
        "max_open_orders": 5,
        "price_offset_ticks": 2,
    }

    def decide(
        self,
        context: MarketContext,
        open_orders: Sequence[Order],
    ) -> AgentDecision:
        cancel = self._maybe_cancel(
            open_orders,
            max_open_orders=int(self.params["max_open_orders"]),
            cancel_probability=float(self.params["cancel_probability"]),
        )
        if cancel is not None:
            return cancel

        side = Side.BUY if self._rng.random() < float(self.params["buy_probability"]) else Side.SELL
        intent = self._order_for_side(side, context)
        if intent is not None:
            return intent
        return self._order_for_side(side.opposite, context)

    def _order_for_side(self, side: Side, context: MarketContext) -> PlaceOrderIntent | None:
        offset = int(self.params["price_offset_ticks"])
        reference = int(round(context.reference_price))
        aggressive = self._rng.random() < float(self.params["aggressive_probability"])
        lower_quantity = int(self.params["min_order_quantity"])
        upper_quantity = max(lower_quantity, int(self.params["max_order_quantity"]))

        if side is Side.BUY:
            if aggressive and context.best_ask is not None:
                price = context.best_ask
            elif not aggressive and context.best_bid is not None:
                price = context.best_bid - offset
            elif context.best_ask is not None:
                price = context.best_ask - offset
            else:
                price = reference - offset
            price = max(1, int(price))
            desired = self._rng.randint(lower_quantity, upper_quantity)
            quantity = self._affordable_quantity(price, desired)
            if quantity is None:
                return None
            return PlaceOrderIntent(Side.BUY, price, quantity)

        if aggressive and context.best_bid is not None:
            price = context.best_bid
        elif not aggressive and context.best_ask is not None:
            price = context.best_ask + offset
        elif context.best_bid is not None:
            price = context.best_bid + offset
        else:
            price = reference + offset
        price = max(1, int(price))
        desired = self._rng.randint(lower_quantity, upper_quantity)
        quantity = self._available_sell_quantity(desired)
        if quantity is None:
            return None
        return PlaceOrderIntent(Side.SELL, price, quantity)


class FundamentalistAgent(Agent):
    """Compra abaixo e vende acima do valor fundamental sintético."""

    agent_type = "fundamentalist"
    type_label = "Fundamentalist"
    default_params = {
        "min_edge_ticks": 1,
        "min_order_quantity": 4,
        "max_order_quantity": 28,
        "edge_quantity_factor": 4.0,
        "aggressive_probability": 0.85,
        "cancel_probability": 0.04,
        "max_open_orders": 4,
        "passive_quote_probability": 0.35,
    }

    def decide(
        self,
        context: MarketContext,
        open_orders: Sequence[Order],
    ) -> AgentDecision:
        cancel = self._maybe_cancel(
            open_orders,
            max_open_orders=int(self.params["max_open_orders"]),
            cancel_probability=float(self.params["cancel_probability"]),
        )
        if cancel is not None:
            return cancel

        market_reference = context.mid_price
        if market_reference is None:
            market_reference = (
                float(context.last_price)
                if context.last_price is not None
                else float(context.fundamental_price)
            )
        edge = context.fundamental_price - market_reference
        min_edge = int(self.params["min_edge_ticks"])

        if abs(edge) < min_edge:
            if self._rng.random() >= float(self.params["passive_quote_probability"]):
                return None
            side = Side.BUY if self._rng.random() < 0.5 else Side.SELL
            price = (
                max(1, context.fundamental_price - 1) if side is Side.BUY else context.fundamental_price + 1
            )
            desired = self._rng.randint(
                int(self.params["min_order_quantity"]),
                max(int(self.params["min_order_quantity"]), int(self.params["max_order_quantity"]) // 2),
            )
            return self._intent(side, price, desired)

        if edge > 0:
            side = Side.BUY
            if context.best_ask is not None and self._rng.random() < float(
                self.params["aggressive_probability"]
            ):
                price = min(context.fundamental_price, context.best_ask)
            else:
                price = max(1, context.fundamental_price - 1)
        else:
            side = Side.SELL
            if context.best_bid is not None and self._rng.random() < float(
                self.params["aggressive_probability"]
            ):
                price = max(context.fundamental_price, context.best_bid)
            else:
                price = context.fundamental_price + 1

        base_quantity = int(
            round(
                int(self.params["min_order_quantity"])
                + abs(edge) * float(self.params["edge_quantity_factor"])
            )
        )
        jitter = self._rng.randint(0, 4)
        desired = min(int(self.params["max_order_quantity"]), max(1, base_quantity + jitter))
        return self._intent(side, int(price), desired)


class TrendFollowerAgent(Agent):
    """Segue a direção dos preços recentes negociados."""

    agent_type = "trend"
    type_label = "Trend Follower"
    default_params = {
        "lookback": 12,
        "min_momentum_ticks": 1,
        "min_order_quantity": 4,
        "max_order_quantity": 26,
        "momentum_quantity_factor": 2.0,
        "cancel_probability": 0.04,
        "max_open_orders": 4,
    }

    def decide(
        self,
        context: MarketContext,
        open_orders: Sequence[Order],
    ) -> AgentDecision:
        cancel = self._maybe_cancel(
            open_orders,
            max_open_orders=int(self.params["max_open_orders"]),
            cancel_probability=float(self.params["cancel_probability"]),
        )
        if cancel is not None:
            return cancel

        lookback = int(self.params["lookback"])
        recent = context.recent_prices[-lookback:]
        if len(recent) < 3:
            # Sem histórico de preços, atua de forma passiva e pequena.
            side = Side.BUY if self._rng.random() < 0.5 else Side.SELL
            price = (
                max(1, context.fundamental_price - 2) if side is Side.BUY else context.fundamental_price + 2
            )
            return self._intent(side, price, int(self.params["min_order_quantity"]))

        momentum = recent[-1] - recent[0]
        threshold = int(self.params["min_momentum_ticks"])
        if abs(momentum) < threshold:
            return None

        side = Side.BUY if momentum > 0 else Side.SELL
        if side is Side.BUY and context.best_ask is not None:
            price = context.best_ask
        elif side is Side.SELL and context.best_bid is not None:
            price = context.best_bid
        else:
            reference = int(round(context.reference_price))
            price = reference + 1 if side is Side.BUY else max(1, reference - 1)

        desired = int(
            round(
                int(self.params["min_order_quantity"])
                + abs(momentum) * float(self.params["momentum_quantity_factor"])
            )
        )
        desired = min(int(self.params["max_order_quantity"]), max(1, desired))
        desired = min(int(self.params["max_order_quantity"]), desired + self._rng.randint(0, 3))
        return self._intent(side, max(1, int(price)), desired)


class ZeroIntelligenceAgent(RandomTraderAgent):
    """Bernoulli side, uniform quantity and uniform quote around market reference."""

    agent_type = "zi"
    type_label = "Zero Intelligence"
    default_params = {
        "min_order_quantity": 1,
        "max_order_quantity": 12,
        "buy_probability": 0.5,
        "price_offset_ticks": 5,
        "cancel_probability": 0.08,
        "max_open_orders": 5,
    }

    def _order_for_side(self, side, context):
        width = int(self.params["price_offset_ticks"])
        price = max(1, round(context.reference_price) + self._rng.randint(-width, width))
        desired = self._rng.randint(self.params["min_order_quantity"], self.params["max_order_quantity"])
        quantity = (
            self._affordable_quantity(price, desired)
            if side is Side.BUY
            else self._available_sell_quantity(desired)
        )
        return PlaceOrderIntent(side, price, quantity) if quantity else None


class NoiseTraderAgent(ZeroIntelligenceAgent):
    """Random signed liquidity demand and Gaussian price error; no trend signal."""

    agent_type = "noise"
    type_label = "Noise Trader"
    default_params = {**ZeroIntelligenceAgent.default_params, "noise_sigma": 4.0, "market_probability": 0.35}

    def _order_for_side(self, side, context):
        price = max(1, round(context.reference_price + self._rng.gauss(0, self.params["noise_sigma"])))
        desired = self._rng.randint(self.params["min_order_quantity"], self.params["max_order_quantity"])
        quantity = (
            self._affordable_quantity(price, desired)
            if side is Side.BUY
            else self._available_sell_quantity(desired)
        )
        kind = "market" if self._rng.random() < self.params["market_probability"] else "limit"
        return PlaceOrderIntent(side, price, quantity, kind) if quantity else None


class MarketMakerAgent(Agent):
    """Two-sided quotes around r=m-k(I-I*), with inventory skew and finite capital."""

    agent_type = "market_maker"
    type_label = "Market Maker"
    default_params = {"half_spread": 2, "quote_quantity": 10, "inventory_skew": 0.02, "target_inventory": 500}

    def decide(self, context, open_orders):
        actions = [CancelOrderIntent(o.order_id) for o in open_orders]
        reference = context.reference_price - self.params["inventory_skew"] * (
            self.inventory - self.params["target_inventory"]
        )
        bid = max(1, math.floor(reference - self.params["half_spread"]))
        ask = max(bid + 1, math.ceil(reference + self.params["half_spread"]))
        # Cancellations arrive independently; only currently available capital is used.
        buy = self._affordable_quantity(bid, self.params["quote_quantity"])
        sell = self._available_sell_quantity(self.params["quote_quantity"])
        if buy:
            actions.append(PlaceOrderIntent(Side.BUY, bid, buy))
        if sell:
            actions.append(PlaceOrderIntent(Side.SELL, ask, sell))
        return tuple(actions)


AGENT_TYPES: dict[str, type[Agent]] = {
    RandomTraderAgent.agent_type: RandomTraderAgent,
    FundamentalistAgent.agent_type: FundamentalistAgent,
    TrendFollowerAgent.agent_type: TrendFollowerAgent,
    ZeroIntelligenceAgent.agent_type: ZeroIntelligenceAgent,
    NoiseTraderAgent.agent_type: NoiseTraderAgent,
    MarketMakerAgent.agent_type: MarketMakerAgent,
}

AGENT_TYPE_LABELS = {agent_type: cls.type_label for agent_type, cls in AGENT_TYPES.items()}


def build_agent(
    agent_type: str,
    agent_id: str,
    *,
    cash: int,
    inventory: int,
    rng_seed: int,
    params: dict | None = None,
) -> Agent:
    """Fábrica usada pelo motor da simulação."""
    try:
        cls = AGENT_TYPES[agent_type]
    except KeyError as exc:
        raise ValueError(f"Tipo de agente desconhecido: {agent_type}") from exc
    return cls(
        agent_id,
        cash=cash,
        inventory=inventory,
        rng_seed=rng_seed,
        params=params,
    )
