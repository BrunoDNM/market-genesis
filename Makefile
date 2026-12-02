.PHONY: build test lint benchmark migration-benchmark pilot dashboard
build:
	sh scripts/dev.sh python scripts/build_ocaml.py
test:
	sh scripts/dev.sh python -c 'from market_genesis_ocaml import Book; Book().check_invariants()'
	sh scripts/dev.sh python -m pytest -q
	sh scripts/ocaml.sh dune runtest
lint:
	sh scripts/dev.sh python -m ruff check src tests scripts market_genesis_native setup.py market_genesis_ocaml.py market_genesis_rust.py app.py
	sh scripts/dev.sh python -m ruff format --check src tests scripts market_genesis_native setup.py market_genesis_ocaml.py market_genesis_rust.py app.py
benchmark:
	sh scripts/dev.sh python -m src.benchmark --count 5000 --repetitions 7
migration-benchmark:
	sh scripts/dev.sh python -m src.benchmark --count 5000 --repetitions 7 --engines rust-reference ocaml --output reports/migration/paired-benchmark.json
	sh scripts/dev.sh python scripts/migration_benchmark.py
pilot:
	sh scripts/dev.sh python -m src.experiments --seeds 12 --horizon 300 --burn-in 50 --output reports/pilot-ocaml
dashboard:
	sh scripts/dev.sh streamlit run app.py
