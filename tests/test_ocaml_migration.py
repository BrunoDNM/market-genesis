"""Frozen original-Rust oracles and native boundary/lifetime integration tests."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import gc
import gzip
import hashlib
import json
from pathlib import Path

import pytest

from src.backends import OcamlOrderBook, RustOrderBook, create_book
from src.ocaml_native import Book
from src.simulation import Simulation, SimulationConfig

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def reference():
    with gzip.open(ROOT / "reports/migration/rust-reference.json.gz", "rt") as f:
        return json.load(f)


def state(b):
    return dict(
        orders=[o.to_dict() for o in b.orders],
        trades=[t.to_dict() for t in b.trades],
        events=b.events,
        depth=b.depth(2**31 - 1),
        volume=b.volume,
    )


@pytest.mark.parametrize("stream", range(3))
def test_original_rust_state_after_every_command(reference, stream):
    expected = reference["streams"][stream]
    b = create_book("ocaml")
    for cmd, digest in zip(expected["commands"], expected["step_sha256"], strict=True):
        if cmd[0] == "cancel":
            b.cancel_order(cmd[1], agent_id=cmd[2])
        else:
            b.place_limit_order(*cmd[1:5], timestamp=cmd[5], _market=cmd[6])
        assert hashlib.sha256(json.dumps(state(b), sort_keys=True).encode()).hexdigest() == digest
    b.check_invariants()
    assert state(b) == expected["final"]
    b.close()


@pytest.mark.parametrize("episode", range(14))
def test_original_rust_seeded_scenarios(reference, episode):
    expected = reference["episodes"][episode]
    sim = Simulation(SimulationConfig(**{**expected["config"], "engine": "ocaml"}))
    while not sim.is_finished:
        sim.run_events(13)
    sim.exchange.check_global_invariants()
    assert json.loads(json.dumps(state(sim.exchange.book))) == expected["book"]
    assert json.loads(json.dumps(sim.market_history)) == expected["market"]
    assert json.loads(json.dumps(sim.equity_history)) == expected["equity"]
    sim.exchange.book.close()


def test_legacy_import_engine_and_mutable_order_identity():
    from market_genesis_rust import Book as LegacyBook

    assert LegacyBook is Book and RustOrderBook is OcamlOrderBook
    b = create_book("rust")
    order = b.place_limit_order("a", "sell", 100, 5)
    b.place_limit_order("b", "buy", 100, 2)
    assert b.get_order(order.order_id) is order and order.filled_quantity == 2
    b.cancel_order(order.order_id, timestamp=19)
    assert order.status.value == "canceled" and order.timestamp == 0
    b.check_invariants()


@pytest.mark.parametrize("bad", [0, -1, 2**31, 1.5, "1"])
def test_native_invalid_inputs_do_not_consume_sequence(bad):
    b = Book()
    with pytest.raises((TypeError, ValueError)):
        b.submit("a", "buy", bad, 1)
    assert json.loads(b.submit("a", "buy", 1, 1))["orders"][0]["order_id"] == "O00000001"
    b.check_invariants()


def test_unicode_embedded_nul_and_exact_integer_limits():
    b = Book()
    limit = 2**31 - 1
    b.submit("\u2003vendedor\x00ç\u2003", "sell", limit, limit, limit)
    result = json.loads(b.submit("买家", "buy", limit, limit - 1, limit, True))
    assert result["trades"][0]["seller_agent_id"] == "vendedor\x00ç"
    assert result["trades"][0]["quantity"] == limit - 1
    delta = json.loads(b.cancel("O00000001", "vendedor\x00ç", "\x00razão\n", 12))
    assert delta["events"][-1]["timestamp"] == 12
    assert delta["orders"][0]["reason"] == "\x00razão\n"
    b.check_invariants()


def test_native_lifetime_and_foreign_threads():
    b = Book()
    before = b.allocation_stats()["live_handles"]
    transient = [Book() for _ in range(50)]
    assert b.allocation_stats()["live_handles"] == before + 50
    transient.clear()
    gc.collect()
    assert b.allocation_stats()["live_handles"] == before

    def work(i):
        # All calls use one shared book; each callback must hold the runtime lock.
        return json.loads(b.submit(str(i), "buy", 100, 1))["orders"][0]["sequence"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        sequences = list(pool.map(work, range(100)))
    assert sorted(sequences) == list(range(1, 101))
    assert json.loads(b.depth(1))[0]["quantity"] == 100
    b.check_invariants()
    b.close()
    b.close()
    with pytest.raises(ValueError, match="closed"):
        b.quotes()


def test_ocaml_conserves_through_restart_and_market_settlement():
    cfg = SimulationConfig(engine="ocaml", max_time=40, seed=42, send_latency=2, cancel_latency=4)
    first, second = Simulation(cfg), Simulation(replace(cfg, engine="python"))
    first.run_to_end()
    second.run_to_end()
    first.exchange.check_global_invariants()
    assert state(first.exchange.book) == state(second.exchange.book)
    first.restart()
    first.run_to_end()
    assert state(first.exchange.book) == state(second.exchange.book)
