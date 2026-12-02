# Resultados sintéticos executados

Protocolo MG-2; 168 episódios; 12 sementes por cenário; horizonte 300; burn-in 50; motor rust.

ICs percentis de bootstrap pareado entre sementes, 2.000 reamostragens, 95%. Resultados exploratórios; sem correção para múltiplas comparações.

| Tratamento | Controle | Métrica | Diferença média | IC 95% | dz pareado | n |
|---|---|---|---:|---|---:|---:|
| trend_02 | zi_only | volatility | 0.030518 | [-0.0027897, 0.092268] | 0.29998 | 12 |
| trend_02 | zi_only | mean_spread | -0.05891 | [-0.11131, -0.010958] | -0.63312 | 12 |
| trend_02 | zi_only | mean_depth | -74.701 | [-89.136, -60.116] | -2.7479 | 12 |
| trend_04 | zi_only | volatility | 0.15781 | [0.057679, 0.26313] | 0.80947 | 12 |
| trend_04 | zi_only | mean_spread | -0.022348 | [-0.11008, 0.058842] | -0.14436 | 12 |
| trend_04 | zi_only | mean_depth | -13.894 | [-26.436, 1.2336] | -0.53772 | 12 |
| trend_08 | zi_only | volatility | 0.10401 | [0.0296, 0.19095] | 0.6969 | 12 |
| trend_08 | zi_only | mean_spread | -0.051986 | [-0.21247, 0.091373] | -0.18023 | 12 |
| trend_08 | zi_only | mean_depth | 199.13 | [122.62, 266.2] | 1.4412 | 12 |
| makers_02 | zi_only | volatility | -0.0027141 | [-0.0042264, -0.0010629] | -0.9253 | 12 |
| makers_02 | zi_only | mean_spread | -0.040505 | [-0.094954, 0.014617] | -0.38973 | 12 |
| makers_02 | zi_only | mean_depth | 17.401 | [5.6544, 28.647] | 0.83219 | 12 |
| makers_04 | zi_only | volatility | -0.0044466 | [-0.0060501, -0.0029072] | -1.575 | 12 |
| makers_04 | zi_only | mean_spread | -0.091965 | [-0.13679, -0.04282] | -1.0464 | 12 |
| makers_04 | zi_only | mean_depth | 31.101 | [23.552, 38.47] | 2.3153 | 12 |
| low_liquidity | zi_only | volatility | -0.00011262 | [-0.0018525, 0.0016689] | -0.03447 | 12 |
| low_liquidity | zi_only | mean_spread | 0.26338 | [0.21524, 0.31508] | 2.7454 | 12 |
| low_liquidity | zi_only | mean_depth | -264.73 | [-273.63, -254.73] | -14.834 | 12 |
| negative_shock | fundamental_control | volatility | 0.012342 | [0.0097768, 0.014966] | 2.4833 | 12 |
| negative_shock | fundamental_control | mean_spread | 0.034477 | [-0.014416, 0.079163] | 0.40905 | 12 |
| negative_shock | fundamental_control | mean_depth | 40.256 | [29.33, 51.474] | 2.0209 | 12 |
| latency_03 | makers_04 | volatility | 0.0013759 | [0.0008359, 0.0018868] | 1.3927 | 12 |
| latency_03 | makers_04 | mean_spread | 0.12749 | [0.082005, 0.17398] | 1.5064 | 12 |
| latency_03 | makers_04 | mean_depth | 36.199 | [28.975, 44.35] | 2.5806 | 12 |
| latency_08 | makers_04 | volatility | -0.0013874 | [-0.0023273, -0.00056108] | -0.84355 | 12 |
| latency_08 | makers_04 | mean_spread | -0.033533 | [-0.11754, 0.054449] | -0.20801 | 12 |
| latency_08 | makers_04 | mean_depth | 241.51 | [230.56, 251.52] | 12.316 | 12 |
| trend_rate_0.5 | trend_04 | volatility | -0.10875 | [-0.2434, 0.043619] | -0.40871 | 12 |
| trend_rate_0.5 | trend_04 | mean_spread | 0.01432 | [-0.088915, 0.10794] | 0.077726 | 12 |
| trend_rate_0.5 | trend_04 | mean_depth | -64.862 | [-86.82, -40.233] | -1.4906 | 12 |
| trend_rate_2.0 | trend_04 | volatility | 0.12319 | [-0.022427, 0.26071] | 0.46099 | 12 |
| trend_rate_2.0 | trend_04 | mean_spread | -0.12019 | [-0.26016, 0.0049757] | -0.50347 | 12 |
| trend_rate_2.0 | trend_04 | mean_depth | 15.682 | [-25.458, 53.838] | 0.21841 | 12 |
| noise_04 | zi_only | volatility | 0.001044 | [-0.00063171, 0.0028276] | 0.32485 | 12 |
| noise_04 | zi_only | mean_spread | 0.09082 | [0.028876, 0.1524] | 0.77979 | 12 |
| noise_04 | zi_only | mean_depth | -39.661 | [-55.04, -24.414] | -1.3692 | 12 |

As observações independentes são sementes, não trades. A composição substitui ZI e mantém população, capital inicial e horizonte constantes. O choque altera somente o fundamental; preços negociados emergem do matching.

Spreads condicionam à existência de ambos os lados; consulte two_sided_fraction para avaliar seleção por falta de liquidez. Volatilidade usa último trade carregado na grade e inclui retornos zero em tempos sem negociação. Nenhum desses resultados estabelece comportamento de mercados reais.
