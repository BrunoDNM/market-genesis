# Arquitetura

## Responsabilidades

```mermaid
flowchart LR
    C[Configuração e sementes] --> S[Python: agenda de decisões e chegadas]
    S --> A[Agentes: intenções puras]
    A --> Q[Filas de latência]
    Q --> E[Exchange: validação, reservas e liquidação]
    E --> B[Livro Python ou OCaml / C ABI]
    B --> E
    S --> M[Grade temporal e métricas]
    M --> P[Parquet zstd e manifesto]
    E --> DB[MySQL: experimentos, execuções, trades e agregados]
    P --> UI[Dashboard Streamlit]
    DB --> UI
```

`src/order_book.py` é a referência executável, independente de carteiras. O núcleo nativo em `ocaml/lib/book.ml` mantém mapas ordenados `Map.Make(Int)` e nós FIFO duplamente encadeados. IDs/preços/quantidades/timestamps são tipos abstratos; lados, estados e eventos são variantes. Resultados de execução preservam snapshots imutáveis das ordens alteradas. Menor sequência de chegada ganha no mesmo preço. Consultas de níveis usam ordem da árvore; hash maps nunca decidem prioridade.

Preços/quantidades/timestamps de ordens têm domínio inteiro até 2³¹−1 em ambos os motores. Produtos preço×quantidade cabem em `i64`/BIGINT assinado. IDs `O00000001…` são únicos dentro do livro; no armazenamento, a chave inclui sessão/run. Caixa e estoque da exchange são inteiros Python. O patrimônio exato marcado ao midpoint é `equity_x2 = 2C + I(bid+ask)`, em meios ticks; floats dos gráficos e retornos são grandezas analíticas derivadas. Não há float na liquidação ou nas reservas.

O adaptador `src/backends.py` chama `market_genesis_native.Book`, que carrega a biblioteca OCaml com ctypes/C ABI e callbacks registrados e aplica somente deltas de ordens tocadas, trades novos, eventos novos e melhores cotações. Preserva referências de objetos `Order` retornados anteriormente. A mesma exchange realiza contabilidade em ambos os backends, evitando duas implementações de regras de saldo. OCaml nunca acessa uma carteira. `engine='ocaml'` exige a biblioteca compilada. `engine='rust'` é um alias explícito de compatibilidade; não carrega Rust nem troca silenciosamente para Python.

Inserção de nível: O(log L); inserção FIFO: O(1); busca de níveis executáveis: O(log L + K), limitada ao volume solicitado. Cancelamento localiza a ordem por hash e remove o nó FIFO em O(1); remover o último nó também remove o nível em O(log L). A referência Python ordena/varre níveis. Logs crescem com eventos. A ponte C/ctypes e os deltas JSON têm custo mensurável. Buffers são copiados/liberados, valores OCaml têm raízes de GC e threads externas são registradas por chamada. O runtime serializa callbacks; não se introduziu IPC. Handles são liberados explicitamente ou por finalizer Python. Multiprocessamento deve usar spawn; fork após iniciar o runtime não é suportado.

## Validação e liquidação

1. Validar lado, inteiros, agente e recursos disponíveis.
2. Reservar preço de proteção×quantidade para compras, quantidade para vendas.
3. Pré-varrer self-trading antes do primeiro fill. Rejeição libera toda a reserva.
4. Executar ao preço do maker. Para cada fill q,p: comprador perde pq de caixa/ganha q ações; vendedor recebe pq/perde q. Comprador libera `limite_compra*q` de reserva; vendedor libera q.
5. Residual limitado permanece reservado. Residual IOC é cancelado e liberado.
6. Verificar recursos dos participantes. No fim de cada bloco, verificar reservas, conservação global, reconciliação de cada carteira e fills com o histórico de trades.

