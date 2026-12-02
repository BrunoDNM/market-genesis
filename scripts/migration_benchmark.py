"""Supplement paired timings with call tails and isolated memory/allocation data.

Uses the original Rust extension only with --engine rust-reference. Production
builds do not require Rust. RSS measurements include the public Python mirror.
"""

import argparse
import gc
import json
from pathlib import Path
import platform
import resource
import statistics
import subprocess
import sys
import time
import tracemalloc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.benchmark import execute, fingerprint, workload  # noqa: E402
from src.experiments import source_hash  # noqa: E402


def new_book(engine):
    return execute(engine, [])


def command(book, cmd):
    if cmd[0] == "cancel":
        book.cancel_order(cmd[1], agent_id=cmd[2])
    else:
        book.place_limit_order(*cmd[1:5], timestamp=cmd[5], _market=cmd[6])


def percentile(values, probability):
    values = sorted(values)
    index = (len(values) - 1) * probability
    low = int(index)
    return values[low] + (values[min(low + 1, len(values) - 1)] - values[low]) * (index - low)


def memory(engine, count, levels):
    # Each measurement runs in a fresh process, with identical imports and
    # passive streams. tracemalloc is deliberately outside throughput timings.
    gc.collect()
    rss_scale = 1 if sys.platform == "darwin" else 1024
    before_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * rss_scale
    tracemalloc.start()
    b = new_book(engine)
    native = b._native.allocation_stats() if engine == "ocaml" else None
    for i in range(count):
        b.place_limit_order(f"a{i % 40}", "buy", 10000 - i % levels, 1)
    current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    after_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * rss_scale
    after_native = b._native.allocation_stats() if engine == "ocaml" else None
    b.check_invariants()
    return {
        "engine": engine,
        "outstanding_orders": len(b.active_orders),
        "price_levels": levels,
        "process_peak_rss_bytes": after_rss,
        "pre_book_peak_rss_bytes": before_rss,
        "incremental_peak_rss_bytes_per_order": (after_rss - before_rss) / count,
        "python_traced_retained_bytes": current,
        "python_traced_peak_bytes": peak,
        "ocaml_gc_before": native,
        "ocaml_gc_after": after_native,
        "ocaml_allocated_bytes_per_order": (after_native["allocated_bytes"] - native["allocated_bytes"])
        / count
        if native
        else None,
        "checksum": fingerprint(b),
    }


def telemetry(count, engines, output):
    report = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "source_sha256": source_hash(),
        "engines": engines,
        "scope": "Serial public API including Python mirror, JSON and logging; no agent/accounting IO",
        "latency": [],
        "memory": [],
        "limits": [
            "RSS is process high-water, includes Python and native memory; incremental RSS/order is approximate",
            "tracemalloc excludes Rust/OCaml allocations; OCaml GC counters are cumulative process-wide",
            "Rust allocation counters unavailable; memory/tails are separate instrumented passes",
            "Sequential engine; parallel scaling not applicable",
        ],
    }
    for levels in (10, 1000):
        commands = workload(count, 8731, levels)
        checksums = []
        for engine in engines:
            warm = execute(engine, commands)
            checksums.append(fingerprint(warm))
            del warm
            gc.collect()
            b = new_book(engine)
            latencies = []
            for cmd in commands:
                start = time.perf_counter_ns()
                command(b, cmd)
                latencies.append(time.perf_counter_ns() - start)
            b.check_invariants()
            assert fingerprint(b) == checksums[-1]
            report["latency"].append(
                {
                    "engine": engine,
                    "initial_levels_per_side": levels,
                    "commands": len(commands),
                    "median_ns": statistics.median(latencies),
                    "p95_ns": percentile(latencies, 0.95),
                    "p99_ns": percentile(latencies, 0.99),
                    "maximum_ns": max(latencies),
                    "raw_nanoseconds": latencies,
                }
            )
            del b
        assert len(set(checksums)) == 1
        for engine in engines:
            raw = subprocess.check_output(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--worker",
                    "--engine",
                    engine,
                    "--count",
                    "10000",
                    "--levels",
                    str(levels),
                ],
                text=True,
            )
            report["memory"].append(json.loads(raw))
        paired = report["memory"][-len(engines) :]
        assert len({m["checksum"] for m in paired}) == 1
    Path(output).write_text(json.dumps(report, indent=2))
    print(f"Wrote latency/memory/allocation data to {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--engine", default="ocaml")
    parser.add_argument("--engines", nargs="+", default=["rust-reference", "ocaml"])
    parser.add_argument("--count", type=int, default=5000)
    parser.add_argument("--levels", type=int, default=10)
    parser.add_argument("--output", default="reports/migration/telemetry.json")
    args = parser.parse_args()
    if args.worker:
        print(json.dumps(memory(args.engine, args.count, args.levels)))
    else:
        telemetry(args.count, args.engines, args.output)
