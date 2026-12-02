from pathlib import Path

import pytest

from streamlit.testing.v1 import AppTest


@pytest.mark.parametrize("engine", ["python", "ocaml"])
def test_dashboard_loads_and_can_select_classical_agents(tmp_path, monkeypatch, engine):
    monkeypatch.setenv("MARKET_GENESIS_DB", str(tmp_path / "dashboard.db"))
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=20)
    app.run()
    assert not app.exception
    assert "Experimentos" in [t.label for t in app.tabs]
    next(x for x in app.selectbox if x.label == "Motor").select(engine).run()
    inputs = {x.label: x for x in app.number_input}
    inputs["ZI"].set_value(2)
    inputs["Noise"].set_value(2)
    inputs["Makers"].set_value(2)
    next(x for x in app.button if x.label == "Criar nova simulação").click().run()
    assert not app.exception
    next(x for x in app.button if x.label == "▶ Iniciar e avançar").click().run()
    assert not app.exception
