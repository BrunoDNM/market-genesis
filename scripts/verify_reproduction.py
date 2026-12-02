"""Re-run selected seeds and compare persisted episodes exactly, across backends."""

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.experiments import source_hash  # noqa: E402
from src.simulation import Simulation, SimulationConfig  # noqa: E402


def verify(directory, seeds, engine="python", allow_source_change=False, output=None):
    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text())
    if manifest["source_sha256"] != source_hash() and not allow_source_change:
        raise RuntimeError("Source has changed since the recorded experiment")
    comparisons = []
    for scenario, config in manifest["configs"].items():
        for seed in seeds:
            sim = Simulation(SimulationConfig(**{**config, "seed": seed, "engine": engine}))
            sim.run_to_end()
            sim.exchange.check_global_invariants()
            root = directory / "runs" / manifest["experiment_id"] / scenario / str(seed)
            actual = {
                "orders": [o.to_dict() for o in sim.exchange.book.orders],
                "trades": [t.to_dict() for t in sim.trades],
                "events": sim.exchange.book.events,
                "market": sim.market_history,
                "equity": sim.equity_history,
            }
            for name, rows in actual.items():
                pd.testing.assert_frame_equal(
                    pd.read_parquet(root / f"{name}.parquet"), pd.DataFrame(rows), check_exact=True
                )
            comparisons.append({"scenario": scenario, "seed": seed, "equal": True})
        print(f"{scenario}: {engine} matches persisted {manifest['engine']} episode exactly", flush=True)
    report = {
        "experiment_id": manifest["experiment_id"],
        "source_sha256": source_hash(),
        "original_source_sha256": manifest["source_sha256"],
        "engine": engine,
        "source_change_authorized": allow_source_change,
        "compared": ["orders", "trades", "events", "market", "equity"],
        "comparisons": comparisons,
    }
    (Path(output) if output else directory / "reproduction.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", default="reports/pilot")
    parser.add_argument("--seeds", type=int, nargs="+", default=[0, 1])
    parser.add_argument("--engine", choices=["python", "ocaml"], default="python")
    parser.add_argument(
        "--allow-source-change",
        action="store_true",
        help="Explicit migration comparison; record both source identities",
    )
    parser.add_argument("--output", help="Separate result file, preserving historical reproduction.json")
    args = parser.parse_args()
    verify(args.directory, args.seeds, args.engine, args.allow_source_change, args.output)
