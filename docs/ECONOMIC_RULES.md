# Especificação econômica — versão MG-2

Um ativo, unidade indivisível, tick mínimo 1. Todos os agentes começam com caixa C₀ e estoque I₀. Não existem depósitos durante um episódio, emissão, margem, empréstimos, taxas ou descoberta. Transações conservam caixa e ações; patrimônio marcado pode variar com preço e não é uma quantidade conservada.

## Mercado contínuo

Compra limitada `(p,q)` encontra asks `a≤p`, por menor preço e depois sequência. Venda encontra bids `b≥p`, por maior preço e sequência. O preço executado é o do maker e q_fill é o mínimo dos resíduos. O residual do maker mantém sua sequência. O residual de limitada entrante ganha prioridade apenas na chegada ao livro.

Ordens a mercado são **IOC protegidas**: se não há proteção explícita, usa-se o pior preço visível no lado oposto no instante da chegada. A proteção é registrada em `price`, e `order_type='market'` distingue da limitada. Não há promessa de fill total. O residual nunca fica no livro. Sem liquidez, a ordem é cancelada sem trade. Compra reserva proteção×quantidade inteira: a regra é conservadora e pode rejeitar uma compra cujo fill parcial seria financeiramente possível. Proteção não é definida pelo fundamental. Cancelar só é permitido ao dono e só sobre ordens ativas.

Self-trade prevention: pré-varrer a liquidez que seria consumida; se alcançar ordem própria antes de cobrir q, rejeitar o taker inteiro, sem fills nem mudanças nas ordens antigas. Se liquidez de terceiros anterior cobrir q, a ordem própria posterior não bloqueia. Esta política foi preservada da versão original; alternativas cancel-maker/decrement-and-cancel alteram a microestrutura e não são intercambiáveis.

## Fundamental e agenda

Para cada tick t, `ε_t ~ Normal(0,1)`, `J_t` é um choque configurado em ticks:

`F_t = max(1, round(F_(t-1) + κ(A_(t-1) − F_(t-1)) + σ ε_t + J_t))`

`A_t = max(1, A_(t-1) + J_t)`.

O salto muda também a âncora e persiste; não injeta uma trajetória no preço de mercado. A ordem do cálculo evita amplificar J pela reversão. Preço fundamental é informação disponível aos agentes fundamentalistas; ZI só o usa como fallback inicial quando não há mercado. O piso em 1 e o arredondamento são restrições explícitas que alteram a distribuição em preços baixos.

Cada agente recebe um intervalo de decisão `D=max(1, round(U{1,…,5}/λ_tipo))`. λ controla intensidade relativa; há saturação por discretização para λ grande. Parâmetros padrão λ=1. O tempo simulado não é calibrado a milissegundos reais. Prioridade começa na **chegada**, depois da latência, e não no momento de decisão.

## Estratégias

As regras retornam intenções; somente a exchange decide aceitação, reserva e execução. Todos os tamanhos são limitados ao caixa disponível/preço para compras ou estoque disponível para vendas. Uma tentativa de lado sem recursos pode se tornar tentativa no lado oposto em Random/ZI/Noise: a probabilidade realizada é condicionada ao orçamento. Parâmetros desconhecidos/não finitos, probabilidades fora de [0,1] e intervalos de quantidade invertidos são rejeitados.

Referência `m=(bid+ask)/2` quando bilateral; caso contrário, último trade; na ausência deste, F. Cancelamentos de Random/ZI/Noise/Fundamentalist/Trend escolhem a ordem mais antiga quando o número aberto atinge o máximo ou com probabilidade c. Com latência, o máximo aberto é uma regra comportamental no instante da decisão; mensagens pendentes podem chegar mais tarde.

