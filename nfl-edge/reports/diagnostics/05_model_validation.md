# 5. Model validation report: summary and interpretation

Full tables: `../model_validation.md` (regenerate with `python -m edge.model_validation`); raw numbers in `model_validation.json`. The test set is 2,435 games (2018–2026), all walk-forward. Ratings, stage-2 maps, single-family models, push tables and the information slope used for season S are fit only on data before S, and evaluated against nflverse closing lines.

## Are the two model families independent? No.

| | Spread | Total |
|---|---|---|
| Correlation of predictions | 0.83 | 0.75 |
| Correlation of deviations from the market (what G3 compares) | 0.49 | 0.80 |
| Same-side agreement | 67.8% | 77.4% |
| Agreement implied by that correlation alone | 66.4% | 79.5% |
| c when the families agree | +0.05 [−0.10, +0.21] | −0.01 [−0.15, +0.13] |
| c when they disagree | **+0.51 [+0.07, +0.98]** | +0.48 [−0.22, +1.23] |
| Joint regression: EPA / points coefficient | **+0.21 / −0.14** | +0.16 / −0.15 |

Both families are fit on the same games, from the same play-by-play, with shared home and rest terms. Their agreement is roughly what their correlation alone predicts. G3 therefore does not provide an independent second opinion. Worse, agreement selects the *less* informative games: the points family's deviation from the market is anti-informative once EPA is known. Tracked as H5; see root cause RC5.

The combined model correlates 0.93 with the EPA family and 0.74 with the points family (deviations), so it is mostly the EPA family diluted by the points family.

## Calibration, Brier, log loss (no-push / no-tie binary events, same games for every predictor, 2019–26)

| Market | Market Brier | Raw model | EPA-only | Points-only | Posterior (EDGE) |
|---|---|---|---|---|---|
| Spread cover | 0.2495 | 0.2561 (−2.6%) | 0.2565 (−2.8%) | 0.2604 (−4.4%) | 0.2496 (−0.02%) |
| Over | 0.2499 | 0.2566 (−2.7%) | 0.2570 (−2.8%) | 0.2597 (−3.9%) | 0.2500 (−0.02%) |
| Home win | 0.2103 | 0.2177 (−3.5%) | 0.2175 (−3.4%) | 0.2245 (−6.8%) | 0.2106 (−0.13%) |

(Brier skill vs market in brackets; log loss tells the same story.)

- The **raw model is badly over-confident against the spread.** Its calibration slope is 0.06 (1.0 = calibrated), and its spread-cover ECE is 0.076 vs 0.030 for the market. This is why the old raw-model EVs (+11.5% claimed vs −2.8% realised on 2,001 bets) were fiction, and why EDGE anchors on the market.
- The **posterior is calibrated and equal to the market** (ECE 0.029 spread, 0.012 total, 0.025 moneyline), which is what c ≈ 0 implies. EDGE's probabilities are trustworthy precisely because they defer to the market.
- On moneylines the raw model's calibration slope is ~1.1, but it is shifted: it systematically overrates longshots. Model-preferred sides at > +300 won 16.0% against 24.6% claimed by the model and 16.4% priced by the market.

## Out-of-sample accuracy

| | Margin RMSE | ATS | Total RMSE | O/U |
|---|---|---|---|---|
| Closing line | 12.69 | — | 13.22 | — |
| Combined model | 12.94 | 50.6% | 13.59 | 50.4% |
| EPA-only | 12.96 | 50.8% | 13.59 | 50.6% |
| Points-only | 13.18 | 48.7% | 13.71 | 50.9% |

Straight-up: market 66.3%, model 64.8%.

## Performance by market and price range (raw-model side, flat stakes at closing prices)

No band is significantly profitable. Several are significantly unprofitable:

- **Spread, model on the favourite:** 48.3%, ROI −6.7% ± 3.3% (n = 866). On the underdog: 52.0%, +0.2% ± 2.5% (n = 1,510).
- **Spread by |Δ|:** no monotone pattern. |Δ| ≥ 5: 52.9%, +1.6% ± 7.0% (n = 187).
- **Totals |Δ| ≥ 5:** 55.5%, +7.4% ± 6.0% (n = 256): 1.2 se, exploratory. Over: −4.4% ± 2.5%; under: +0.1% ± 3.1%.
- **Moneyline by price band:** ≤ −300 −11.1% ± 6.4%; > +300 −16.0% ± 9.7%. The model's longshot bias costs the most there.

## Disagreement patterns

- **Compression.** Model margin regressed on the line has slope 0.855, while outcomes on the line have slope 1.039. Δ correlates −0.31 with the line, so the model leans to underdogs on big spreads for a structural reason, not an informational one (H6).
- **No home bias.** Mean Δ −0.03 pts; the model favours home in 48.9% of games.
- **Week and QB inexperience.** No significant differences in c (all |c| ≤ 0.2, se ~0.17). Disagreement sd is larger with an inexperienced QB (3.36 vs 2.66 pts), but c is not higher.

## Push probabilities out of sample (n = 1,113 integer spreads, 2018–26)

The signed table, pooled table and key-number pmf are statistically indistinguishable (Brier 0.0491 for all three; log-loss differences 0.0004 ± 0.0012 over 2012–26). The signed table does track the persistent ±3/±7 asymmetry: +3 observed 10.8% vs predicted 10.0%; −3 observed 7.9% vs predicted 7.7%. EV is insensitive to the choice (< 0.1%).

## Drift

- c by period is stable: spread 0.103 (2018–21) vs 0.100 (2022–26). Cochran's Q across seasons p = 0.70.
- **Watch:** family correlation is trending down (0.65 in 2018 to 0.29 in 2026). 2026 shows the model's first season with lower RMSE than the market (11.88 vs 11.98, n = 208) and spread c +0.68. One partial season is within noise of the pooled value, but this is the drift signal to monitor. It is tracked via H1/H5 and the weekly drift series in `edge.grade`.

## External independent model

ESPN FPI is the only reachable model not built from the same inputs as EDGE's own. It has no historical archive here, so it is logged as a shadow probability on every candidate from v1.1 (H4) and can be validated only prospectively.
