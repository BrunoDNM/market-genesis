"""Compare original Rust and OCaml native deltas/errors directly, without aliases."""

import json
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.rust_reference import original_book_type  # noqa: E402
from src.ocaml_native import Book  # noqa: E402
from src.order_book import OrderBook  # noqa: E402


def verify():
    commands = 0
    for seed in range(8):
        books = [original_book_type()(), Book()]
        reference = OrderBook()
        rng = random.Random(seed)
        for time in range(350):
            active = reference.get_open_orders()
            if active and rng.random() < 0.25:
                o = rng.choice(active)
                reason = "cancelada\x00é\n"
                payloads = [b.cancel(o.order_id, o.agent_id, reason, time) for b in books]
                reference.cancel_order(o.order_id, agent_id=o.agent_id, reason=reason, timestamp=time)
            else:
                agent, side = f"代理{rng.randrange(6)}", rng.choice(["buy", "sell"])
                price, qty, market = rng.randrange(90, 111), rng.randrange(1, 20), rng.random() < 0.25
                payloads = [b.submit(agent, side, price, qty, time, market) for b in books]
                reference.place_limit_order(agent, side, price, qty, timestamp=time, _market=market)
            assert json.loads(payloads[0]) == json.loads(payloads[1])
            assert books[0].quotes() == books[1].quotes()
            assert json.loads(books[0].depth(100)) == json.loads(books[1].depth(100))
            for b in books:
                b.check_invariants()
            commands += 1
        books[1].close()
    errors = 0
    cases = [lambda b, p=p: b.submit("a", "buy", p, 1) for p in [0, -1, 2**31, 2**63, 1.5]]
    cases += [
        lambda b: b.submit("", "buy", 1, 1),
        lambda b: b.submit("a", "bad", 1, 1),
        lambda b: b.cancel("O1", "a", "reason"),
        lambda b: b.cancel("O00000001", "wrong", "reason"),
        lambda b: b.cancel("O00000001", "a", "reason", -1),
    ]
    for case in cases:
        failures = []
        for b in [original_book_type()(), Book()]:
            b.submit("a", "buy", 100, 1)
            try:
                case(b)
            except Exception as e:
                failures.append(type(e).__name__)
            else:
                raise AssertionError("Expected invalid operation to fail")
            assert b.quotes() == (100, None)
            b.check_invariants()
        assert failures[0] == failures[1]
        errors += 1
    print(
        json.dumps(
            {
                "native_deltas_exact": True,
                "commands": commands,
                "invalid_operation_exception_types_equal": errors,
                "note": "Original .so loaded by file path; production rust alias is not used",
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    verify()
