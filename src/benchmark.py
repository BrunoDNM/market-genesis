"""Reproducible matching benchmarks, with equivalence verified before timing."""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import platform
import random
import statistics
import time
from pathlib import Path

from .backends import create_book
from .experiments import source_hash
from .research_metrics import bootstrap_mean
from .research_storage import canonical


def workload(count, seed, levels):
    rng = random.Random(seed)
    commands = []
    book = create_book("python")
    for i in range(levels):
        for side, price in [("buy", 10000 - i), ("sell", 10002 + i)]:
            command = ("submit", f"seed_{side}_{i}", side, price, 10, 0, False)
            book.place_limit_order(*command[1:5])
            commands.append(command)
    for t in range(count):
        active = book.get_open_orders()
        if active and rng.random() < 0.15:
            order = rng.choice(active)
            command = ("cancel", order.order_id, order.agent_id)
            book.cancel_order(order.order_id, agent_id=order.agent_id)
        else:
            side = rng.choice(["buy", "sell"])
            # Mostly passive orders build a deep book; aggressors cause partial fills.
            price = rng.randint(10000 - levels, 10002 + levels)
            command = (
                "submit",
                f"a{rng.randrange(40)}",
                side,
                price,
                rng.randint(1, 20),
                t,
                rng.random() < 0.15,
            )
            book.place_limit_order(*command[1:5], timestamp=t, _market=command[-1])
        commands.append(command)
    return commands


def execute(engine, commands):
    if engine == "rust-reference":
        from scripts.rust_reference import OriginalRustOrderBook

        book = OriginalRustOrderBook()
    else:
        book = create_book(engine)
    for command in commands:
        if command[0] == "cancel":
            book.cancel_order(command[1], agent_id=command[2])
        else:
            _, agent, side, price, qty, timestamp, market = command
            book.place_limit_order(agent, side, price, qty, timestamp=timestamp, _market=market)
    return book


def fingerprint(book):
    return hashlib.sha256(
        canonical(
            {
                "orders": [o.to_dict() for o in book.orders],
                "trades": [t.to_dict() for t in book.trades],
                "events": book.events,
                "depth": book.depth(2**31 - 1),
            }
        ).encode()
    ).hexdigest()


def benchmark(
    count=10000, repetitions=7, seed=8731, output="reports/benchmark-ocaml.json", engines=("python", "ocaml")
):
    if count < 1 or repetitions < 2 or len(engines) < 2 or len(set(engines)) != len(engines):
        raise ValueError("positive count, >=2 repetitions and >=2 distinct engines required")
    report = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "source_sha256": source_hash(),
        "seed": seed,
        "repetitions": repetitions,
        "engines": engines,
        "scope": "Matching through public Python API, in-process native JSON deltas, event logging enabled; no accounting, agents or IO in timed region",
        "workloads": [],
    }
    for name, levels in [("shallow", 10), ("deep", 1000)]:
        commands = workload(count, seed, levels)
        books = [execute(engine, commands) for engine in engines]
        for book in books:
            book.check_invariants()
        checksums = [fingerprint(b) for b in books]
        if len(set(checksums)) != 1:
            raise AssertionError("Benchmark engines are not equivalent")
        del books
        times = {engine: [] for engine in engines}
        # Warm-up was performed by equivalence pass; alternate paired measurement order.
        for repetition in range(repetitions):
            order = engines if repetition % 2 == 0 else tuple(reversed(engines))
            for engine in order:
                gc.collect()
                start = time.perf_counter_ns()
                book = execute(engine, commands)
                elapsed = (time.perf_counter_ns() - start) / 1e9
                times[engine].append(elapsed)
                del book
        ratios = [p / r for p, r in zip(times[engines[0]], times[engines[1]])]
        report["workloads"].append(
            {
                "name": name,
                "initial_levels_per_side": levels,
                "commands": len(commands),
                "command_sha256": hashlib.sha256(canonical(commands).encode()).hexdigest(),
                "equivalence_sha256": checksums[0],
                "seconds": times,
                "median_seconds": {k: statistics.median(v) for k, v in times.items()},
                "paired_speedup_definition": f"{engines[0]} seconds / {engines[1]} seconds",
                "paired_speedup": bootstrap_mean(ratios),
                "ops_per_second": {k: len(commands) / statistics.median(v) for k, v in times.items()},
            }
        )
        print(
            f"{name}: " + ", ".join(f"{k}={statistics.median(v):.4f}s" for k, v in times.items()), flush=True
        )
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, allow_nan=False))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=10000)
    parser.add_argument("--repetitions", type=int, default=7)
    parser.add_argument("--output", default="reports/benchmark-ocaml.json")
    parser.add_argument(
        "--engines", nargs="+", choices=["python", "ocaml", "rust-reference"], default=["python", "ocaml"]
    )
    args = parser.parse_args()
    benchmark(args.count, args.repetitions, output=args.output, engines=tuple(args.engines))
