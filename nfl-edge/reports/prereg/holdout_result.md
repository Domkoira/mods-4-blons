# H5/H6 untouched historical holdout (2002-2015)

Protocol `EDGE-PREREG-H5H6-v1` - sample **holdout** - computed 2026-12-17T22:02:07+00:00

Games n=3738 (agree 2446, disagree 1292, excluded-on-line 0), week clusters 294, seasons [2002, 2015].

## Decisions

- **H5**: HOLDOUT - NOT REPLICATED
- **H6**: HOLDOUT - REPLICATED (replication evidence only; cannot promote)

## Estimates (week-clustered bootstrap, B=2000, seed 20261217)

| statistic | estimate | se | one-sided 95% LB | one-sided 98.33% LB | 90% CI | discovery (in-sample) |
|---|---|---|---|---|---|---|
| theta5 | -0.020 | 0.271 | -0.469 | -0.603 | [-0.469, +0.413] | +0.452 |
| c_D | +0.253 | 0.258 | -0.169 | -0.304 | [-0.169, +0.664] | +0.506 |
| c_A | +0.273 | 0.086 | +0.138 | +0.097 | [+0.138, +0.415] | +0.054 |
| c_all | +0.271 | 0.082 | +0.140 | +0.099 | [+0.140, +0.404] | +0.097 |
| b_E | +0.185 | 0.079 | +0.054 | +0.018 | [+0.054, +0.312] | +0.210 |
| b_P | +0.045 | 0.081 | -0.092 | -0.127 | [-0.092, +0.179] | -0.140 |
| epa_side_win_rate_D | +0.513 | 0.014 | +0.490 | +0.481 | [+0.490, +0.535] | +0.533 |
| theta6 | +0.057 | 0.023 | +0.019 | +0.007 | [+0.019, +0.096] | +0.040 |
| c_dc | +0.328 | 0.080 | +0.195 | +0.161 | [+0.195, +0.455] |  |
| compression_slope | +0.898 | 0.008 | +0.884 | +0.880 | [+0.884, +0.911] | +0.855 |
| calibration_slope | +1.019 | 0.034 | +0.963 | +0.947 | [+0.963, +1.075] |  |
| mean_residual_cal | +0.006 | 0.230 | -0.374 | -0.491 | [-0.374, +0.371] |  |
| rmse_raw | +13.674 | 0.160 | +13.412 | +13.334 | [+13.412, +13.937] |  |
| rmse_cal | +13.675 | 0.160 | +13.412 | +13.336 | [+13.412, +13.936] |  |
| rmse_line | +13.547 | 0.155 | +13.293 | +13.211 | [+13.293, +13.810] |  |

EPA-side ATS in disagreement games: 51.270% (n=1260); naive one-sided p vs 50% = 0.191, vs 52.38% = 0.793.
