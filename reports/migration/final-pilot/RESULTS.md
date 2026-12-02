# Resultados sintéticos executados

Protocolo MG-2; 28 episódios; 2 sementes por cenário; horizonte 40; burn-in 10; motor ocaml.

ICs percentis de bootstrap pareado entre sementes, 2.000 reamostragens, 95%. Resultados exploratórios; sem correção para múltiplas comparações.

| Tratamento | Controle | Métrica | Diferença média | IC 95% | dz pareado | n |
|---|---|---|---:|---|---:|---:|
| trend_02 | zi_only | volatility | -0.0075665 | [-0.013201, -0.001932] | -0.94957 | 2 |
| trend_02 | zi_only | mean_spread | -0.60484 | [-0.66129, -0.54839] | -7.5761 | 2 |
| trend_02 | zi_only | mean_depth | 2.9355 | [-36.129, 42] | 0.053135 | 2 |
| trend_04 | zi_only | volatility | -0.0026796 | [-0.0028793, -0.0024799] | -9.4886 | 2 |
| trend_04 | zi_only | mean_spread | -0.47968 | [-0.61935, -0.34] | -2.4283 | 2 |
| trend_04 | zi_only | mean_depth | 146.03 | [128.48, 163.58] | 5.8843 | 2 |
| trend_08 | zi_only | volatility | -0.0066787 | [-0.01211, -0.0012473] | -0.8695 | 2 |
| trend_08 | zi_only | mean_spread | 0.43304 | [0.21222, 0.65385] | 1.3867 | 2 |
| trend_08 | zi_only | mean_depth | 466.05 | [462.32, 469.77] | 88.45 | 2 |
| makers_02 | zi_only | volatility | -0.0028983 | [-0.0087226, 0.0029261] | -0.35186 | 2 |
| makers_02 | zi_only | mean_spread | -0.18548 | [-0.32258, -0.048387] | -0.95667 | 2 |
| makers_02 | zi_only | mean_depth | 75.5 | [68.065, 82.935] | 7.18 | 2 |
| makers_04 | zi_only | volatility | -0.0064182 | [-0.012584, -0.00025227] | -0.73604 | 2 |
| makers_04 | zi_only | mean_spread | -0.23387 | [-0.35484, -0.1129] | -1.3671 | 2 |
| makers_04 | zi_only | mean_depth | 78 | [48.581, 107.42] | 1.8748 | 2 |
| low_liquidity | zi_only | volatility | -0.003694 | [-0.010738, 0.0033504] | -0.37079 | 2 |
| low_liquidity | zi_only | mean_spread | 0.2506 | [-0.25806, 0.75926] | 0.34836 | 2 |
| low_liquidity | zi_only | mean_depth | -146.1 | [-154.48, -137.71] | -12.317 | 2 |
| negative_shock | fundamental_control | volatility | 0.039527 | [0.031883, 0.047172] | 3.6561 | 2 |
| negative_shock | fundamental_control | mean_spread | 0.33406 | [0.29724, 0.37088] | 6.415 | 2 |
| negative_shock | fundamental_control | mean_depth | 37.516 | [33.355, 41.677] | 6.3749 | 2 |
| latency_03 | makers_04 | volatility | -0.0024226 | [-0.00375, -0.0010951] | -1.2905 | 2 |
| latency_03 | makers_04 | mean_spread | -0.22581 | [-0.32258, -0.12903] | -1.6499 | 2 |
| latency_03 | makers_04 | mean_depth | 24.581 | [23.419, 25.742] | 14.967 | 2 |
| latency_08 | makers_04 | volatility | -0.00031769 | [-0.0058965, 0.0052612] | -0.040267 | 2 |
| latency_08 | makers_04 | mean_spread | -0.17742 | [-0.6129, 0.25806] | -0.28808 | 2 |
| latency_08 | makers_04 | mean_depth | 69.823 | [57.226, 82.419] | 3.9194 | 2 |
| trend_rate_0.5 | trend_04 | volatility | -0.0031225 | [-0.010764, 0.0045187] | -0.28895 | 2 |
| trend_rate_0.5 | trend_04 | mean_spread | 0.36476 | [0.26452, 0.465] | 2.573 | 2 |
| trend_rate_0.5 | trend_04 | mean_depth | -63.871 | [-75.903, -51.839] | -3.7535 | 2 |
| trend_rate_2.0 | trend_04 | volatility | -0.0054689 | [-0.012971, 0.0020327] | -0.5155 | 2 |
| trend_rate_2.0 | trend_04 | mean_spread | 0.19857 | [0.19714, 0.2] | 98.288 | 2 |
| trend_rate_2.0 | trend_04 | mean_depth | 87.161 | [53.742, 120.58] | 1.8442 | 2 |
| noise_04 | zi_only | volatility | -0.00049334 | [-0.0063674, 0.0053808] | -0.059387 | 2 |
| noise_04 | zi_only | mean_spread | 0.0080645 | [-0.51613, 0.53226] | 0.010879 | 2 |
| noise_04 | zi_only | mean_depth | -37.645 | [-85.871, 10.581] | -0.55197 | 2 |

As observações independentes são sementes, não trades. A composição substitui ZI e mantém população, capital inicial e horizonte constantes. O choque altera somente o fundamental; preços negociados emergem do matching.

Spreads condicionam à existência de ambos os lados; consulte two_sided_fraction para avaliar seleção por falta de liquidez. Volatilidade usa último trade carregado na grade e inclui retornos zero em tempos sem negociação. Nenhum desses resultados estabelece comportamento de mercados reais.
