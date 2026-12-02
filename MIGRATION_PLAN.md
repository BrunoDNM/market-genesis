# Rust → OCaml audit and implementation plan

Audit completed 2026-11-07 before migration. No Git metadata is present. Full
first-party inventory: `reports/migration/audit-inventory.txt`; source/data hashes:
`original-sha256.json`. Generated `.venv`, `.toolchain` and Cargo targets are
excluded. The original Rust sources/build configuration are archived in
`reports/migration/original-rust-source.tar.gz` for review and reproducibility.

## Existing Rust inventory and responsibilities

One crate: `rust/Cargo.toml`, package `market-genesis-engine` 0.2.0, library
`market_genesis_rust` (`cdylib`, `rlib`), one module `rust/src/lib.rs`, no binaries,
separate workspace crates or Rust RNG. Direct dependencies: PyO3 0.27.1, serde 1
with derive, serde_json 1. Cargo.lock records transitive dependencies (PyO3
build/FFI/macros, serde derive/core, proc-macro2, quote, syn, libc, memoffset,
portable-atomic, once_cell, autocfg, target-lexicon, heck, indoc, unindent,
rustversion, unicode-ident, itoa, memchr and zmij). Rust 1.90.0 is pinned.

`Book` implements integer price-time matching with ordered BTreeMap levels and
FIFO VecDeque indexes, atomic self-trade prevention, maker-price partial fills,
IOC cancellation, cancellation authorization, quotes, depth and reconciliation.
The computationally critical paths are candidate traversal/matching, price-level
updates, JSON deltas and invariants. Mid-queue cancellation is linear.

## Integration contracts

Maturin builds PyO3 in-process. `src/backends.py::RustOrderBook` preserves the
`OrderBook` API, live `Order` object identity and incremental JSON fields
`orders`, `trades`, `events`, `quotes`. Native `Book` exposes submit, cancel,
quotes, depth and check_invariants. Domain integers are at most 2^31−1; prices
are ticks. IDs, statuses, Portuguese reasons and event timestamps are observable.

Python `exchange.py` owns reservations/settlement and conservation. Python
`agents.py` and `simulation.py` own independent deterministic RNG streams,
event scheduling, latency, shocks and statistics. `storage.py` keeps legacy
SQLite; `research_storage.py`/`sql/research.sql` keep MySQL/SQLite research and
Parquet contracts. Streamlit is the frontend; there is no PHP/Java source or
Rust/database binding. Existing historical engine labels must remain readable.

Build/setup: pyproject.toml (maturin), Makefile, scripts/dev.sh, requirements,
rust-toolchain.toml, README and GitHub Actions/MySQL. There is no Dockerfile;
CI's MySQL service is independent of Rust.

## Baseline and references

Existing suite: **80 passed, 1 MySQL test skipped**; both native Rust tests pass.
Logs and the original seven-repetition 5,000-command shallow/deep benchmark are
under `reports/migration/baseline-*`. Benchmark checks exact state equivalence
before timing. Original native binary remains available in the local venv for
direct measurements until validation finishes. Frozen original-Rust command
streams/per-command hashes and full scenario episodes are captured before
replacement in `rust-reference.json.gz`, with the original source hash.

## OCaml replacement and compatibility risks

Use OCaml 5.3, Dune, OPAM, Yojson; Alcotest/QCheck for native tests. Explicit
domain modules, side/status ADTs and result-returning validation; ordered maps,
FIFO nodes and controlled mutation on the sequential matching path. Exact
integer semantics, no parallel RNG or accounting rewrite. Core, Domainslib and
Zarith add no benefit for this bounded sequential matching domain.

Use a small C ABI embedded-runtime bridge loaded locally by Python ctypes;
retain incremental JSON output. No subprocess/network boundary. Register
foreign threads, protect OCaml values with GC roots, copy return buffers, free
native book handles, serialize runtime access and test calls across threads.
Preserve `RustOrderBook`/`engine='rust'` as compatibility aliases to OCaml, while
new selection/default research uses `ocaml`. Keep an import-compatible legacy
Book shim. Never silently substitute Python for a missing OCaml library.

Main risks: FIFO/STP atomicity, IOC residuals, Unicode/embedded-NUL strings,
exception boundaries, mutable Python mirrors, GC lifetime, native loading on
Linux/Apple Silicon, input overflow and scientific source identity. Extend
source hashing to all OCaml/bridge/build dependencies. Preserve old reports as
historical evidence and distinguish them from the new validation.

## Required validation and acceptance

After completing all three audits/plans, leave MacroMind unchanged; implement
this engine; leave GazeEconomics unchanged. Compare original Rust fixtures and
live Rust/OCaml on identical streams, every mutation, invalid operations,
partial fills, FIFO, cancellation, market orders, atomic STP, event replay,
references and full seeded episodes. Check conservation in the shared exchange,
SQLite/Parquet and dashboard integration; run MySQL on a disposable database if
available. Run native unit/property tests and the full Python suite.

Measure alternating paired Rust/OCaml throughput at shallow/deep books, call
latency percentiles, separate-process peak RSS/outstanding order and OCaml GC
allocation; preserve raw measurements and machine/toolchain details. Investigate
material regressions before acceptance. No parallel scaling claim for a
sequential engine. Retire active Cargo/maturin configuration only after these
checks pass; retain archived source and frozen references. Update setup, CI,
build commands and migration report with actual outcomes and unresolved limits.
