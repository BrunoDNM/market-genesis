"""Scientific summaries on a fixed simulation-time grid, with explicit missingness."""

from __future__ import annotations

import numpy as np
import pandas as pd


def autocorrelation(values, lag=1):
    values = np.asarray(values, dtype=float)
    if lag < 1 or len(values) <= lag:
        return None
    x, y = values[:-lag], values[lag:]
    good = np.isfinite(x) & np.isfinite(y)
    x, y = x[good], y[good]
    if len(x) < 3 or np.std(x) == 0 or np.std(y) == 0:
        return None
    return float(np.corrcoef(x, y)[0, 1])


def sampled_market(simulation, burn_in=0, interval=1):
    if interval < 1 or burn_in < 0 or burn_in >= simulation.current_time:
        raise ValueError("Invalid grid/burn-in")
    history = pd.DataFrame(simulation.market_history).drop_duplicates("time", keep="last").set_index("time")
    grid = np.arange(burn_in, simulation.current_time + 1, interval)
    # Carry whole observations, preserving explicit null spread/mid on one-sided books.
    return history.reindex(grid, method="ffill")


def summarize(simulation, burn_in=0, interval=1):
    frame = sampled_market(simulation, burn_in, interval)
    # Executed prices only. No fundamental-price fallback is treated as an observed market price.
    prices = frame["last_price"].to_numpy(dtype=float)
    returns = np.diff(np.log(prices))
    finite = returns[np.isfinite(returns)]
    volatility = float(np.std(finite, ddof=1)) if len(finite) > 1 else None
    centered = finite - np.mean(finite) if len(finite) else finite
    m2 = np.mean(centered**2) if len(finite) else 0
    kurtosis = float(np.mean(centered**4) / m2**2 - 3) if m2 > 0 else None
    depth = frame["bid_depth"] + frame["ask_depth"]
    impacts = [
        r["immediate_impact_ticks"]
        for r in simulation.exchange.execution_records
        if r["timestamp"] >= burn_in and r["immediate_impact_ticks"] is not None
    ]
    costs = [
        r["effective_cost_ticks"]
        for r in simulation.exchange.execution_records
        if r["timestamp"] >= burn_in and r["effective_cost_ticks"] is not None
    ]
    trades = [t for t in simulation.trades if t.timestamp > burn_in]

    def mean(x):
        return float(np.mean(x)) if len(x) else None

    spreads = frame["spread"].dropna()
    imbalance = frame["imbalance"].dropna()
    return {
        "volatility": volatility,
        "mean_spread": mean(spreads),
        "mean_depth": mean(depth),
        "two_sided_fraction": float(frame["spread"].notna().mean()),
        "mean_abs_imbalance": mean(np.abs(imbalance)),
        "volume": sum(t.quantity for t in trades),
        "trades": len(trades),
        "return_observations": len(finite),
        "return_q01": float(np.quantile(finite, 0.01)) if len(finite) else None,
        "return_q99": float(np.quantile(finite, 0.99)) if len(finite) else None,
        "excess_kurtosis": kurtosis,
        "return_acf1": autocorrelation(returns),
        "abs_return_acf1": autocorrelation(np.abs(returns)),
        "squared_return_acf1": autocorrelation(returns**2),
        "mean_immediate_impact": mean(impacts),
        "impact_observations": len(impacts),
        "mean_effective_cost": mean(costs),
        "insolvent_agents": sum(a.equity(simulation.mark_price) <= 0 for a in simulation.agents),
        "inactive_agents": sum(
            a.available_cash < simulation.mark_price and a.available_inventory == 0 for a in simulation.agents
        ),
    }


def sweep_impact(book, side, quantity):
    """Non-mutating hypothetical sweep. Missing depth is reported, never fabricated."""
    if (
        side not in {"buy", "sell"}
        or isinstance(quantity, bool)
        or not isinstance(quantity, int)
        or quantity <= 0
    ):
        raise ValueError("Invalid sweep")
    remaining, notional = quantity, 0
    opposite = "sell" if side == "buy" else "buy"
    for row in book.depth(2**31 - 1):
        if row["side"] != opposite:
            continue
        q = min(remaining, row["quantity"])
        notional += q * row["price"]
        remaining -= q
        if remaining == 0:
            break
    filled = quantity - remaining
    vwap = notional / filled if filled else None
    mid = book.mid_price
    return {
        "requested": quantity,
        "filled": filled,
        "unfilled": remaining,
        "vwap": vwap,
        "impact_ticks": (1 if side == "buy" else -1) * (vwap - mid)
        if mid is not None and vwap is not None
        else None,
    }


def bootstrap_mean(values, *, seed=2026, samples=2000):
    values = np.asarray(values, dtype=float)
    values = values[np.isfinite(values)]
    if len(values) < 2:
        return {
            "n": len(values),
            "mean": float(values[0]) if len(values) else None,
            "ci_low": None,
            "ci_high": None,
        }
    rng = np.random.default_rng(seed)
    means = np.mean(rng.choice(values, size=(samples, len(values)), replace=True), axis=1)
    low, high = np.quantile(means, [0.025, 0.975])
    return {"n": len(values), "mean": float(np.mean(values)), "ci_low": float(low), "ci_high": float(high)}


def paired_effect(control, treatment, **kwargs):
    control, treatment = np.asarray(control, dtype=float), np.asarray(treatment, dtype=float)
    if control.shape != treatment.shape:
        raise ValueError("Paired samples must have equal shape")
    good = np.isfinite(control) & np.isfinite(treatment)
    differences = treatment[good] - control[good]
    result = bootstrap_mean(differences, **kwargs)
    sd = np.std(differences, ddof=1) if len(differences) > 1 else 0
    result["paired_dz"] = float(np.mean(differences) / sd) if sd > 0 else None
    return result
