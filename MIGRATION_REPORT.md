# Rust → OCaml migration report — 2026-11-07

## Outcome and changed components

The single first-party Rust crate has been replaced by a working **OCaml 5.3.0**
matching engine. The application executes it in-process through a small C ABI
and Python ctypes wrapper. There is no subprocess or network service. The
original algorithms, integer-tick domain and incremental JSON contract remain.

Replaced `rust/src/lib.rs`, PyO3, serde/serde_json, Cargo/maturin configuration
and the active Rust toolchain pin. The pre-migration sources/configuration are
retained in `reports/migration/original-rust-source.tar.gz`; frozen original
outputs are retained independently. Existing Rust compiler caches/binaries are
not production dependencies. The optional `rust_reference.py` loader uses the
original local binary only for differential tests and benchmarks.

The implementation is in `ocaml/lib/domain.{ml,mli}`, `book.{ml,mli}`,
`ocaml/bridge.ml` and `ffi.c`. It uses abstract domain types, algebraic
side/state/event types, typed immutable execution snapshots, result-returning
validation, ordered maps and controlled mutation of FIFO nodes. Cancellation
removes an indexed doubly linked node without rebuilding its price-level queue.
Yojson preserves structured deltas. OPAM and Dune are configured and locked;
Alcotest/QCheck provide native tests. Extra numerical/parallel frameworks are
unnecessary for this bounded sequential matching domain.

Updated the adapter, dashboard selector, research defaults/source identity,
build/setup scripts, requirements, CI, installation instructions, benchmarks,
tests and architecture/protocol documentation. Source distributions and native
Python wheels replace maturin packaging. `make pilot` writes `reports/pilot-ocaml`
so the original research artifacts remain intact.

The existing application virtual environment was upgraded from engine 0.2.0 to
the new 0.3.0 wheel, and maturin was uninstalled after validation. Native imports
from outside the repository were checked to execute OCaml. The original Rust
extension was copied byte-for-byte into `.toolchain/reference/` for optional
validation reruns; `rust-reference-extension.json` records its hash.

## Preserved components and public interfaces

Python still owns agent strategies, all RNG streams, simulation scheduling,
latency/shock handling, account balances, inventories, reservations, settlement,
statistics, MySQL/SQLite persistence, Parquet exports and Streamlit. No Python
quantitative or ML component was migrated. There were no PHP/Java components
to replace. `sql/research.sql` and database schemas are unchanged.

`OcamlOrderBook` implements the original `OrderBook` interface, including live
references to previously returned Python orders. `RustOrderBook`,
`create_book("rust")`, `SimulationConfig(engine="rust")` and
`market_genesis_rust.Book` remain compatibility aliases **executing OCaml**.
`market_genesis_ocaml.Book` exposes the new explicit native import. A missing
library causes an explicit build error; there is no Python fallback.

Prices, quantities and timestamps retain the existing 2^31−1 per-value domain.
Matching and cash/reserve settlement contain no floating-point arithmetic.
Order/trade IDs, price-time priority, partial fills, atomic self-trade prevention,
IOC residual cancellation, cancellation event times, statuses and reasons match
the reference outputs. The RNG itself did not change because it was already
in Python. No new seed/replay boundary was introduced within the tested Python
environment.

The C boundary roots OCaml allocations, copies strings/buffers with explicit
lengths (including Unicode and embedded NUL), frees returned buffers, registers
foreign threads and acquires/releases the runtime lock. Book handles have both
explicit close and Python finalization. The shared object embeds the PIC OCaml
runtime and has no OPAM-library runtime path dependency.

## Executed correctness and integration checks

| Check | Observed result |
|---|---|
| Original Python baseline | 80 passed, 1 MySQL case initially skipped |
| Original native Rust tests | 2 passed before replacement |
| Final Python suite, including MySQL | **110 passed**, no skips |
| Alcotest/native tests | **6 passed**, including immutable result snapshots |
| QCheck within native suite | **200 seeded generated streams**, invariants after every operation |
| Frozen Rust references | **3,540 commands**, exact full-state hash after every command; **14 full scenario episodes** |
| Live original native Rust → OCaml | **2,800 commands** with identical decoded JSON deltas, quotes and depth; 10 invalid-operation cases with equal exception types |
| Historical Rust research replay | **28 episodes**: 14 scenarios × seeds 0 and 1, horizon 300; exact orders/trades/events/market/equity Parquet comparisons |
| New OCaml research runner | **28 episodes**, horizon 40, burn-in 10; SQLite/Parquet/CSV/manifests/figures generated |
| New research replay in Python | All 28 new OCaml episodes matched exactly |
| Data/schema preservation | **1,352 original historical/data/schema artifacts** verified unchanged |
| Packaging | Source distribution and platform wheel built; clean-environment native import/matching and legacy import checked without maturin/original Rust extension |
| Lint | Ruff passed for application, tests, native wrapper and scripts |

The full suite covers seeded per-operation Python/OCaml comparison, invalid
orders, FIFO/partials, IOC, atomic STP, middle cancellation, exact large integer
values, inventory/cash conservation, resource rejection, mutable order identity,
restart/block replay, native lifetime/foreign threads, dashboard selection of
OCaml, legacy SQLite, MySQL transaction rollback/idempotence and Parquet export.
Database tests used a newly initialized MySQL **26.10.0**, socket-only with
networking disabled, independently of the application's databases. The initial
sandboxed initialization crashed; the disposable server initialized successfully
outside that sandbox and all integration tests then passed.

