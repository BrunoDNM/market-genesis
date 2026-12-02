"""Motor de simulação por eventos discretos."""

from __future__ import annotations

import heapq
import copy
import math
import random
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from numbers import Integral

from .agents import (
    Agent,
    CancelOrderIntent,
    MarketContext,
    PlaceOrderIntent,
    build_agent,
)
from .exchange import Exchange, ExchangeError
from .order_book import InvalidOrderError


class SimulationStateError(RuntimeError):
    """Operação incompatível com o estado atual da simulação."""


class SimulationStatus:
    """Estados possíveis do loop de eventos."""

    READY = "ready"
    RUNNING = "running"
    PAUSED = "paused"
    FINISHED = "finished"


def _as_int(value: object, field_name: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, Integral):
        raise ValueError(f"{field_name} deve ser um inteiro.")
    value = int(value)
    if value < minimum:
        raise ValueError(f"{field_name} deve ser >= {minimum}.")
    return value


@dataclass(frozen=True)
class SimulationConfig:
    """Parâmetros completos de uma sessão reproduzível."""

    seed: int = 42
    initial_fundamental_price: int = 100
    total_events: int = 1000
    initial_cash: int = 50_000
    initial_inventory: int = 500
    num_random_traders: int = 4
    num_fundamentalists: int = 3
    num_trend_followers: int = 3
    num_zi_traders: int = 0
    num_noise_traders: int = 0
    num_market_makers: int = 0
    engine: str = "python"
    send_latency: int = 0
    cancel_latency: int = 0
    max_time: int | None = None
    shocks: tuple[tuple[int, int], ...] = ()
    activity_rates: dict[str, float] = field(default_factory=dict)
    fundamental_mean_reversion: float = 0.02
    fundamental_volatility: float = 1.4
    agent_params: dict[str, dict] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if isinstance(self.seed, bool) or not isinstance(self.seed, Integral):
            raise ValueError("A semente deve ser um inteiro.")
        for field_name, minimum in (
            ("initial_fundamental_price", 1),
            ("total_events", 1),
            ("initial_cash", 1),
            ("initial_inventory", 1),
            ("num_random_traders", 0),
            ("num_fundamentalists", 0),
            ("num_trend_followers", 0),
            ("num_zi_traders", 0),
            ("num_noise_traders", 0),
            ("num_market_makers", 0),
            ("send_latency", 0),
            ("cancel_latency", 0),
        ):
            _as_int(getattr(self, field_name), field_name, minimum=minimum)
        if self.num_agents == 0:
            raise ValueError("A simulação precisa de pelo menos um agente.")
        for field_name in ("fundamental_mean_reversion", "fundamental_volatility"):
            raw = getattr(self, field_name)
            if not isinstance(raw, (int, float)) or isinstance(raw, bool):
                raise ValueError(f"{field_name} deve ser numérico.")
            if not math.isfinite(raw) or float(raw) < 0:
                raise ValueError(f"{field_name} não pode ser negativo.")
        if float(self.fundamental_mean_reversion) > 1:
            raise ValueError("A reversão à média deve estar entre 0 e 1.")
        if not isinstance(self.agent_params, dict):
            raise ValueError("agent_params deve ser um dicionário por tipo de agente.")
        from .agents import AGENT_TYPES

        valid_types = set(AGENT_TYPES)
        if self.engine not in {"python", "ocaml", "rust"}:
            raise ValueError("engine deve ser python ou ocaml (rust é um alias legado)")
        if self.max_time is not None:
            _as_int(self.max_time, "max_time", minimum=1)
        normalized = []
        for time, delta in self.shocks:
            _as_int(time, "shock time", minimum=1)
            if isinstance(delta, bool) or not isinstance(delta, Integral):
                raise ValueError("shock delta deve ser inteiro")
            normalized.append((int(time), int(delta)))
        object.__setattr__(self, "shocks", tuple(sorted(normalized)))
        for kind, rate in self.activity_rates.items():
            if (
                kind not in valid_types
                or isinstance(rate, bool)
                or not isinstance(rate, (int, float))
                or not math.isfinite(rate)
                or rate <= 0
            ):
                raise ValueError("activity_rates exige tipos válidos e taxas positivas finitas")
        object.__setattr__(self, "activity_rates", dict(self.activity_rates))
        for agent_type, params in self.agent_params.items():
            if agent_type not in valid_types:
                raise ValueError(f"Tipo de agente desconhecido em agent_params: {agent_type}")
            if not isinstance(params, dict):
                raise ValueError(f"Parâmetros de {agent_type} devem ser um dicionário.")
            AGENT_TYPES[agent_type]("validate", cash=0, inventory=0, rng_seed=0, params=params)
        object.__setattr__(
            self,
            "agent_params",
            {agent_type: dict(params) for agent_type, params in self.agent_params.items()},
        )

    @property
    def num_agents(self) -> int:
        return (
            self.num_random_traders
            + self.num_fundamentalists
            + self.num_trend_followers
            + self.num_zi_traders
            + self.num_noise_traders
            + self.num_market_makers
        )

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(order=True)
class ScheduledEvent:
    time: int
    sequence: int
    agent_id: str = field(compare=False)
    payload: object = field(default=None, compare=False)


