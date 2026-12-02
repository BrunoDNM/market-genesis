# Market Genesis — laboratório de microestrutura

Mercado sintético de um ativo com livro contínuo preço-tempo, referência Python e motor Rust/PyO3, cinco famílias de agentes clássicos e experimentos pareados entre sementes. Caixa, estoque, reservas e liquidação usam inteiros. Resultados não são dados de mercado real.

A auditoria da implementação recebida está em [docs/AUDIT.md](AUDIT.md). As regras e as mudanças são especificadas em [ECONOMIC_RULES.md](ECONOMIC_RULES.md), [ARCHITECTURE.md](ARCHITECTURE.md), [EXPERIMENT_PROTOCOL.md](EXPERIMENT_PROTOCOL.md) e [LIMITATIONS.md](LIMITATIONS.md).

## Preparar e executar

Requer Python 3.11+ (validado em 3.12) e Rust 1.90.0. Da raiz `Market Genesis`:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-research.txt
make build
make test
make dashboard
```

`requirements-lock.txt` registra versões Python do ambiente validado; `rust/Cargo.lock` e `rust-toolchain.toml` fixam o build Rust. Se houver `uv`, use `uv pip install --python .venv/bin/python -r requirements-research.txt`. A toolchain desta execução foi instalada em `.toolchain/`, sem alterar o PATH global. `scripts/dev.sh` a detecta; em outra máquina usa o Rust instalado normalmente. `.venv`, `.toolchain` e targets não são arquivos-fonte.

O dashboard Streamlit preserva sessões/exports anteriores, permite escolher Rust/Python, ZI, fundamentalistas, trend followers, market makers, noise e o agente Random legado. Expõe latências e consulta distribuições/efeitos na aba **Experimentos**, a partir de relatórios locais ou MySQL. A UI recebida não era PHP; foi reaproveitada.

Sem Rust, `python -m pytest -q` permite validar o caminho Python e pula testes nativos quando a extensão não existe. `make test` exige que ela carregue e então executa a suíte Python e os testes Rust. Não há fallback silencioso ao selecionar o motor Rust.

## Um episódio por código

```python
from src.simulation import Simulation, SimulationConfig

sim = Simulation(SimulationConfig(
    engine="rust", seed=42, total_events=100_000, max_time=300,
    num_random_traders=0, num_fundamentalists=4, num_trend_followers=4,
    num_zi_traders=8, num_market_makers=2, num_noise_traders=2,
    send_latency=2, cancel_latency=3, shocks=((150, -30),),
    agent_params={"trend": {"lookback": 30}},
))
sim.run_to_end()
sim.exchange.check_global_invariants()
```

`total_events` é o limite operacional e `max_time` determina o horizonte comparável. As ordens a mercado da API são IOC protegidas:

```python
order = sim.exchange.place_market_order(
    sim.agents[0].agent_id, "buy", 5,
    protection_price=110, timestamp=sim.current_time,
)
```

Toda compra reserva proteção×quantidade e toda venda reserva ações. Ordens com recursos insuficientes são rejeitadas. Não há vendas descobertas ou alavancagem. A marcação exata em meios ticks está em `equity_x2`; retornos e gráficos são medidas derivadas.

## Experimentação reproduzível

```bash
make pilot
make benchmark
sh scripts/dev.sh python scripts/verify_reproduction.py reports/pilot --seeds 0 1
```

O piloto usa **14 cenários × 12 sementes = 168 episódios**, 300 ticks e burn-in de 50. Compara ZI, participação crescente de trend/makers, choque fundamental, latência, tamanho das ofertas, intensidade de trend e noise. População, capital e horizonte permanecem fixos. Há distribuições completas, ICs de bootstrap entre sementes, diferenças pareadas e tamanhos de efeito.

O protocolo padrão maior, disponível para investigação posterior, usa 20 sementes e 1.000 ticks:

```bash
sh scripts/dev.sh python -m src.experiments --engine rust --output reports/full
```

`reports/pilot/RESULTS.md`, `runs.csv`, `effects.csv`, `aggregates.csv`, `manifest.json` e `distributions.png` registram a execução entregue. Parquet/zstd contém eventos, ordens, trades, carteiras, rejeições e séries temporais por run. O manifesto inclui versões, todas as configurações e hash dos fontes. `reproduction.json` registra comparações adicionais com Python.

`reports/benchmark.json` contém tempos brutos, ambiente, workload/checksum, equivalência e IC dos speedups. Mede a API Python pública com logging e custo de PyO3/deltas; a região medida exclui geração de comandos, IO e verificação. Ganhos dependem de profundidade: não se pressupõe que Rust ganhe em livros pequenos.

## MySQL

Crie um banco vazio com um usuário autorizado e configure as variáveis. As tabelas são inicializadas pelo runner; o DDL também está em `sql/research.sql`.

```bash
export MG_MYSQL_HOST=127.0.0.1
export MG_MYSQL_PORT=3306
export MG_MYSQL_DATABASE=market_genesis
export MG_MYSQL_USER=market_genesis
# Defina MG_MYSQL_PASSWORD no ambiente; não salve credenciais no repositório.
sh scripts/dev.sh python -m src.experiments --backend mysql \
  --seeds 12 --horizon 300 --burn-in 50 --output reports/pilot
```

Também suporta `MG_MYSQL_SOCKET`. Parâmetros/configuração, execuções, trades e agregados ficam no MySQL; dados extensos ficam em Parquet. Sem serviço MySQL, o backend padrão SQLite funciona offline. O dashboard interativo mantém seu SQLite legado em `data/market_genesis.db` (alterável por `MARKET_GENESIS_DB`).

O piloto entregue foi validado em MySQL descartável, isolado por socket e sem rede. O dump `reports/pilot/mysql.sql` permite importar seus registros em outro servidor; a cópia SQLite offline está em `reports/pilot/research.db`. Nenhum banco preexistente do usuário foi usado. O servidor descartável é desligado ao fim.

Para incluir integração MySQL nos testes, use um banco descartável configurado pelas mesmas variáveis:

```bash
MARKET_GENESIS_MYSQL_TEST=1 sh scripts/dev.sh python -m pytest -q
```

## Estrutura e validação

- `src/order_book.py`, `rust/src/lib.rs`, `src/backends.py`: matching, IOC, STP, FIFO, IDs e eventos.
- `src/exchange.py`: reservas, liquidação e reconciliação de carteiras.
- `src/agents.py`, `src/simulation.py`: estratégias parametrizadas, agenda e choques.
- `src/research_metrics.py`, `src/experiments.py`: grade temporal, métricas, experimentos e inferência.
- `src/research_storage.py`, `sql/research.sql`: persistência transacional e Parquet.
- `src/research_ui.py`, `app.py`: dashboard e consulta de experimentos.
- `tests/`: regressões, sequências aleatórias, equivalência, conservação, armazenamento, rollback e UI.

Consulte [docs/VALIDATION.md](VALIDATION.md) para resultados dos checks e etapas não executadas. O workflow de CI é fornecido em `.github/workflows/tests.yml`; sua execução remota depende de publicar o repositório. Não foi adicionado Reinforcement Learning.
