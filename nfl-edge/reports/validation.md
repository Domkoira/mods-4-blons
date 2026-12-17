# Out-of-sample validation

Frozen params (tuned on 2018–21 forecast RMSE only, market-free): `{"half_life": 20, "offseason_gap": 12.0, "alpha_team": 16, "alpha_qb": 4, "alpha_pts": 10, "use_qb": true, "garbage_weight": 1.0}`

All predictions are walk-forward: ratings use only games before the week; stage-2 maps use only earlier seasons. Lines are nflverse closing lines.

## Accuracy and information beyond the market

| Period | n | Margin RMSE model / market | Total RMSE model / market | c spread [90% CI] | c total [90% CI] | c ML [90% CI] | Brier home-win model / market |
|---|---|---|---|---|---|---|---|
| 2018–21 (tuning) | 1088 | 13.35 / 13.09 | 13.91 / 13.35 | +0.10 [-0.11, +0.32] | -0.02 [-0.22, +0.20] | +0.09 [-0.13, +0.33] | 0.2181 / 0.2117 |
| 2022–26 (test) | 1347 | 12.60 / 12.36 | 13.33 / 13.11 | +0.10 [-0.11, +0.30] | -0.04 [-0.24, +0.17] | +0.01 [-0.25, +0.25] | 0.2170 / 0.2096 |
| 2018–26 | 2435 | 12.94 / 12.69 | 13.59 / 13.22 | +0.10 [-0.06, +0.23] | +0.00 [-0.14, +0.15] | +0.05 [-0.13, +0.22] | 0.2175 / 0.2106 |

## Season-by-season information slope (drift / heterogeneity)

| Season | c | se | n |
|---|---|---|---|
| 2018 | +0.192 | 0.261 | 267 |
| 2019 | -0.049 | 0.288 | 267 |
| 2020 | +0.197 | 0.246 | 269 |
| 2021 | +0.179 | 0.300 | 285 |
| 2022 | +0.084 | 0.240 | 284 |
| 2023 | +0.187 | 0.311 | 285 |
| 2024 | +0.071 | 0.255 | 285 |
| 2025 | -0.239 | 0.257 | 285 |
| 2026 | +0.681 | 0.327 | 208 |

Pooled c = 0.121; Cochran Q = 5.57 on 8 df (p = 0.70). No evidence the slope varies by season, so any single season's estimate (including 2026's) is shrunk to the pooled value.

## Naive strategy: trust the raw model (closing prices, 2018–26)

| Market | EV threshold | Bets | Realised ROI | SE | Model-claimed mean EV |
|---|---|---|---|---|---|
| moneyline | 0% | 2034 | -4.5% | 3.1% | +20.3% |
| moneyline | 2% | 1834 | -4.5% | 3.3% | +22.4% |
| moneyline | 4% | 1658 | -5.8% | 3.6% | +24.5% |
| moneyline | 6% | 1490 | -5.6% | 3.8% | +26.7% |
| spread | 0% | 2001 | -2.8% | 2.1% | +11.5% |
| spread | 2% | 1723 | -2.5% | 2.3% | +13.2% |
| spread | 4% | 1517 | -2.3% | 2.5% | +14.6% |
| spread | 6% | 1298 | -2.0% | 2.7% | +16.2% |
| total | 0% | 2027 | -1.9% | 2.1% | +13.3% |
| total | 2% | 1818 | -2.5% | 2.3% | +14.7% |
| total | 4% | 1592 | -2.0% | 2.4% | +16.3% |
| total | 6% | 1407 | -0.9% | 2.6% | +17.8% |

Moneyline by price band (model EV > 4%):

| Band | Bets | ROI |
|---|---|---|
| (-10000, -300] | 17 | -2.5% |
| (-300, -150] | 118 | +4.8% |
| (-150, 100] | 128 | -7.5% |
| (100, 200] | 666 | +1.8% |
| (200, 400] | 564 | -18.3% |
| (400, 10000] | 165 | -0.3% |
