import random
from dataclasses import replace

import numpy as np
import pytest

from src.agents import FundamentalistAgent, MarketContext, TrendFollowerAgent, ZeroIntelligenceAgent
from src.backends import OcamlOrderBook, create_book
from src.exchange import Exchange, ExchangeError, ExchangeInvariantError
from src.order_book import InvalidOrderError, OrderBook, OrderStatus, Side
from src.research_metrics import autocorrelation, paired_effect, sampled_market, summarize, sweep_impact
from src.simulation import Simulation, SimulationConfig


@pytest.fixture(params=["python", "ocaml"])
def book(request):
    return create_book(request.param)


def signature(book):
    return (
        [o.to_dict() for o in book.orders],
        [t.to_dict() for t in book.trades],
        book.events,
        book.depth(100),
        book.volume,
    )


def test_ioc_sweeps_fifo_and_releases_residual(book):
    exchange = Exchange(book)
    for name in ["b", "s1", "s2"]:
        exchange.register_agent(ZeroIntelligenceAgent(name, cash=10_000, inventory=100, rng_seed=1))
    exchange.place_order("s1", "sell", 100, 4)
    exchange.place_order("s2", "sell", 101, 6)
    order = exchange.place_market_order("b", "buy", 15)
    assert [(t.price, t.quantity) for t in exchange.trades] == [(100, 4), (101, 6)]
    assert order.status is OrderStatus.CANCELED
    assert order.remaining_quantity == 5
    assert exchange.agents["b"].reserved_cash == 0
    assert exchange.agents["b"].cash == 8994
    exchange.check_global_invariants()


def test_market_empty_protection_and_stp_atomic(book):
    empty = book.place_market_order("a", "buy", 10)
    assert empty.status is OrderStatus.CANCELED and not book.active_orders
    book.place_limit_order("other", "sell", 99, 1)
    book.place_limit_order("own", "sell", 100, 1)
    order = book.place_market_order("own", "buy", 2)
    assert order.status is OrderStatus.REJECTED and not book.trades
    book.place_market_order("b", "buy", 3, protection_price=99)
    assert len(book.trades) == 1 and book.best_ask == 100
    book.check_invariants()


@pytest.mark.parametrize("seed", range(8))
def test_randomized_python_ocaml_equivalence_after_every_command(seed):
    books = [OrderBook(), OcamlOrderBook()]
    rng = random.Random(seed)
    for time in range(350):
        active = books[0].get_open_orders()
        if active and rng.random() < 0.25:
            target = rng.choice(active)
            for b in books:
                b.cancel_order(target.order_id, agent_id=target.agent_id)
        else:
            agent, side = f"a{rng.randrange(6)}", rng.choice(["buy", "sell"])
            price, quantity, market = rng.randrange(90, 111), rng.randrange(1, 20), rng.random() < 0.25
            for b in books:
                b.place_limit_order(agent, side, price, quantity, timestamp=time, _market=market)
        for b in books:
            b.check_invariants()
        assert signature(books[0]) == signature(books[1])


@pytest.mark.parametrize("seed", range(4))
def test_randomized_exchange_conservation_and_rejections(book, seed):
    rng = random.Random(seed)
    ex = Exchange(book)
    for i in range(5):
        ex.register_agent(ZeroIntelligenceAgent(str(i), cash=1000, inventory=10, rng_seed=i))
    for t in range(150):
        who = str(rng.randrange(5))
        active = ex.get_open_orders(who)
        try:
            if active and rng.random() < 0.3:
                ex.cancel_order(who, rng.choice(active).order_id)
            else:
                ex.place_order(
                    who, rng.choice(["buy", "sell"]), rng.randrange(90, 111), rng.randrange(1, 8), timestamp=t
                )
        except ExchangeError:
            pass
        ex.check_global_invariants()


def test_global_conservation_detects_external_corruption():
    ex = Exchange()
    a = ZeroIntelligenceAgent("a", cash=1000, inventory=10, rng_seed=1)
    ex.register_agent(a)
    a.cash += 1
    with pytest.raises(ExchangeInvariantError, match="Conservação"):
        ex.check_global_invariants()
    with pytest.raises(ExchangeInvariantError):
        ex._release_reservation(a, Side.BUY, 10, 1)


@pytest.mark.parametrize("side", ["buy", "sell"])
def test_reconciliation_detects_offsetting_reservation_errors(book, side):
    exchange = Exchange(book)
    for name in ("a", "b"):
        exchange.register_agent(ZeroIntelligenceAgent(name, cash=1000, inventory=10, rng_seed=1))
        exchange.place_order(name, side, 100, 2)
    field = "reserved_cash" if side == "buy" else "reserved_inventory"
    setattr(exchange.agents["a"], field, getattr(exchange.agents["a"], field) + 1)
    setattr(exchange.agents["b"], field, getattr(exchange.agents["b"], field) - 1)
    with pytest.raises(ExchangeInvariantError, match="Reserva"):
        exchange.check_global_invariants()


def test_reconciliation_rejects_unregistered_order_owner(book):
    exchange = Exchange(book)
    book.place_limit_order("unknown", "buy", 1, 1)
    with pytest.raises(ExchangeInvariantError, match="desconhecido"):
        exchange.check_global_invariants()


def test_best_order_preserves_fifo_after_cancellation(book):
    book.place_limit_order("a", "buy", 99, 1)
    first = book.place_limit_order("a", "buy", 100, 2)
    second = book.place_limit_order("b", "buy", 100, 2)
    ask = book.place_limit_order("s", "sell", 101, 3)
    assert book.get_best_bid_order() is first
    assert book.get_best_ask_order() is ask
    book.cancel_order(first.order_id)
    assert book.get_best_bid_order() is second
    assert [o.sequence for o in book.get_open_orders("a")] == [1]


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -1, True])
def test_invalid_fundamental_parameters(bad):
    with pytest.raises(ValueError):
        SimulationConfig(fundamental_volatility=bad)


