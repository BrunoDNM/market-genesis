"""Paired-seed controlled protocols and a reproducible command-line research runner."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import platform
from dataclasses import replace
from pathlib import Path

import pandas as pd

from .research_metrics import bootstrap_mean, paired_effect, sampled_market, summarize
from .research_storage import ResearchStore, canonical, export_parquet
from .simulation import Simulation, SimulationConfig
from .ocaml_native import build_metadata

ROOT = Path(__file__).resolve().parents[1]


def source_hash():
    paths = sorted(
        [
            *ROOT.joinpath("src").glob("*.py"),
            *ROOT.joinpath("market_genesis_native").glob("*.py"),
            *ROOT.joinpath("ocaml").glob("*.ml"),
            *ROOT.joinpath("ocaml/lib").glob("*.ml*"),
            ROOT / "ocaml/ffi.c",
            ROOT / "ocaml/dune",
            ROOT / "ocaml/lib/dune",
            ROOT / "ocaml/dune-project",
            ROOT / "ocaml/market_genesis_engine.opam",
            ROOT / "ocaml/market_genesis_engine.opam.locked",
            ROOT / "scripts/build_ocaml.py",
            ROOT / "scripts/ocaml.sh",
            ROOT / "setup.py",
            ROOT / "MANIFEST.in",
            ROOT / "market_genesis_ocaml.py",
            ROOT / "market_genesis_rust.py",
            ROOT / "requirements-lock.txt",
            ROOT / "pyproject.toml",
            ROOT / "sql/research.sql",
        ]
    )
    digest = hashlib.sha256()
    for path in paths:
        digest.update(str(path.relative_to(ROOT)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def scenarios(horizon=1000, engine="ocaml"):
    base = SimulationConfig(
        total_events=1_000_000,
        max_time=horizon,
        engine=engine,
        num_random_traders=0,
        num_fundamentalists=0,
        num_trend_followers=0,
        num_zi_traders=20,
    )
    configs = {"zi_only": base}
    for n in (2, 4, 8):
        configs[f"trend_{n:02d}"] = replace(base, num_zi_traders=20 - n, num_trend_followers=n)
    for n in (2, 4):
        configs[f"makers_{n:02d}"] = replace(base, num_zi_traders=20 - n, num_market_makers=n)
    configs["fundamental_control"] = replace(
        base, num_zi_traders=12, num_fundamentalists=4, num_trend_followers=4
    )
    configs["negative_shock"] = replace(configs["fundamental_control"], shocks=((horizon // 2, -30),))
    for latency in (3, 8):
        configs[f"latency_{latency:02d}"] = replace(
            configs["makers_04"], send_latency=latency, cancel_latency=latency
        )
    configs["low_liquidity"] = replace(base, agent_params={"zi": {"max_order_quantity": 3}})
    for rate in (0.5, 2.0):
        configs[f"trend_rate_{rate}"] = replace(configs["trend_04"], activity_rates={"trend": rate})
    configs["noise_04"] = replace(base, num_zi_traders=16, num_noise_traders=4)
    return configs


CONTROLS = {
    "trend_02": "zi_only",
    "trend_04": "zi_only",
    "trend_08": "zi_only",
    "makers_02": "zi_only",
    "makers_04": "zi_only",
    "low_liquidity": "zi_only",
    "negative_shock": "fundamental_control",
    "latency_03": "makers_04",
    "latency_08": "makers_04",
    "trend_rate_0.5": "trend_04",
    "trend_rate_2.0": "trend_04",
    "noise_04": "zi_only",
}
PRIMARY_METRICS = ("volatility", "mean_spread", "mean_depth", "two_sided_fraction", "volume")


def aggregate_runs(frame):
    aggregates, effects = [], []
    for scenario, rows in frame.groupby("scenario", sort=True):
        for metric in PRIMARY_METRICS:
            stats = bootstrap_mean(rows[metric], seed=2026)
            aggregates.append({"scenario": scenario, "metric": metric, **stats})
    for treatment, control in CONTROLS.items():
        a = frame[frame.scenario == control].set_index("seed")
        b = frame[frame.scenario == treatment].set_index("seed")
        seeds = a.index.intersection(b.index)
        for metric in PRIMARY_METRICS:
            effect = paired_effect(a.loc[seeds, metric], b.loc[seeds, metric], seed=2026)
            effects.append({"treatment": treatment, "control": control, "metric": metric, **effect})
    return aggregates, effects


def make_figures(frame, output):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    order = list(dict.fromkeys(frame.scenario))
    fig, axes = plt.subplots(1, 3, figsize=(17, 7))
    for ax, metric, label in zip(
        axes,
        ["volatility", "mean_spread", "mean_depth"],
        ["SD of clock-time log returns", "Mean spread (ticks)", "Mean total depth (shares)"],
    ):
        data = [frame.loc[frame.scenario == s, metric].dropna().to_numpy() for s in order]
        ax.boxplot(data, orientation="horizontal", tick_labels=order, showmeans=True)
        ax.set_xlabel(label)
        ax.grid(axis="x", alpha=0.25)
    fig.suptitle("Market Genesis — synthetic distributions across independent seeds")
    fig.tight_layout()
    fig.savefig(output / "distributions.png", dpi=160)
    plt.close(fig)


def run_suite(output, *, seeds=20, horizon=1000, burn_in=100, engine="ocaml", backend="sqlite"):
    if seeds < 2 or horizon < 10 or not 0 <= burn_in < horizon:
        raise ValueError("Use >=2 seeds, horizon>=10 and 0<=burn-in<horizon")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    configs = scenarios(horizon, engine)
    manifest = {
        "protocol": "MG-2",
        "seeds": list(range(seeds)),
        "horizon": horizon,
        "burn_in": burn_in,
        "grid_interval": 1,
        "source_sha256": source_hash(),
        "engine": engine,
        "native_build": build_metadata() if engine in {"ocaml", "rust"} else None,
        "configs": {name: c.to_dict() for name, c in configs.items()},
        "python": platform.python_version(),
        "platform": platform.platform(),
        "packages": {p: importlib.metadata.version(p) for p in ["numpy", "pandas", "pyarrow", "matplotlib"]},
    }
    experiment_id = hashlib.sha256(canonical(manifest).encode()).hexdigest()
    (output / "manifest.running.json").write_text(
        json.dumps({"experiment_id": experiment_id, **manifest}, indent=2)
    )
    store = ResearchStore(backend, output / "research.db")
    rows = []
    try:
        for name, cfg in configs.items():
            for seed in range(seeds):
                sim = Simulation(replace(cfg, seed=seed))
                sim.run_to_end()
                if sim.current_time != horizon:
                    raise RuntimeError("Event cap reached before fixed horizon")
                sim.exchange.check_global_invariants()
                summary = summarize(sim, burn_in)
                run_id = hashlib.sha256(f"{experiment_id}:{name}:{seed}".encode()).hexdigest()
                fingerprint = hashlib.sha256(
                    canonical(
                        {
                            "orders": [o.to_dict() for o in sim.exchange.book.orders],
                            "trades": [t.to_dict() for t in sim.trades],
                            "agents": [a.to_dict() for a in sim.agents],
                            "fundamental": sim.fundamental_price,
                        }
                    ).encode()
                ).hexdigest()
                run_directory = output / "runs" / experiment_id / name / str(seed)
                artifacts = export_parquet(sim, run_directory)
                sampled_market(sim, burn_in).to_parquet(run_directory / "sampled.parquet", compression="zstd")
                store.save_run(experiment_id, manifest, run_id, name, sim, summary, artifacts, fingerprint)
                rows.append({"scenario": name, "seed": seed, "run_id": run_id, **summary})
            print(f"{name}: {seeds} seeds complete", flush=True)
        frame = pd.DataFrame(rows)
        frame.to_csv(output / "runs.csv", index=False)
        frame.to_parquet(output / "runs.parquet", index=False, compression="zstd")
        aggregates, effects = aggregate_runs(frame)
        pd.DataFrame(aggregates).to_csv(output / "aggregates.csv", index=False)
        pd.DataFrame(effects).to_csv(output / "effects.csv", index=False)
        store.save_aggregates(experiment_id, aggregates, effects)
        make_figures(frame, output)
        lines = [
            "# Resultados sintéticos executados",
            "",
            f"Protocolo MG-2; {len(rows)} episódios; {seeds} sementes por cenário; horizonte {horizon}; burn-in {burn_in}; motor {engine}.",
            "",
            "ICs percentis de bootstrap pareado entre sementes, 2.000 reamostragens, 95%. Resultados exploratórios; sem correção para múltiplas comparações.",
            "",
            "| Tratamento | Controle | Métrica | Diferença média | IC 95% | dz pareado | n |",
            "|---|---|---|---:|---|---:|---:|",
        ]

        def fmt(x):
            return "indefinido" if x is None else f"{x:.5g}"

        for e in effects:
            if e["metric"] in ("volatility", "mean_spread", "mean_depth"):
                lines.append(
                    f"| {e['treatment']} | {e['control']} | {e['metric']} | {fmt(e['mean'])} | [{fmt(e['ci_low'])}, {fmt(e['ci_high'])}] | {fmt(e['paired_dz'])} | {e['n']} |"
                )
        lines += [
            "",
            "As observações independentes são sementes, não trades. A composição substitui ZI e mantém população, capital inicial e horizonte constantes. O choque altera somente o fundamental; preços negociados emergem do matching.",
            "",
            "Spreads condicionam à existência de ambos os lados; consulte two_sided_fraction para avaliar seleção por falta de liquidez. Volatilidade usa último trade carregado na grade e inclui retornos zero em tempos sem negociação. Nenhum desses resultados estabelece comportamento de mercados reais.",
        ]
        (output / "RESULTS.md").write_text("\n".join(lines) + "\n")
        (output / "manifest.running.json").replace(output / "manifest.json")
    finally:
        store.close()
    return frame


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="reports/experiment")
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument("--horizon", type=int, default=1000)
    parser.add_argument("--burn-in", type=int, default=100)
    parser.add_argument("--engine", choices=["python", "ocaml", "rust"], default="ocaml")
    parser.add_argument("--backend", choices=["sqlite", "mysql"], default="sqlite")
    args = parser.parse_args()
    run_suite(
        args.output,
        seeds=args.seeds,
        horizon=args.horizon,
        burn_in=args.burn_in,
        engine=args.engine,
        backend=args.backend,
    )


if __name__ == "__main__":
    main()