Invariantes também são executadas após **cada operação** nos testes aleatórios. Chamadas diretas ao livro não liquidam carteiras; uma exchange deve ser dona exclusiva de seu livro e de agentes inicialmente novos. Os objetos Python de carteira são inspecionáveis; edição externa é detectada pela reconciliação, mas não é uma operação suportada.

## Tempo e aleatoriedade

Agenda única `heapq` ordenada por `(tempo_inteiro, sequência_global)`. Eventos são decisões ou chegadas de mensagens. Decisões e chegadas simultâneas obedecem ordem de inserção. Envio e cancelamento possuem latências independentes e fixas por cenário. Uma mensagem em trânsito não reserva recursos; recebe validação na chegada. Ordens podem executar antes de seu cancelamento chegar; cancelamentos duplicados/tardios são rejeitados e registrados.

Há streams independentes para fundamental, comportamento por ID estável e agenda por ID estável. O processo exógeno avança por tick, mesmo sem decisões naquele instante. Adicionar agentes preserva os streams dos IDs comuns. O estado econômico depende apenas da configuração, semente e versão do código/dependências. UUID e data de sessão são metadados. Floating point na formação de sinais/processo estocástico limita promessas de igualdade bit a bit entre plataformas; Python/OCaml recebem os mesmos comandos inteiros no mesmo ambiente.

`total_events` é limite operacional; protocolos usam `max_time` comum, descartando mensagens que só chegariam depois do horizonte. O runner falha se o limite de eventos impedir alcançar o horizonte. Execução em blocos e pausa não consomem sorteios extras. A configuração é copiada ao construir a simulação.

## Persistência e interface

- `Storage`: SQLite legado para sessões interativas, com migração aditiva de `order_type`.
- `ResearchStore`: DB-API, consultas parametrizadas e transações para MySQL ou SQLite. Uma run substituída tem trades e registro substituídos na mesma transação; falhas fazem rollback. Colisão de fingerprint é erro.
- `sql/research.sql`: parâmetros completos em JSON, seeds, backend, fingerprint e referência ao experimento; trades em BIGINT; agregados e efeitos em JSON. As FKs e checks validam integridade básica. Use InnoDB no MySQL.
- Parquet/zstd: ordens, trades, eventos, snapshots de mercado/patrimônio, execuções e rejeições, por experimento/cenário/semente. O relógio amostrado também é exportado.
- Manifesto: protocolo, todas as configurações, versões, plataforma e SHA-256 dos módulos, núcleo OCaml, ponte C, lockfile, configuração de build e esquema. Finais econômicos recebem fingerprint. Outputs não são dados reais.
- Dashboard existente preservado: seleção de motores/agentes/latências e aba de distribuições/efeitos com leitura local ou MySQL. Não havia uma interface PHP; reescrever a UI não acrescentaria capacidade científica.

Arquivos Parquet e transação SQL não formam uma transação distribuída. Uma falha pode deixar arquivos órfãos; a run só é indexada após a exportação. Os artefatos particionados usam hash do experimento para evitar sobrescrever dados de outra versão. Históricos ficam em memória durante um episódio: processamento realmente ilimitado requer escrita incremental e políticas de retenção.

## Referências técnicas consultadas

- [OCaml: Interfacing C](https://ocaml.org/manual/5.3/intfc.html): runtime embutido, callbacks, raízes e registro de threads.
- [Dune: executable linking modes](https://dune.readthedocs.io/en/stable/reference/dune/executable.html): objeto nativo completo para ligar a um host C.
- [OPAM: dependencies](https://ocaml.org/docs/managing-dependencies): switch isolado e dependências fixadas.
- [Transações MySQL](https://dev.mysql.com/doc/refman/8.4/en/commit.html): commit/rollback preservados.

Fontes/build antigos e referências Rust estão arquivados em `reports/migration/`;
`docs/VALIDATION.md` permanece um registro histórico. As medições atuais e os
limites de validação por plataforma estão em `MIGRATION_REPORT.md`.
