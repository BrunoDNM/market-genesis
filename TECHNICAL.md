# Simulation design and reproduction

A single-asset continuous price-time order book matches synthetic orders from five families of rule-based agents. Python provides the reference path. The native OCaml library runs in-process via a C ABI and Python wrapper. The exchange uses integer cash, inventory and reservations as implemented in the [economic rules](docs/ECONOMIC_RULES.md) and [architecture](docs/ARCHITECTURE.md). `engine="rust"` and legacy Rust import names now map to OCaml. The original Rust binary is used only by explicit reference comparison tools.

The [MG-2 protocol](docs/EXPERIMENT_PROTOCOL.md) gives scenarios, controls, paired seeds and the definitions of spread, displayed depth and mid-price volatility. The historical Rust pilot used 14 scenarios × 12 seeds, 300 ticks and a 50-tick burn-in. Four market makers versus the zero-intelligence baseline changed depth by +31.10 shares (95% paired percentile interval [23.55, 38.47]) and volatility by −0.00445 per tick. The −30 fundamental shock increased volatility by +0.01234 [0.00978, 0.01497]. The shorter executed OCaml pilot used 14 × 2 runs, 40 ticks and a 10-tick burn-in, and matched the Python replay. These bootstrap intervals are exploratory and are unadjusted for multiple comparisons. Differences in latency were nonmonotonic in the historical pilot. The configured larger run of 20 seeds and 1,000 ticks is a separate protocol. [Historical pilot](reports/pilot/RESULTS.md) · [OCaml pilot](reports/migration/final-pilot/RESULTS.md) · [Migration and equivalence](MIGRATION_REPORT.md) · [Limitations](docs/LIMITATIONS.md)

## Run or replay

The Python demo needs Python 3.11+ and the README's packages. No external market data are needed. To build the native implementation, install a C compiler, OPAM and Dune. Use the locked OCaml package dependencies:

```sh
opam init --bare --no-setup
opam switch create market-genesis-5.3.0 ocaml-base-compiler.5.3.0
eval "$(opam env --switch=market-genesis-5.3.0)"
opam install ./ocaml/market_genesis_engine.opam --deps-only --with-test --locked -y
make build test lint
make pilot
sh scripts/dev.sh python scripts/verify_reproduction.py reports/pilot-ocaml --seeds 0 1
```

`make pilot` runs the 12-seed design with OCaml and writes a fresh run under `reports/pilot-ocaml`. For the short archived design, run `python -m src.experiments --engine ocaml --seeds 2 --horizon 40 --burn-in 10 --output reports/replay`. See [archive restore and validation history](docs/VALIDATION.md) and the [OCaml pilot manifest](reports/migration/final-pilot/manifest.json). This release preserves pilot aggregate exports and per-episode replay references for seeds 0 and 1, as well as the frozen synthetic Rust reference used in tests. It omits local DB copies and SQL dumps. Original manifests and historic checksums still describe the larger original archive. Use [the schema](sql/research.sql) and a disposable database for optional MySQL integration. The project code is available under the [MIT License](LICENSE).