class Simulation:
    """Loop de eventos, agentes, livro e histórico de mercado.

    Cada evento é a decisão de um agente, agendada em uma fila de prioridade
    com tempo inteiro. A semente controla a agenda, o processo fundamental e
    os geradores aleatórios individuais dos agentes.
    """

    def __init__(self, config: SimulationConfig | None = None) -> None:
        self.config = copy.deepcopy(config or SimulationConfig())
        self.session_id = f"MG-{uuid.uuid4().hex[:12].upper()}"
        self.created_at = datetime.now(timezone.utc).isoformat()
        self._initialize_state()

    # Inicialização e controle
    def _initialize_state(self) -> None:
        from .backends import create_book

        self.exchange = Exchange(create_book(self.config.engine))
        self.agents: list[Agent] = []
        self._build_agents()

        seed_label = str(int(self.config.seed))
        self._fundamental_rng = random.Random(f"market-genesis:{seed_label}:fundamental")
        self._agent_event_rng = {
            a.agent_id: random.Random(f"{seed_label}:schedule:{a.agent_id}") for a in self.agents
        }
        self._fundamental_time = 0
        self._event_heap: list[ScheduledEvent] = []
        self._event_sequence = 0
        self.fundamental_anchor = self.config.initial_fundamental_price
        self.fundamental_price = self.config.initial_fundamental_price
        self.event_count = 0
        self.current_time = 0
        self.status = SimulationStatus.READY
        self.market_history: list[dict] = []
        self.equity_history: list[dict] = []
        self.rejections: list[dict] = []
        self.orders_submitted = 0
        self.orders_rejected = 0
        self.orders_canceled = 0
        self.events_without_action = 0
        self._initial_total_cash = self.exchange.total_cash()
        self._initial_total_inventory = self.exchange.total_inventory()

        for agent in self.agents:
            self._schedule_agent(agent.agent_id, after_time=0, initial=True)
        self._record_snapshot()

    def _build_agents(self) -> None:
        groups = (
            ("zi", self.config.num_zi_traders, "ZI"),
            ("noise", self.config.num_noise_traders, "NOI"),
            ("market_maker", self.config.num_market_makers, "MM"),
            ("random", self.config.num_random_traders, "RT"),
            ("fundamentalist", self.config.num_fundamentalists, "FND"),
            ("trend", self.config.num_trend_followers, "TRF"),
        )
        for agent_type, count, prefix in groups:
            for local_index in range(1, int(count) + 1):
                agent_id = f"{prefix}-{local_index:02d}"
                rng_seed = f"{self.config.seed}:behavior:{agent_id}"
                agent = build_agent(
                    agent_type,
                    agent_id,
                    cash=self.config.initial_cash,
                    inventory=self.config.initial_inventory,
                    rng_seed=rng_seed,
                    params=self.config.agent_params.get(agent_type),
                )
                self.exchange.register_agent(agent)
                self.agents.append(agent)

    def _schedule_agent(self, agent_id: str, *, after_time: int, initial: bool = False) -> None:
        agent = self.exchange.get_agent(agent_id)
        rate = self.config.activity_rates.get(agent.agent_type, 1.0)
        delay = max(1, round(self._agent_event_rng[agent_id].randint(1, 5) / rate))
        self._event_sequence += 1
        event = ScheduledEvent(
            time=max(0, after_time) + delay,
            sequence=self._event_sequence,
            agent_id=agent_id,
        )
        heapq.heappush(self._event_heap, event)

    def start(self) -> str:
        if self.status == SimulationStatus.READY:
            self.status = SimulationStatus.RUNNING
        return self.status

    def pause(self) -> bool:
        if self.status == SimulationStatus.RUNNING:
            self.status = SimulationStatus.PAUSED
            return True
        return False

    def resume(self) -> bool:
        if self.status == SimulationStatus.PAUSED:
            self.status = SimulationStatus.RUNNING
            return True
        return False

    @property
    def remaining_events(self) -> int:
        return max(0, self.config.total_events - self.event_count)

    @property
    def progress(self) -> float:
        if self.config.max_time is not None:
            return min(1.0, self.current_time / self.config.max_time)
        return self.event_count / self.config.total_events

    @property
    def is_finished(self) -> bool:
        return self.status == SimulationStatus.FINISHED or self.remaining_events == 0

    # Execução
    def run_events(self, number_of_events: int) -> int:
        """Processa até ``number_of_events`` eventos; pausa deve ser retomada."""
        number_of_events = _as_int(number_of_events, "number_of_events", minimum=0)
        if number_of_events == 0 or self.is_finished:
            if self.remaining_events == 0 and self.status is not SimulationStatus.FINISHED:
                self.status = SimulationStatus.FINISHED
            return 0
        if self.status == SimulationStatus.PAUSED:
            raise SimulationStateError("A simulação está pausada. Retome para avançar.")
        if self.status == SimulationStatus.READY:
            self.start()

        processed = 0
        for _ in range(min(number_of_events, self.remaining_events)):
            if not self._event_heap:
                raise SimulationStateError("Fila de eventos vazia antes do fim.")
            event = heapq.heappop(self._event_heap)
            if self.config.max_time is not None and event.time > self.config.max_time:
                self.current_time = self.config.max_time
                self._advance_fundamental()
                self._record_snapshot()
                self.status = SimulationStatus.FINISHED
                break
            self.current_time = event.time
            self._advance_fundamental()
            agent = self.exchange.get_agent(event.agent_id)
            if event.payload is not None:
                self._execute_decision(agent, event.payload)
            else:
                decision = agent.decide(self._build_context(), self.exchange.get_open_orders(agent.agent_id))
                decisions = decision if isinstance(decision, tuple) else (decision,)
                for action in decisions:
                    latency = (
                        self.config.cancel_latency
                        if isinstance(action, CancelOrderIntent)
                        else self.config.send_latency
                    )
                    if action is not None and latency:
                        self._event_sequence += 1
                        heapq.heappush(
                            self._event_heap,
                            ScheduledEvent(
                                self.current_time + latency, self._event_sequence, agent.agent_id, action
                            ),
                        )
                    else:
                        self._execute_decision(agent, action)
                self._schedule_agent(agent.agent_id, after_time=self.current_time)
            self.event_count += 1
            self._record_snapshot()
            processed += 1

        if self.remaining_events == 0 or self.status == SimulationStatus.FINISHED:
            self.status = SimulationStatus.FINISHED
        else:
            self.status = SimulationStatus.RUNNING
        self.exchange.check_global_invariants()
        return processed

    def run_to_end(self) -> int:
        if self.status == SimulationStatus.READY:
            self.start()
        elif self.status == SimulationStatus.PAUSED:
            self.resume()
        return self.run_events(self.remaining_events)

    def step(self) -> bool:
        """Avança um evento quando a simulação está em execução."""
        processed = self.run_events(1)
        return processed == 1

    def restart(self) -> None:
        """Reinicia a mesma configuração/semente em uma nova sessão."""
        self.session_id = f"MG-{uuid.uuid4().hex[:12].upper()}"
        self.created_at = datetime.now(timezone.utc).isoformat()
        self._initialize_state()

    def _build_context(self) -> MarketContext:
        book = self.exchange.book
        return MarketContext(
            event_index=self.event_count + 1,
            time=self.current_time,
            fundamental_price=self.fundamental_price,
            best_bid=book.best_bid,
            best_ask=book.best_ask,
            last_price=book.last_trade_price,
            recent_prices=self.exchange.recent_trade_prices(
                max([24] + [int(a.params.get("lookback", 0)) for a in self.agents])
            ),
        )

    def _execute_decision(self, agent: Agent, decision) -> None:
        if decision is None:
            self.events_without_action += 1
            return
        if isinstance(decision, CancelOrderIntent):
            try:
                self.exchange.cancel_order(agent.agent_id, decision.order_id, timestamp=self.current_time)
                self.orders_canceled += 1
            except ExchangeError as exc:
                self.orders_rejected += 1
                self._record_rejection(agent, decision, str(exc))
            return
        if isinstance(decision, PlaceOrderIntent):
            try:
                submit = (
                    self.exchange.place_market_order
                    if decision.order_type == "market"
                    else self.exchange.place_order
                )
                args = (
                    (decision.quantity,)
                    if decision.order_type == "market"
                    else (decision.price, decision.quantity)
                )
                submit(
                    agent.agent_id,
                    decision.side,
                    *args,
                    timestamp=self.current_time,
                    **({"protection_price": decision.price} if decision.order_type == "market" else {}),
                )
                self.orders_submitted += 1
            except (ExchangeError, InvalidOrderError) as exc:
                self.orders_rejected += 1
                self._record_rejection(agent, decision, str(exc))
            return
        self.events_without_action += 1

    def _record_rejection(self, agent: Agent, decision, reason: str) -> None:
        payload = {
            "event_index": self.event_count + 1,
            "time": self.current_time,
            "agent_id": agent.agent_id,
            "agent_type": agent.agent_type,
            "reason": reason,
        }
        if isinstance(decision, PlaceOrderIntent):
            payload.update(
                {
                    "side": decision.side.value,
                    "price": decision.price,
                    "quantity": decision.quantity,
                }
            )
        elif isinstance(decision, CancelOrderIntent):
            payload["order_id"] = decision.order_id
        self.rejections.append(payload)

    def _advance_fundamental(self) -> None:
        while self._fundamental_time < self.current_time:
            self._fundamental_time += 1
            shock = self._fundamental_rng.gauss(0.0, float(self.config.fundamental_volatility))
            jump = sum(delta for time, delta in self.config.shocks if time == self._fundamental_time)
            reversion = self.config.fundamental_mean_reversion * (
                self.fundamental_anchor - self.fundamental_price
            )
            self.fundamental_anchor = max(1, self.fundamental_anchor + jump)
            self.fundamental_price = max(1, round(self.fundamental_price + jump + reversion + shock))

    @property
    def mark_price_x2(self) -> int:
        book = self.exchange.book
        if book.best_bid is not None and book.best_ask is not None:
            return book.best_bid + book.best_ask
        if self.exchange.book.last_trade_price is not None:
            return 2 * self.exchange.book.last_trade_price
        return 2 * self.fundamental_price

    @property
    def mark_price(self) -> float:
        return self.mark_price_x2 / 2

    # Histórico e resumos
    def _record_snapshot(self) -> None:
        book = self.exchange.book
        mark = self.mark_price
        mark_x2 = self.mark_price_x2
        depth = book.depth(2**31 - 1)
        bid_depth = sum(r["quantity"] for r in depth if r["side"] == "buy")
        ask_depth = sum(r["quantity"] for r in depth if r["side"] == "sell")
        self.market_history.append(
            {
                "event_index": self.event_count,
                "time": self.current_time,
                "fundamental_price": self.fundamental_price,
                "best_bid": book.best_bid,
                "best_ask": book.best_ask,
                "spread": book.spread,
                "mid_price": book.mid_price,
                "last_price": book.last_trade_price,
                "mark_price": mark,
                "volume": self.total_volume,
                "trade_count": self.trade_count,
                "bid_depth": bid_depth,
                "ask_depth": ask_depth,
                "imbalance": (bid_depth - ask_depth) / (bid_depth + ask_depth)
                if bid_depth + ask_depth
                else None,
            }
        )
        for agent in self.agents:
            self.equity_history.append(
                {
                    "event_index": self.event_count,
                    "time": self.current_time,
                    "agent_id": agent.agent_id,
                    "agent_type": agent.agent_type,
                    "cash": agent.cash,
                    "inventory": agent.inventory,
                    "equity": agent.equity(mark),
                    "equity_x2": agent.equity_in_half_ticks(mark_x2),
                    "insolvent": agent.equity(mark) <= 0,
                    "inactive_capital": agent.available_cash < mark and agent.available_inventory == 0,
                    "mark_price": mark,
                }
            )

    @property
    def trades(self):
        return self.exchange.book.trades

    @property
    def trade_count(self) -> int:
        return len(self.exchange.book.trades)

    @property
    def total_volume(self) -> int:
        return self.exchange.total_volume

    @property
    def total_cash(self) -> int:
        return self.exchange.total_cash()

    @property
    def total_inventory(self) -> int:
        return self.exchange.total_inventory()

    @property
    def initial_total_cash(self) -> int:
        return self._initial_total_cash

    @property
    def initial_total_inventory(self) -> int:
        return self._initial_total_inventory

    @property
    def current_spread(self) -> int | None:
        return self.exchange.spread

    @property
    def session_summary(self) -> dict:
        book = self.exchange.book
        return {
            "session_id": self.session_id,
            "created_at": self.created_at,
            "seed": int(self.config.seed),
            "status": self.status,
            "event_count": self.event_count,
            "total_events": self.config.total_events,
            "agents": len(self.agents),
            "fundamental_anchor": self.fundamental_anchor,
            "fundamental_price": self.fundamental_price,
            "last_price": book.last_trade_price,
            "best_bid": book.best_bid,
            "best_ask": book.best_ask,
            "spread": book.spread,
            "trade_count": self.trade_count,
            "total_volume": self.total_volume,
            "active_orders": len(book.active_orders),
            "orders_submitted": self.orders_submitted,
            "orders_rejected": self.orders_rejected,
            "orders_canceled": self.orders_canceled,
            "total_cash": self.total_cash,
            "total_inventory": self.total_inventory,
            "initial_total_cash": self.initial_total_cash,
            "initial_total_inventory": self.initial_total_inventory,
        }

    def export_trades_csv(self) -> str:
        from .metrics import trades_to_csv

        return trades_to_csv(self)

    def export_results_csv(self) -> str:
        from .metrics import results_to_csv

        return results_to_csv(self)
