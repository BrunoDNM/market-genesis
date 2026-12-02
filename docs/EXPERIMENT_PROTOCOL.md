# Protocolo experimental MG-2

Hipótese: composição e intensidade das estratégias alteram sistematicamente volatilidade e liquidez deste mercado de livro de ofertas.

## Unidade experimental e controles

Uma semente é uma replicação independente. Todos os cenários de uma mesma semente compartilham o stream fundamental e os streams de agentes com IDs comuns. População total 20; caixa 50.000 e estoque 500 por agente; F₀=100, κ=.02, σ=1.4 por tick; horizonte comum; mesmos limites operacionais. Composição substitui agentes ZI, preservando riqueza e população iniciais. Mudanças de composição alteram endogenamente decisões/trades, não o relógio ou a sequência de choques fundamentais.

Configuração padrão do runner: 20 seeds (0…19), 1.000 ticks, burn-in 100. Piloto entregue: 12 seeds (0…11), 300 ticks, burn-in 50, 168 episódios em 14 cenários. A execução padrão maior é um comando disponível; só se considera executada se houver manifesto/resultados correspondentes.

| Cenário | Composição/alteração | Comparação controlada |
|---|---|---|
| zi_only | 20 ZI | baseline |
| trend_02/04/08 | 2/4/8 trend substituem ZI | zi_only |
| makers_02/04 | 2/4 makers substituem ZI | zi_only |
| fundamental_control | 12 ZI + 4 fundamentalistas + 4 trend | controle do choque |
| negative_shock | mesmo controle; choque −30 no meio do horizonte, âncora também muda | fundamental_control |
| latency_03/08 | makers_04; latência de envio e cancelamento de 3/8 ticks | makers_04 |
| low_liquidity | zi_only; q_max ZI reduzido de 12 para 3 | zi_only |
| trend_rate_0.5/2.0 | trend_04; somente taxa de decisões do trend muda | trend_04 |
| noise_04 | 4 noise substituem ZI | zi_only |

Latência modifica conjuntamente envio e cancelamento; separar seus efeitos requer um fatorial adicional. “Liquidez baixa” é o nome do tratamento de tamanho de oferta; a liquidez efetiva é resultado, não condição imposta ao livro.

## Estimandos

Métricas principais por episódio: SD de retornos por tick; spread médio condicionado a bilateralidade; profundidade total média; fração de ticks com livro bilateral; volume pós burn-in. Métricas complementares incluem quantis/curtose/ACFs, desequilíbrio, custos/impactos e condições financeiras.

A amostragem escolhe a **última observação inteira de estado** até cada tick; nulls observados no spread são preservados. Só o preço de último trade tem carregamento econômico entre negociações. Os momentos do retorno são calculados sobre observações válidas, com contagem explícita. O desvio de preços do dashboard legado continua como descritivo separado.

Para cada cenário, disponibilizar todas as métricas por semente, boxplots com distribuição e IC 95% da média por bootstrap entre seeds. Para cada tratamento vs controle, alinhar pelo ID da seed e calcular `d_s=Y_trat,s−Y_cont,s`. Reportar média de d, IC percentil por 2.000 reamostragens pareadas (gerador NumPy, seed=2026), n de pares válidos e tamanho de efeito `dz=mean(d)/sd(d)`; dz é indefinido quando o denominador é zero. Não tratar trades/ticks como replicações independentes.

Estes intervalos são exploratórios e não corrigidos por comparações múltiplas. Não se usa IC cruzando zero para escolher parâmetros de execução, excluir sementes ou interromper uma condição. Não inferir monotonicidade quando tratamentos intermediários divergem. Uma conclusão confirmatória exigiria pré-registro de desfechos/contrastes, mais sementes, horizontes maiores, correção ou intervalos simultâneos e análise de sensibilidade.

## Reprodução

Da raiz do projeto, com ambiente/dependências e OCaml compilado:

```bash
python -m src.experiments --engine ocaml --seeds 12 --horizon 300 --burn-in 50 --output reports/pilot-ocaml
python -m src.experiments --engine python --seeds 12 --horizon 300 --burn-in 50 --output reports/pilot_python
python -m src.benchmark --count 5000 --repetitions 7 --output reports/benchmark-ocaml.json
```

Adicionar `--backend mysql` para persistência MySQL, com `MG_MYSQL_HOST/PORT/USER/PASSWORD/DATABASE` ou `MG_MYSQL_SOCKET`. Sem MySQL, o runner funciona integralmente com SQLite. Nenhum serviço externo de mercado é consultado.

Outputs: manifesto/versionamento, fingerprints, `runs.csv/parquet`, `aggregates.csv`, `effects.csv`, `distributions.png`, `RESULTS.md` e Parquet por run. Configurações completas acompanham cada execução no SQL. Benchmarks verificam equivalência antes de medir, alternam ordem dos motores e incluem logs/deltas na região medida; geração do workload, testes de invariantes e IO ficam fora.
