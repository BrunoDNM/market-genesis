# Market Genesis

Market Genesis lets you watch artificial traders place, cancel and match orders in a one-asset market. It explores how trading rules and agent behavior affect price swings and the quantity available to trade. The dashboard runs a simulation you can change and inspect as it evolves.

## What the simulation found

- In the archived **168-episode Rust pilot**, replacing four random traders with market makers lowered volatility and increased average displayed depth by **31.10 simulated shares**. Adding trend followers raised volatility in some settings, with no simple pattern as their number increased.
- A negative shock to the simulated asset value increased volatility relative to the same trader mix without the shock. An OCaml pilot also showed an increase with a shorter horizon and two seeds.
- The migration record documents exact agreement between Python and OCaml on the 28 short pilot replays checked.

All results come from simulated orders and trades under chosen rules. The historical pilot and shorter OCaml run use different horizons and sample sizes. They provide no estimates of effects in real markets.

![Distributions from the 168-episode synthetic pilot](reports/pilot/distributions.png)

## Run the Python demo

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-research.txt
python -m streamlit run app.py --server.address 127.0.0.1
```

Select **python** as the engine. See the [technical guide](TECHNICAL.md) for the OCaml build, pilot commands and archived evidence. [Economic and experimental limitations](docs/LIMITATIONS.md).

The project code is available under the [MIT License](LICENSE).
