# 09 — De-vig method diagnostics (v1.2)

Pre-specified analysis; the rule was committed before any result was computed:

```
(committed before any result of this module was computed):

  Data      nflverse games.csv closing prices; completed games, seasons 2006-2025.  2026 is excluded:
            incomplete, and it overlaps the prospective period.
  Markets   moneyline: home win (ties excluded);
            spread: home covers at spread_line (pushes excluded);
            total: over at total_line (pushes excluded).
  Methods   multiplicative, additive, power, shin, odds_ratio (all parameter-free).
  Windows   A = 2006-2017, B = 2018-2025.  No method has a free parameter, so nothing is fitted.  The
            split guards against picking a method on one window and reporting it on the same window.
  Metrics   log loss (primary, proper); Brier; calibration-in-the-large (mean p - mean y);
            calibration slope (logistic regression of y on logit p; 1 = calibrated).
  Strata    market x odds band.
            ML: favourite's power-fair probability in [.5,.6), [.6,.7), [.7,.8), [.8,1].
            spread/total: asymmetry of the raw implied probabilities |q1-q2|: symmetric < .005,
            mild [.005, .03), strong >= .03.
  Paired    per-game delta log loss of each method vs power; week-clustered bootstrap, B=1000, seed 7.
  Decision  power stays the default unless, for a market, another method has lower log loss than
            power in BOTH windows AND window B's 95% interval of the mean delta excludes zero.
            EV is reported only as a sensitivity (how far EV moves between methods at the same price)
            and is NEVER an input to the choice.
```

Rows (game × market, ties and pushes excluded): 15659.

## Decision (pre-specified rule)

- **moneyline**: power
- **spread**: power
- **total**: power

## moneyline (n=5281, base rate 0.558, mean overround 2.72%)

| method | log loss | Brier | calibration-in-the-large | calibration slope | Δ log loss vs power, window A | window B [95% CI] | share of games better | EV shift vs power: mean / p95 / max (pp) |
|---|---|---|---|---|---|---|---|---|
| multiplicative | 0.60946 | 0.21112 | +0.0083 | 1.035 | +0.00014 | +0.00016 [-0.00100, +0.00121] | 0.34 | 1.43 / 4.07 / 29.12 |
| additive | 0.60932 | 0.21110 | +0.0100 | 0.999 | +0.00003 | -0.00002 [-0.00046, +0.00037] | 0.34 | 0.49 / 1.38 / 11.75 |
| power | 0.60931 | 0.21112 | +0.0109 | 0.980 | — | — | — | — |
| shin | 0.60932 | 0.21110 | +0.0100 | 0.999 | +0.00003 | -0.00002 [-0.00046, +0.00037] | 0.34 | 0.49 / 1.38 / 11.75 |
| odds_ratio | 0.60931 | 0.21110 | +0.0101 | 0.997 | +0.00002 | -0.00002 [-0.00041, +0.00032] | 0.34 | 0.45 / 1.28 / 9.11 |

By odds band (all windows):

| band | n | power cal-in-large | mult cal-in-large | shin cal-in-large | odds-ratio cal-in-large | Δ LL mult vs power [95%] | Δ LL shin vs power [95%] | EV shift mult vs power, mean pp |
|---|---|---|---|---|---|---|---|---|
| fav 0.5-0.6 | 1540 | +0.0191 | +0.0189 | +0.0190 | +0.0190 | -0.00002 [-0.00028, +0.00025] | -0.00001 [-0.00009, +0.00008] | 0.42 |
| fav 0.6-0.7 | 1675 | +0.0189 | +0.0175 | +0.0184 | +0.0185 | -0.00029 [-0.00087, +0.00023] | -0.00011 [-0.00030, +0.00006] | 1.14 |
| fav 0.7-0.8 | 1323 | +0.0033 | -0.0006 | +0.0020 | +0.0021 | +0.00017 [-0.00117, +0.00145] | -0.00001 [-0.00047, +0.00043] | 1.99 |
| fav 0.8-1.0 | 743 | -0.0103 | -0.0189 | -0.0134 | -0.0131 | +0.00147 [-0.00157, +0.00429] | +0.00037 [-0.00083, +0.00148] | 3.21 |

## spread (n=5162, base rate 0.489, mean overround 2.66%)

| method | log loss | Brier | calibration-in-the-large | calibration slope | Δ log loss vs power, window A | window B [95% CI] | share of games better | EV shift vs power: mean / p95 / max (pp) |
|---|---|---|---|---|---|---|---|---|
| multiplicative | 0.69339 | 0.25012 | +0.0113 | 0.302 | -0.00006 | -0.00000 [-0.00006, +0.00006] | 0.48 | 0.09 / 0.25 / 0.48 |
| additive | 0.69341 | 0.25013 | +0.0113 | 0.293 | -0.00002 | -0.00000 [-0.00002, +0.00002] | 0.48 | 0.03 / 0.08 / 0.16 |
| power | 0.69342 | 0.25013 | +0.0113 | 0.289 | — | — | — | — |
| shin | 0.69341 | 0.25013 | +0.0113 | 0.293 | -0.00002 | -0.00000 [-0.00002, +0.00002] | 0.48 | 0.03 / 0.08 / 0.16 |
| odds_ratio | 0.69341 | 0.25013 | +0.0113 | 0.293 | -0.00002 | -0.00000 [-0.00002, +0.00002] | 0.49 | 0.03 / 0.08 / 0.15 |

By odds band (all windows):

