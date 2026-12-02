> Registro histórico anterior à migração de 07/11/2026. O motor atual é OCaml; consulte [MIGRATION_REPORT.md](../MIGRATION_REPORT.md).

# Validação executada — 5 de novembro de 2026

Ambiente: macOS 27.0.1 arm64, CPython 3.12.14, Rust/Cargo 1.90.0, PyO3 0.27.1, build release com debug sections preservadas. Versões completas em `reports/environment.txt`, `requirements-lock.txt` e `rust/Cargo.lock`.

## Correção

- Baseline recebido: **34 testes passaram** antes de programar.
- Suíte final: **81 testes Python passaram, sem skips**, incluindo MySQL, dashboard, migração SQLite, overflow, STP atômico, IOC parcial, FIFO, cancelamentos, recursos, conservação e reconciliação. Log: `reports/test_results.txt`.
- **2 testes nativos Rust passaram**. Log: `reports/rust_tests.txt`.
- Ruff e Clippy (`--all-targets -- -D warnings`) passaram.
- Equivalência diferencial: 8 seeds × 350 comandos aleatórios; compara ordens, trades, eventos, profundidade e volume depois de cada operação. Invariantes do livro são verificadas a cada comando.
- Contabilidade aleatória: 4 seeds × 150 operações em cada backend; reservas, caixa e estoque verificados após cada tentativa, incluindo rejeições.
- Episódio com todos os novos tipos, latências e choque: Python/Rust idênticos, inclusive execução em blocos.
- Reprodução científica adicional: **28 episódios (14 cenários × seeds 0 e 1)** refeitos em Python contra Parquet das execuções Rust. Ordens, trades, eventos, snapshots de mercado e patrimônio iguais exatamente. Registro: `reports/pilot/reproduction.json`.
- Hash dos fontes em manifesto, reprodução e benchmark corresponde à versão entregue: `2dfa13732f070d7e8be6ae649a796fed600889c2901555963300397ceee995d2`.

## Piloto executado

**14 cenários × 12 seeds = 168 episódios**, horizonte 300 ticks, burn-in 50, amostragem Δ=1. Matching Rust e estratégias Python. **191.204 trades** sintéticos persistidos no MySQL 26.10.0, em servidor descartável apenas por socket, sem rede. Não foram usados bancos preexistentes.

O banco contém 1 experimento, 168 runs e 1 agregado com todos os contrastes. MySQL testou idempotência, leitura e rollback após falha injetada entre DELETE e INSERT. Cópia offline para SQLite passou na checagem de FKs; contagens em `reports/pilot/mysql_validation.json`. Dump SQL em `reports/pilot/mysql.sql`; índice offline em `research.db`. Eventos extensos e históricos permanecem em Parquet/zstd.

O dump foi restaurado em outro banco descartável: **168 runs, 191.204 trades e zero fingerprints divergentes** (`reports/mysql_restore.txt`). O servidor de validação foi desligado após a conferência; os artefatos e o índice offline permanecem disponíveis.

O dashboard passou por AppTest de criação/avanço de episódio com novos agentes e por verificação adicional de seleção Rust e consulta MySQL dos resultados finais (`reports/dashboard_mysql.txt`). Os gráficos científicos foram renderizados e inspecionados visualmente.

## Resultados exploratórios

Consulte `reports/pilot/RESULTS.md`, distribuições, CSV por run e efeitos completos. Alguns contrastes, sempre pareados por seed:

- 4 trend substituindo ZI: diferença de volatilidade por tick **+0,15781**, IC 95% **[0,057679; 0,26313]**. Não há evidência de monotonicidade simples: 8 trend apresentam efeito médio menor neste piloto.
- 4 makers substituindo ZI: volatilidade **−0,0044466**, IC **[−0,0060501; −0,0029072]**; profundidade **+31,101 ações**, IC **[23,552; 38,470]**.
- Choque fundamental −30: volatilidade **+0,012342**, IC **[0,0097768; 0,014966]** contra a mesma composição sem choque.

Esses números são resultados do modelo e dos parâmetros executados. CIs são bootstrap percentil com 2.000 reamostragens entre seeds e sem correção por múltiplos testes. Mudanças de latência não produziram efeitos monotônicos. Maior profundidade com cancelamentos lentos pode refletir acúmulo de ofertas, sem representar melhor liquidez executável próxima ao preço. O gráfico não impõe bolhas, crashes ou trajetória de preços.

## Benchmark Python versus Rust

Workload seed 8731, logs ativos, API pública idêntica; inclui ponte PyO3/JSON e atualização incremental dos objetos. Equivalência foi verificada antes de medir. Sete repetições pareadas com ordem alternada, warm-up, `perf_counter_ns`, sem IO ou geração de comandos na região medida. Medição final feita sem piloto concorrente.

| Livro | Comandos | Mediana Python | Mediana Rust | Speedup pareado médio Rust | IC 95% |
|---|---:|---:|---:|---:|---|
| Raso, 10 níveis iniciais/lado | 5.020 | 0,036652 s | 0,082919 s | 0,44655× | [0,44132; 0,45564] |
| Profundo, 1.000 níveis iniciais/lado | 7.000 | 0,125159 s | 0,110043 s | 1,13954× | [1,13553; 1,14486] |

**Rust ficou mais lento no livro raso e mais rápido no profundo.** O custo da interface domina operações pequenas. O engine mantém correção e dá uma base nativa eficiente, mas não foi demonstrado ganho universal. Os ICs descrevem repetição nesta máquina, não variabilidade entre máquinas/cargas. Dados brutos/checksums em `reports/benchmark.json`.

## Não executado / fora do escopo validado

- A configuração padrão maior de 20 seeds e 1.000 ticks não foi executada; o piloto acima foi executado integralmente.
- CI remoto Linux/MySQL 8.4 foi configurado, mas não disparado: a pasta recebida não tem repositório Git remoto. A integração local foi testada em MySQL 26.10.0.
- Não houve calibração ou comparação com dados financeiros reais, validação de comportamento humano, teste de produção, concorrência, rede, stress prolongado ou prova formal.
- PHP e Reinforcement Learning não foram adicionados. A interface existente foi preservada e os modelos clássicos ficaram verificáveis.

Limitações econômicas, estatísticas e de infraestrutura estão em `docs/LIMITATIONS.md`.