Equality means identical decoded field values, order/event/trade sequences and
integer accounting. JSON object key order differs between serializers, so raw
JSON bytes are not promised identical. Some low-level native TypeError wording
also differs; public domain exception classes and tested invalid-operation
categories are preserved. The historical cross-version comparison explicitly
records both old/new source hashes rather than bypassing source identity silently.

Evidence is under `reports/migration/`, especially `final-test-command.txt`,
`ocaml-native-tests.txt`, `rust-reference.json.gz`, `live-rust-differential.json`,
`historical-pilot-reproduction.json`, `final-pilot-reproduction.json`,
`preserved-artifacts.json`, `package-build.txt`, `wheel-smoke.json` and
`installed-environment.json`.

## Measured performance

macOS arm64, CPython 3.12.14, OCaml 5.3.0/Dune 3.17.2. Original Rust 1.90.0/PyO3
0.27.1 binary versus the replacement, through the same incremental Python book
API. Seed 8731, event logging enabled, identical pre-generated command streams,
warm-up/equivalence verification, **seven alternating paired repetitions**.
Generation, verification and disk IO are outside the timed region. Startup/book
creation and Python mirror work are included. These are local serial matching
measurements, not exchange service throughput or concurrent scaling claims.

| Book | Commands | Rust median | OCaml median | Rust commands/s | OCaml commands/s |
|---|---:|---:|---:|---:|---:|
| 10 initial levels/side | 5,020 | 86.942 ms | 85.694 ms | 57,740 | 58,581 |
| 1,000 initial levels/side | 7,000 | 112.661 ms | 116.133 ms | 62,133 | 60,275 |

OCaml median elapsed time was **1.4% lower** for the shallow workload and **3.1%
higher** for the deep workload. Paired mean Rust-time/OCaml-time ratios were
1.0121 (bootstrap 95% CI 0.9959–1.0308) and 0.9740 (0.9481–0.9962), respectively.
Seven repetitions on one machine do not establish universal performance.

Separate instrumented single-pass call latency, including the public Python API:

| Initial levels/side | Rust p50 / p95 / p99 | OCaml p50 / p95 / p99 |
|---|---|---|
| 10 | 12.000 / 41.208 / 57.653 µs | 12.958 / 36.669 / 58.476 µs |
| 1,000 | 11.500 / 41.041 / 50.503 µs | 12.625 / 36.666 / 51.544 µs |

Separate fresh-process passive-book runs held **10,000 outstanding orders** and
used Python tracemalloc plus process high-water RSS. Incremental high-water
RSS/order was approximately **3,922 / 3,881 bytes for Rust** and **3,665 / 3,667
bytes for OCaml**, for 10/1,000 price levels. Total peak RSS was 138.77/138.13 MB
for Rust and 135.59/135.89 MB for OCaml. These include interpreter/import/native
runtime and Python mirror costs; the incremental ratio is approximate, not the
native order object's size. Tracemalloc excludes native allocations. OCaml GC
counters measured about **5,466 / 5,526 allocated bytes per passive insertion**;
Rust allocator counters were unavailable. Raw samples/counters, checksums and
measurement limitations are in `paired-benchmark.json` and `telemetry.json`.

Investigated allocation, data structures and adapter cost. The native queue
avoids linear cancellation rebuilding; candidate traversal stops at the needed
volume. Immutable snapshots and JSON allocate, and ctypes adds per-call work.
The application path now avoids repeated Python-domain checks after the shared
adapter has validated them, while native boundary validation remains enforced.
`boundary-profile.txt` records a diagnostic instrumented pass, not speedup
evidence. The modest deep-book timing regression remains documented; no supplied
numerical performance SLA exists against which to claim broader acceptance.

## Reproducibility, setup and remaining limitations

`environment.json` records the final source SHA-256 and loaded binary hash;
benchmark and new/cross-version replay artifacts record that same final source
identity. The OPAM lock pins compiler/build/test dependencies. Original reports,
seeds, configurations and datasets were preserved. Historical `docs/VALIDATION.md`
and `docs/README_RUST_original.md` are explicitly identified as previous Rust
records; their old performance figures do not describe this migration.

From the project root after installing requirements and the locked OCaml switch:

```sh
make build test lint
make benchmark                         # Python / OCaml
make migration-benchmark               # optional original Rust .so required
sh scripts/dev.sh python scripts/verify_native_reference.py
sh scripts/dev.sh python scripts/verify_reproduction.py reports/migration/final-pilot
```

For optional live Rust comparisons, set `MG_RUST_REFERENCE_EXTENSION` to the
original extension; frozen references/native OCaml tests do not require it.
To rebuild the original reference, unpack `original-rust-source.tar.gz` into a
separate directory and build its archived Cargo/maturin project; never restore
it over the migrated source tree.

Validation was executed locally on **macOS 27 arm64**. The delivered wheel is
tagged for that platform. Linux and other macOS versions must build from source;
Linux/MySQL and macOS arm64 CI jobs are configured but were **not remotely
executed**. The runtime is process-local: use multiprocessing **spawn**, not fork
after initialization. Matching remains sequential and histories remain in memory
as before; no parallel-scaling or unbounded-memory claim is made. The original
scientific limitations of artificial markets and floating-point Python signals
across different platforms remain in effect. No observed behavioral discrepancy
or unresolved correctness failure remains in the executed checks.