| band | n | power cal-in-large | mult cal-in-large | shin cal-in-large | odds-ratio cal-in-large | Δ LL mult vs power [95%] | Δ LL shin vs power [95%] | EV shift mult vs power, mean pp |
|---|---|---|---|---|---|---|---|---|
| mild | 2367 | +0.0001 | +0.0001 | +0.0001 | +0.0001 | +0.00002 [-0.00001, +0.00005] | +0.00001 [-0.00000, +0.00002] | 0.07 |
| strong | 1868 | +0.0168 | +0.0169 | +0.0168 | +0.0168 | -0.00011 [-0.00019, -0.00002] | -0.00004 [-0.00006, -0.00001] | 0.18 |
| symmetric | 927 | +0.0286 | +0.0286 | +0.0286 | +0.0286 | -0.00000 [-0.00001, +0.00001] | -0.00000 [-0.00000, +0.00000] | 0.01 |

## total (n=5216, base rate 0.497, mean overround 2.88%)

| method | log loss | Brier | calibration-in-the-large | calibration slope | Δ log loss vs power, window A | window B [95% CI] | share of games better | EV shift vs power: mean / p95 / max (pp) |
|---|---|---|---|---|---|---|---|---|
| multiplicative | 0.69335 | 0.25010 | +0.0039 | 0.105 | -0.00002 | -0.00001 [-0.00005, +0.00003] | 0.50 | 0.07 / 0.16 / 0.35 |
| additive | 0.69336 | 0.25011 | +0.0039 | 0.103 | -0.00001 | -0.00000 [-0.00002, +0.00001] | 0.50 | 0.02 / 0.05 / 0.12 |
| power | 0.69336 | 0.25011 | +0.0040 | 0.102 | — | — | — | — |
| shin | 0.69336 | 0.25011 | +0.0039 | 0.103 | -0.00001 | -0.00000 [-0.00002, +0.00001] | 0.50 | 0.02 / 0.05 / 0.12 |
| odds_ratio | 0.69336 | 0.25011 | +0.0039 | 0.103 | -0.00001 | -0.00000 [-0.00002, +0.00001] | 0.49 | 0.02 / 0.05 / 0.11 |

By odds band (all windows):

| band | n | power cal-in-large | mult cal-in-large | shin cal-in-large | odds-ratio cal-in-large | Δ LL mult vs power [95%] | Δ LL shin vs power [95%] | EV shift mult vs power, mean pp |
|---|---|---|---|---|---|---|---|---|
| mild | 2998 | +0.0019 | +0.0019 | +0.0019 | +0.0019 | -0.00001 [-0.00004, +0.00001] | -0.00000 [-0.00001, +0.00000] | 0.07 |
| strong | 919 | +0.0145 | +0.0144 | +0.0145 | +0.0145 | -0.00006 [-0.00017, +0.00005] | -0.00002 [-0.00005, +0.00001] | 0.15 |
| symmetric | 1299 | +0.0011 | +0.0011 | +0.0011 | +0.0011 | -0.00000 [-0.00001, +0.00001] | -0.00000 [-0.00000, +0.00000] | 0.01 |

## Reading the results

1. **The pre-specified rule keeps `power` for all three markets.** No method beats it in both windows with a 95% interval excluding zero. Every Δ log loss is below 0.0003 nats per game, and most are below 0.00002.
2. **Shin and additive give identical numbers here.** For a two-outcome market the Shin solution coincides with equal-margin (additive) removal. This was verified numerically across all 15,659 rows: the two methods agree to the printed precision. Treat them as one method for two-way markets.
3. **Where the method matters: moneylines.** Changing the method moves moneyline EV by 1.4pp on average (multiplicative vs power). The shift is 3.2pp for favourites above 80%, and up to 29pp at extreme longshots. Spreads and totals move by under 0.1pp on average, because their prices sit close to −110/−110.
   - So the G5b `ev_by_devig_method` robustness check is only informative for moneylines.
   - A moneyline candidate whose EV depends on the de-vig method is not robust and is rejected by the existing gates, which are unchanged.
4. **Calibration.**
   - Moneyline fair probabilities are well calibrated: slope 0.98 for power, 0.97–0.99 in each window.
   - They overrate the home side by about 1pp in the large (+0.011). That is the same order as the de-vig differences themselves, and it is a property of the closing prices, not of any method.
   - At the extremes of the favourite range (fav > 0.8), every method's error is −0.010 to −0.019. Multiplicative is worst there, as the favourite–longshot literature predicts.

## Exploratory, not pre-specified: spread/total juice

Pooled over 2006–25, the calibration slope of spread and total fair probabilities is 0.29 and 0.10. Their log loss is slightly *worse* than a constant 0.5.

That looked like "juice asymmetry is mostly noise". It **does not survive a split by window**:

| Market | Window | Slope [95% CI] | Log loss (power) | Log loss (0.5) |
|---|---|---|---|---|
| spread | 2006–17 | −0.10 [−1.01, 0.77] | 0.69406 | 0.69315 |
| spread | 2018–25 | **+1.16 [−0.25, 2.57]** | 0.69254 | 0.69315 |
| total | 2006–17 | −0.24 [−1.60, 1.29] | 0.69354 | 0.69315 |
| total | 2018–25 | +0.63 [−1.43, 2.92] | 0.69312 | 0.69315 |

The de-vigged spread/total probabilities vary by only about 1–2pp around 50% (sd 0.011–0.020). With about 2,000 games per window, the calibration slope is not identifiable to better than ±1.4. The recent window is compatible with fully calibrated juice.

**No action.** No shrinkage of spread/total fair probabilities is introduced, and nothing here is a hypothesis to track. It is recorded only so that nobody rediscovers the pooled 0.29 and mistakes it for a finding.

Caveat for all of this file: nflverse's closing odds come from one feed of unstated book and timing. Nothing here describes multi-book consensus prices.
