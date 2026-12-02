> Registro histórico anterior à migração de 07/11/2026. O motor atual é OCaml; consulte [MIGRATION_REPORT.md](../MIGRATION_REPORT.md).

# Auditoria anterior à implementação — 5 de novembro de 2026

Escopo: leitura integral de `src/{order_book,exchange,agents,simulation,metrics,storage}.py`, dashboard e quatro arquivos de testes. Baseline executado em CPython 3.12: **34 passed em 1,16 s**. A pasta recebida não possui metadados Git.

## Comportamentos corretos preservados

- Melhor preço, FIFO por chegada e execução ao preço do maker.
- Residual de limitadas permanece na fila, conservando prioridade.
- STP faz pré-varredura e rejeita integralmente o taker se alcançar uma ordem própria; não pula makers.
- Reservas de limitadas, melhoria de preço e cancelamento parcial estão corretos nos caminhos testados.
- Spread ausente em livro unilateral; volume conta cada trade uma vez. Desvio de preços era explicitamente descritivo, não volatilidade de retornos.
- Semente fixa e execução em blocos reproduzem o mesmo estado econômico; UUID/data são metadados não determinísticos.

## Falhas concretas identificadas

1. `SimulationConfig.__post_init__` aceita `float('nan')`/`inf` na volatilidade; posteriormente `round()` falha. Parâmetros comportamentais desconhecidos, probabilidades inválidas e intervalos invertidos passam sem validação.
2. `TrendFollowerAgent.decide` limita o tamanho **antes** de somar jitter de 0–3; ordens podem superar `max_order_quantity`.
3. Fundamentalista usa `randint(min, max//2)` em cotações passivas. Configuração válida como min=4/max=4 gera intervalo vazio.
4. Contexto fixa 24 preços recentes; `lookback > 24` do trend follower é silenciosamente truncado.
5. `_release_reservation` zera reserva negativa, escondendo corrupção contábil em vez de falhar.
6. `check_global_invariants` não verifica conservação de caixa/ações contra um baseline. Sua checagem final de IDs ativos é tautológica. Não verifica reconciliação dos fills com trades ou FIFO dentro de níveis.
7. Fundamental evolui por **decisão de agente**, não por unidade de tempo. Mudar atividade/população muda a difusão exógena, confundindo experimentos de composição/intensidade.
8. `total_volume` recalcula todo o histórico a cada snapshot, produzindo trabalho quadrático.

## Recursos ausentes (não tratados como bugs pré-existentes)

Rust, ordens a mercado IOC, log completo de eventos, latências de envio/cancelamento, ZI explícito, noise trader, market maker de duas pontas, choques configuráveis, monitoramento de insolvência, métricas de retornos/caudas/ACF, inferência entre sementes, protocolos, MySQL e Parquet. A interface recebida é Streamlit; não existe PHP a reaproveitar.

## Critério de validação da revisão

Manter os 34 testes, adicionar regressões para as falhas acima, verificar conservação e reservas após operações aleatórias, comparar Python/Rust após cada comando (ordens, fills, eventos, profundidade), comparar episódios completos e medir ambos com o mesmo workload e logging. Relatórios finais registram o que foi efetivamente executado.

## Fechamento

As oito falhas concretas foram corrigidas. A revisão acrescentou testes para parâmetros não finitos, limites de tamanho, intervalo passivo, lookback, liberação inválida, reconciliação global/individual, processo fundamental independente da atividade e volume incremental. Foram fortalecidos FIFO e reconciliação de fills/trades.

Durante a construção das novas métricas foram detectadas e corrigidas regressões de preenchimento de spreads ausentes, horário do evento de cancelamento e ordem do cálculo de choque/reversão. Essas regressões não pertenciam ao código original e receberam testes próprios. O build também precisou de ajuste para o carregador do macOS 27.

O fechamento registra **81 testes Python + 2 Rust**, piloto de 168 episódios, equivalência adicional de 28 episódios, MySQL e benchmark executados. Veja `docs/VALIDATION.md` para evidências e limitações.