| Classe | Regra matemática e execução | Parâmetros separados em `default_params`/`agent_params` |
|---|---|---|
| Zero Intelligence | Lado Bernoulli(π); q uniforme discreto [q_min,q_max]; p=max(1,round(m)+U{−w,…,w}). Sem previsão de F ou tendência. | π=.5, q=1…12, w=5, c=.08, limite aberto=5 |
| Fundamentalist | e=F−m. Se \|e\|≥e_min, sinal de e define lado; q=min(q_max,round(q_min+α\|e\|)+U{0,…,4}). Com probabilidade a, compra a min(F,ask)/vende a max(F,bid); senão cota F−1/F+1. Sem edge, pode cotar passivamente nas mesmas margens, lado aleatório e q em [q_min,max(q_min,floor(q_max/2))]. | e_min=1, α=4, q=4…28, a=.85, cotação passiva=.35, c=.04 |
| Trend/Momentum | h=preço de último trade − preço mais antigo nos últimos L trades disponíveis. Se \|h\|≥h_min, segue sinal de h; q=min(q_max,max(1,round(q_min+β\|h\|))+U{0,…,3}). Compra no ask/vende no bid. Sem lado oposto cota round(m)±1. Sem 3 trades, cota passivamente F±2, q_min. Sem momentum suficiente, não age. | L=12 (sem truncamento silencioso), h_min=1, β=2, q=4…26, c=.04 |
| Market Maker | Centro de reserva r=m−k(I−I*). Envia cancelamentos das cotações antigas, bid=max(1,floor(r−s)) e ask=max(bid+1,ceil(r+s)), cada ponta com q_quote limitado aos recursos disponíveis. Não recebe estoque infinito ou prioridade especial. | k=.02, I*=500, s=2, q_quote=10 |
| Noise | Lado Bernoulli(π), q uniforme; p=max(1,round(m+η)), η~Normal(0,σ_noise²). Com probabilidade μ envia IOC com proteção p; caso contrário limitada p. Não observa tendência como sinal. | parâmetros ZI + σ_noise=4, μ=.35 |
| Random legado | Bernoulli de lado, q uniforme. Com probabilidade a cruza na melhor cotação oposta; caso contrário cota atrás da melhor própria por offset w. | q=4…24, a=.62, w=2, c=.045 |

Reinforcement Learning não foi adicionado. O baseline clássico, as regras de execução e a infraestrutura precisam permanecer auditáveis antes de incorporar uma política aprendida.

## Medidas e unidades

- Spread: ask−bid, ticks, **ausente** se um dos lados não existir. Fração bilateral mede essa disponibilidade separadamente.
- Profundidade: soma de quantidades residuais em todos os níveis, por lado. Desequilíbrio `(D_bid−D_ask)/(D_bid+D_ask)`, ausente em livro vazio.
- Volume: soma de q por trade, uma vez; participação por agente soma pontas e, globalmente, é 2×volume.
- Retornos: `r_t=log(P_t/P_(t−Δ))` na grade regular Δ=1, último trade carregado em períodos sem trade; nenhum preço fundamental é usado como trade. Antes do primeiro trade, retornos são ausentes.
- Volatilidade: desvio amostral dos retornos válidos, sem anualização. Quantis 1%/99%, curtose excedente descritiva `m4/m2²−3`, correlações de r, \|r\| e r² em lag 1. Constância/amostra insuficiente resulta em null, não zero inventado.
- Impacto imediato: sinal_taker×(mid_depois−mid_antes), quando ambos existem. Custo efetivo: sinal×(VWAP_fill−mid_antes). Não é impacto causal permanente. `sweep_impact` estima o custo de consumir um livro estático e relata quantidade faltante.
- Patrimônio: C+I×mark; mark usa midpoint, último trade, F nessa ordem. Exporta também `equity_x2` exato. Insolvência: patrimônio≤0; inatividade financeira: sem estoque disponível e caixa disponível abaixo de uma unidade ao mark. Como não há dívida e o ativo tem piso positivo, insolvência costuma ser zero: não se fabrica falência.
