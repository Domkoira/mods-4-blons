# EDGE model validation report

Walk-forward, 2435 games, seasons 2018–2026, against nflverse closing lines. Every prediction, stage-2 map, single-family model, information slope c and push table for season S is fit on data before S. Posterior probabilities use an expanding-window c, so they start one season later.

## 1. Are the two model families independent?

G3 requires an **EPA-only** family and a **points-only** family to sit on the same side of the market. That check only adds information if the families are not near-copies of each other.

| | Spread | Total |
|---|---|---|
| Correlation of predictions | 0.832 | 0.749 |
| Correlation of deviations from the market | 0.492 | 0.799 |
| Correlation of forecast errors | 0.968 | 0.987 |
| Same-side agreement rate | 67.8% | 77.4% |
| Agreement implied by that correlation (bivariate normal) | 66.4% | 79.5% |
| Combined model's correlation with EPA family (deviation) | 0.933 | 0.982 |
| Combined model's correlation with points family (deviation) | 0.739 | 0.869 |
| c, EPA-only family [90% CI] | +0.132 [-0.001, +0.265] | +0.027 [-0.100, +0.179] |
| c, points-only family [90% CI] | -0.046 [-0.185, +0.078] | -0.035 [-0.158, +0.094] |
| c, combined model [90% CI] | +0.097 [-0.057, +0.234] | +0.004 [-0.131, +0.167] |
| c, combined, families AGREE [90% CI] | +0.054 [-0.100, +0.210] | -0.011 [-0.153, +0.132] |
| c, combined, families DISAGREE [90% CI] | +0.506 [+0.070, +0.980] | +0.477 [-0.218, +1.229] |
| Joint regression: EPA coefficient | +0.207 [+0.066, +0.346] | +0.158 [-0.040, +0.367] |
| Joint regression: points coefficient | -0.139 [-0.289, -0.003] | -0.152 [-0.330, +0.029] |
| n agree / disagree | 1652 / 783 | 1885 / 550 |

## 2. Probability quality: calibration, Brier, log loss

Binary events conditional on no push / no tie, evaluated on the same games for every predictor. `mkt` = power de-vigged closing price; `model` = raw combined model; `epa`/`pts` = single families; `post` = the market-anchored posterior EDGE actually uses. Calibration slope < 1 means over-confident.

**spread** (seasons 2019–2026)

| Predictor | n | Brier | Brier skill vs market | Log loss | Δ log loss vs market | ECE | Calib. slope | Calib. intercept | Accuracy |
|---|---|---|---|---|---|---|---|---|---|
| mkt | 2118 | 0.2495 | +0.00% | 0.6922 | +0.0000 | 0.030 | 1.64 | -0.039 | 52.4% |
| model | 2118 | 0.2561 | -2.63% | 0.7059 | +0.0138 | 0.076 | 0.06 | -0.039 | 50.7% |
| epa | 2118 | 0.2565 | -2.82% | 0.7071 | +0.0149 | 0.070 | 0.10 | -0.038 | 50.2% |
| pts | 2118 | 0.2604 | -4.38% | 0.7159 | +0.0237 | 0.089 | -0.02 | -0.040 | 49.0% |
| post | 2118 | 0.2496 | -0.02% | 0.6923 | +0.0001 | 0.029 | 1.19 | -0.039 | 52.4% |

**total** (seasons 2019–2026)

| Predictor | n | Brier | Brier skill vs market | Log loss | Δ log loss vs market | ECE | Calib. slope | Calib. intercept | Accuracy |
|---|---|---|---|---|---|---|---|---|---|
| mkt | 2149 | 0.2499 | +0.00% | 0.6930 | +0.0000 | 0.020 | 0.90 | -0.024 | 50.8% |
| model | 2149 | 0.2566 | -2.67% | 0.7070 | +0.0140 | 0.074 | 0.05 | -0.028 | 50.7% |
| epa | 2149 | 0.2570 | -2.84% | 0.7079 | +0.0149 | 0.077 | 0.09 | -0.032 | 50.5% |
| pts | 2149 | 0.2597 | -3.91% | 0.7137 | +0.0208 | 0.073 | -0.05 | -0.019 | 50.5% |
| post | 2149 | 0.2500 | -0.02% | 0.6931 | +0.0001 | 0.012 | 0.69 | -0.024 | 51.0% |

**moneyline** (seasons 2019–2026)