@pytest.mark.parametrize(
    "params",
    [
        {"buy_probability": 2},
        {"no_such_parameter": 1},
        {"min_order_quantity": 9, "max_order_quantity": 2},
        {"cancel_probability": float("nan")},
    ],
)
def test_invalid_strategy_parameters(params):
    with pytest.raises(ValueError):
        ZeroIntelligenceAgent("a", cash=1000, inventory=10, rng_seed=1, params=params)


def test_size_regressions_and_long_lookback():
    ctx = MarketContext(1, 1, 100, 99, 101, 100, tuple(range(80, 110)))
    trend = TrendFollowerAgent(
        "t",
        cash=100000,
        inventory=1000,
        rng_seed=1,
        params={"min_order_quantity": 4, "max_order_quantity": 4, "lookback": 30},
    )
    for _ in range(50):
        assert trend.decide(ctx, []).quantity <= 4
    fundamental = FundamentalistAgent(
        "f",
        cash=10000,
        inventory=100,
        rng_seed=1,
        params={"min_order_quantity": 4, "max_order_quantity": 4, "passive_quote_probability": 1},
    )
    assert fundamental.decide(ctx, []).quantity == 4
    sim = Simulation(SimulationConfig(agent_params={"trend": {"lookback": 40}}))
    sim.exchange.recent_trade_prices = lambda n: tuple(range(n))
    assert len(sim._build_context().recent_prices) == 40


def test_native_rejects_overflow_domain_atomically(book):
    for price, quantity in [(2**31, 1), (1, 2**31), (1.5, 1), (True, 1)]:
        with pytest.raises(InvalidOrderError):
            book.place_limit_order("a", "buy", price, quantity)
    assert not book.orders


def test_latency_shock_and_full_episode_equivalence():
    cfg = SimulationConfig(
        total_events=10000,
        max_time=80,
        send_latency=2,
        cancel_latency=4,
        num_zi_traders=4,
        num_noise_traders=2,
        num_market_makers=2,
        shocks=((40, -20),),
    )
    first, second = Simulation(cfg), Simulation(replace(cfg, engine="ocaml"))
    first.run_to_end()
    while not second.is_finished:
        second.run_events(13)
    assert first.current_time == second.current_time == 80
    assert signature(first.exchange.book) == signature(second.exchange.book)
    assert first.market_history == second.market_history
    assert first.equity_history == second.equity_history
    assert first.fundamental_anchor == 80
    assert summarize(first, 10) == summarize(second, 10)
    assert all(t.timestamp >= 3 for t in first.trades)


def test_exogenous_path_independent_of_population_activity():
    common = dict(total_events=100000, max_time=100, shocks=((50, -20),))
    a = Simulation(SimulationConfig(**common, num_zi_traders=1))
    b = Simulation(SimulationConfig(**common, num_zi_traders=20, activity_rates={"zi": 2}))
    a.run_to_end()
    b.run_to_end()
    assert a.fundamental_price == b.fundamental_price
    assert a.fundamental_anchor == b.fundamental_anchor


def test_metrics_known_values_and_missingness(book):
    book.place_limit_order("a", "buy", 99, 10)
    book.place_limit_order("b", "sell", 101, 3)
    book.place_limit_order("c", "sell", 103, 4)
    result = sweep_impact(book, "buy", 10)
    assert result["filled"] == 7 and result["unfilled"] == 3
    assert result["vwap"] == (101 * 3 + 103 * 4) / 7
    assert book.volume == 0
    assert autocorrelation([1, 1, 1, 1]) is None
    assert np.isclose(autocorrelation([1, 2, 3, 4]), 1)
    effect = paired_effect([1, 2, 3], [2, 3, 4], samples=100)
    assert effect["mean"] == effect["ci_low"] == effect["ci_high"] == 1
    assert effect["paired_dz"] is None
    sim = Simulation(
        SimulationConfig(
            num_random_traders=0, num_fundamentalists=0, num_trend_followers=0, num_zi_traders=1, max_time=20
        )
    )
    sim.run_to_end()
    assert summarize(sim)["volatility"] is None


def test_sampling_preserves_explicit_missing_quote_sides():
    sim = Simulation(SimulationConfig())
    sim.current_time = 3
    sim.market_history = [
        {"time": 0, "spread": None, "last_price": None},
        {"time": 1, "spread": 2, "last_price": 100},
        {"time": 2, "spread": None, "last_price": 100},
    ]
    sample = sampled_market(sim)
    assert sample.spread.notna().tolist() == [False, True, False, False]


def test_shock_is_not_amplified_by_mean_reversion():
    sim = Simulation(
        SimulationConfig(fundamental_volatility=0, fundamental_mean_reversion=0.2, shocks=((10, -30),))
    )
    sim.current_time = 10
    sim._advance_fundamental()
    assert sim.fundamental_price == sim.fundamental_anchor == 70


def test_cancellation_event_uses_arrival_time(book):
    order = book.place_limit_order("a", "buy", 100, 10, timestamp=1)
    book.cancel_order(order.order_id, agent_id="a", timestamp=19)
    assert book.events[-1]["timestamp"] == 19
    assert order.timestamp == 1


def test_exact_wealth_does_not_round_large_cash():
    a = ZeroIntelligenceAgent("a", cash=2**53 + 1, inventory=7, rng_seed=1)
    assert a.equity_in_half_ticks(201) == 2 * (2**53 + 1) + 7 * 201