| Predictor | n | Brier | Brier skill vs market | Log loss | Δ log loss vs market | ECE | Calib. slope | Calib. intercept | Accuracy |
|---|---|---|---|---|---|---|---|---|---|
| mkt | 2161 | 0.2103 | +0.00% | 0.6078 | +0.0000 | 0.020 | 1.00 | -0.078 | 66.5% |
| model | 2161 | 0.2177 | -3.49% | 0.6252 | +0.0174 | 0.033 | 1.09 | -0.048 | 64.6% |
| epa | 2161 | 0.2175 | -3.40% | 0.6249 | +0.0171 | 0.033 | 1.11 | -0.048 | 64.9% |
| pts | 2161 | 0.2245 | -6.75% | 0.6401 | +0.0323 | 0.028 | 1.04 | -0.045 | 63.2% |
| post | 2161 | 0.2106 | -0.13% | 0.6086 | +0.0008 | 0.025 | 1.03 | -0.082 | 66.5% |

## 3. Out-of-sample accuracy

| Predictor | Margin RMSE | Margin MAE | ATS hit rate (vs close) | Total RMSE | Total MAE | O/U hit rate |
|---|---|---|---|---|---|---|
| Market (closing line) | 12.69 | 9.79 | — | 13.22 | 10.43 | — |
| Combined model | 12.94 | 10.05 | 50.6% | 13.59 | 10.72 | 50.4% |
| EPA-only family | 12.96 | 10.06 | 50.8% | 13.59 | 10.72 | 50.6% |
| Points-only family | 13.18 | 10.24 | 48.7% | 13.71 | 10.83 | 50.9% |

Straight-up winner: market 66.3%, model 64.8%. ATS hit rate when both families agree: 49.9% (n=1611). Break-even at −110 is 52.4%.

## 4. Performance by market and price / line range (raw model side, flat stakes, closing prices)

**Spread by |model − line|**

| absdev | n | hit | ROI | ROI se | c |
|---|---|---|---|---|---|
| [0, 1) | 705 | 50.2% | -3.0% | 3.6% | -0.765 |
| [1, 2) | 608 | 52.3% | +1.0% | 3.9% | +0.428 |
| [2, 3) | 424 | 48.6% | -6.3% | 4.7% | -0.032 |
| [3, 5) | 452 | 50.0% | -3.6% | 4.5% | +0.073 |
| [5, 100) | 187 | 52.9% | +1.6% | 7.0% | +0.129 |

**Spread by line band**

| lineband | n | hit | ROI | ROI se | c |
|---|---|---|---|---|---|
| 0-3 | 865 | 51.6% | -0.2% | 3.3% | +0.478 |
| 3.5-7 | 949 | 49.8% | -3.8% | 3.1% | -0.051 |
| 7.5-10 | 320 | 47.5% | -9.0% | 5.4% | -0.168 |
| 10.5+ | 242 | 54.5% | +4.7% | 6.2% | -0.013 |

**Spread: model on favourite vs underdog**

| fav_side | n | hit | ROI | ROI se | c |
|---|---|---|---|---|---|
| favourite | 866 | 48.3% | -6.7% | 3.3% | +0.244 |
| underdog | 1510 | 52.0% | +0.2% | 2.5% | +0.085 |

**Totals by |model − line|**

| absdev | n | hit | ROI | ROI se | c |
|---|---|---|---|---|---|
| [0, 1) | 663 | 49.2% | -5.1% | 3.8% | -0.262 |
| [1, 2) | 579 | 50.3% | -3.1% | 4.0% | +0.060 |
| [2, 3) | 410 | 50.5% | -2.5% | 4.8% | -0.256 |
| [3, 5) | 505 | 49.7% | -4.1% | 4.3% | -0.058 |
| [5, 100) | 256 | 55.5% | +7.4% | 6.0% | +0.078 |

**Totals: model on over vs under**

| side | n | hit | ROI | ROI se | c |
|---|---|---|---|---|---|
| over | 1464 | 49.7% | -4.4% | 2.5% | +0.162 |
| under | 949 | 51.6% | +0.1% | 3.1% | -0.115 |

**Moneyline: model-preferred side by price band**

| band | n | win rate | mean market p | mean model p | ROI | ROI se |
|---|---|---|---|---|---|---|
| <=-300 | 80 | 71.2% | 78.6% | 81.3% | -11.1% | 6.4% |
| -300..-151 | 286 | 68.2% | 64.7% | 69.1% | +3.0% | 4.2% |
| -150..-100 | 255 | 49.8% | 53.5% | 58.4% | -10.2% | 5.7% |
| +100..+150 | 535 | 44.9% | 42.8% | 49.7% | +0.7% | 4.8% |
| +151..+300 | 844 | 32.3% | 30.6% | 39.1% | -2.1% | 4.9% |
| >+300 | 426 | 16.0% | 16.4% | 24.6% | -16.0% | 9.7% |

## 5. Disagreement patterns (spread; Δ = model − closing line, home perspective)

**week_bucket**

| Group | n | mean Δ | sd Δ | c | se(c) |
|---|---|---|---|---|---|
| 1-4 | 573 | -0.17 | 2.94 | +0.194 | 0.181 |
| 5-9 | 646 | +0.07 | 2.75 | +0.160 | 0.184 |
| 10-14 | 653 | +0.06 | 2.65 | -0.081 | 0.186 |
| 15+ | 563 | -0.11 | 3.06 | +0.109 | 0.174 |

**qb_inexperienced_in_game**

| Group | n | mean Δ | sd Δ | c | se(c) |
|---|---|---|---|---|---|
| False | 1846 | +0.02 | 2.66 | +0.062 | 0.111 |
| True | 589 | -0.19 | 3.36 | +0.162 | 0.158 |

**model_likes**

| Group | n | mean Δ | sd Δ | c | se(c) |
|---|---|---|---|---|---|
| away | 1245 | -2.18 | 1.78 | -0.092 | 0.206 |
| home | 1190 | +2.22 | 1.83 | +0.278 | 0.197 |

Compression: regressing the model's margin on the closing line gives slope 0.855 (se 0.009); outcomes on the line give 1.039. Correlation of Δ with the line: -0.313. Home bias: mean Δ -0.03 pts vs mean (result − line) -0.05; model favours home in 48.9% of games.

## 6. Push probabilities out of sample (integer closing spreads)

n = 1113, observed push rate 5.30%.

| Estimator | mean predicted | Brier | log loss |
|---|---|---|---|
| Signed-line table, shrunk (v1.1) | 5.21% | 0.04914 | 0.19610 |
| |line| table, shrunk (v1.0) | 5.19% | 0.04916 | 0.19572 |
| Key-number pmf only | 4.89% | 0.04911 | 0.19534 |

| Line (home margin) | n | observed | signed | pooled | pmf |
|---|---|---|---|---|---|
| +3 | 195 | 10.8% | 10.0% | 8.9% | 8.2% |
| -3 | 152 | 7.9% | 7.7% | 9.0% | 8.2% |
| +7 | 77 | 7.8% | 7.6% | 7.0% | 5.7% |
| -7 | 55 | 5.5% | 6.0% | 7.0% | 5.7% |
| +6 | 61 | 4.9% | 4.3% | 3.6% | 3.4% |
| -6 | 49 | 2.0% | 2.7% | 3.7% | 3.4% |
| +10 | 46 | 10.9% | 6.5% | 5.9% | 4.6% |
| -10 | 16 | 6.2% | 5.0% | 6.1% | 4.6% |
| +4 | 59 | 1.7% | 1.0% | 2.4% | 2.6% |
| -4 | 35 | 2.9% | 4.8% | 2.5% | 2.6% |
| +1 | 70 | 0.0% | 1.3% | 1.8% | 2.3% |
| -1 | 74 | 0.0% | 2.2% | 1.7% | 2.3% |

## 7. Information slope by period and drift

| Period | c spread [90% CI] | c total [90% CI] | c ML [90% CI] |
|---|---|---|---|
| 2018-21 | +0.103 [-0.113, +0.320] | -0.022 [-0.221, +0.197] | +0.089 [-0.130, +0.333] |
| 2022-26 | +0.100 [-0.115, +0.297] | -0.035 [-0.241, +0.165] | +0.009 [-0.250, +0.251] |
| 2018-26 | +0.097 [-0.058, +0.231] | +0.004 [-0.139, +0.149] | +0.047 [-0.126, +0.219] |

| Season | n | RMSE model | RMSE market | c spread | c total | ATS model | corr(families) |
|---|---|---|---|---|---|---|---|
| 2018 | 267 | 13.22 | 12.99 | +0.192 | -0.085 | 51.2% | 0.65 |
| 2019 | 267 | 13.45 | 13.06 | -0.049 | -0.155 | 47.9% | 0.46 |
| 2020 | 269 | 12.95 | 12.70 | +0.197 | -0.049 | 50.9% | 0.60 |
| 2021 | 285 | 13.74 | 13.55 | +0.179 | +0.407 | 54.1% | 0.39 |
| 2022 | 284 | 11.79 | 11.49 | +0.084 | +0.366 | 53.3% | 0.60 |
| 2023 | 285 | 13.35 | 13.17 | +0.187 | -0.221 | 50.9% | 0.49 |
| 2024 | 285 | 13.01 | 12.72 | +0.071 | +0.182 | 47.3% | 0.43 |
| 2025 | 285 | 12.71 | 12.24 | -0.239 | +0.291 | 48.9% | 0.39 |
| 2026 | 208 | 11.88 | 11.98 | +0.681 | -0.570 | 51.2% | 0.29 |

