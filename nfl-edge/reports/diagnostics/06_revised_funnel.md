# 6. Revised qualification funnel

Both scans are read from the hash-chained ledger and priced from the same DraftKings feed (via ESPN). v1.0.1 = seq 386 at 2026-12-17T20:31:11+00:00; v1.1 = seq 579 at 2026-12-17T21:00:52+00:00. Thresholds are identical (MIN_EV 1%, ≥ 90% of variants, ≥ 2 independent operators, conservative c = 10th percentile floored at 0).

## Gate-by-gate (marginal pass counts)

| Gate | v1.0.1 | v1.1 | Why it changed |
|---|---|---|---|
| G1 price: verified, current, consistent, ≥2 independent operators | 0 / 192 | 0 / 192 | Unchanged at 0: one independent operator group (DraftKings). v1.1 also stops counting the nflverse snapshot as a second verified book (A4), and moves price-integrity flags (stale, internally inconsistent) here from G6. |
| G2 data: games, pbp current, starters listed, scores reconcile | 192 / 192 | 96 / 192 | Week-16 starters are not listed yet. v1.0.1 treated that as an adversarial flag (G6); it is a data-reliability failure, so v1.1 fails it here. Score-integrity check added (all reconcile). |
| G3 model agreement: EPA-only and points-only families same side | 140 / 192 | 124 / 192 | v1.0.1 never evaluated G3 for totals (A5: 64 totals passed trivially). v1.1 compares EPA-total and points-total families, and moneylines against the ML-implied margin. |
| G4 posterior EV ≥ 1% after vig | 0 / 192 | 0 / 192 | Unchanged at 0. |
| G5a EV > 0 at conservative c (edge outside model uncertainty) | 0 / 192 | 0 / 192 | v1.0.1 reported G5 as one gate; v1.1 splits it. Both parts are still required. |
| G5b EV > 0 in ≥ 90% of hyperparameter variants | 0 / 192 | 0 / 192 | Now 13 variants (alpha_pts was never perturbed: A9); the one-failure tolerance is unchanged. |
| G6 adversarial review: no blocking flag | 43 / 192 | 97 / 192 | Higher because lineup-unconfirmed and price-integrity flags moved to G2/G1. G6 now holds only red-team findings. |
| **Qualified** | **0** | **0** | |

The funnel quoted in the task brief (G6 52/192) is ledger seq 193, the v1.0.1 run priced from the nflverse snapshot. The v1.0.1 scan of record (seq 386) is priced from live DraftKings and has G6 43/192, because the live feed added opening lines (MARKET_MOVED_AGAINST) and the moneyline/spread consistency check had live prices to compare.

Sequential (v1.1, dependency order): G2 96 → G1 0 → G4 0 → G5a 0 → G5b 0 → G3 0 → G6 0

## Failure attribution (v1.1)

Primary reason = first failure in dependency order (data → price integrity → EV → uncertainty → robustness → model agreement → adversarial → operator count). Every failure is also kept as a secondary reason.

| Primary category | Candidates | Category anywhere | Candidates |
|---|---|---|---|
| DATA | 96 | ROBUSTNESS | 192 |
| NEGATIVE_EV | 90 | MODEL_UNCERTAINTY | 192 |
| PRICE | 6 | NEGATIVE_EV | 192 |
|  |  | PRICE | 192 |
|  |  | DATA | 96 |
|  |  | ADVERSARIAL | 95 |
|  |  | MODEL_AGREEMENT | 68 |

Current week (W15, the bettable slate, n = 96): `NEGATIVE_EV` 90, `PRICE_INTERNALLY_INCONSISTENT` 6.

Failed gates per candidate: 4 gates: 43, 5 gates: 68, 6 gates: 52, 7 gates: 29. **No gate is a sole blocker for any candidate.** Every candidate fails at least 4 gates, so relaxing any single gate would not produce a qualifier.

Counterfactual pass counts (diagnostic only, never applied): without G1: 0, without G1+G2: 0, without G1+G6: 0, without G1+G2+G3+G6: 0. G4 and G5 fail everything on their own, so the price is the binding constraint, not the review gates.

## EV decomposition: what the price costs vs what the model adds

| Market | n | Mean market-only EV | Best market-only EV | Max model component | Best posterior EV | Min price gap (pp) | Median gap (pp) |
|---|---|---|---|---|---|---|---|
| moneyline | 64 | -5.1% | -1.3% | +4.4% | -1.3% | 2.0 | 2.6 |
| spread | 64 | -4.3% | -3.7% | +3.4% | -1.0% | 2.2 | 2.8 |
| total | 64 | -4.4% | -4.0% | +0.1% | -4.0% | 2.6 | 2.8 |

Market-only EV is the posterior at c = 0, i.e. the price against the consensus no-vig price at the bet line. With one operator this is minus that operator's margin on the side. G5a requires it to be positive, because the 10th-percentile c is negative and is floored at 0. No single-operator price can pass that by construction.

De-vig method sensitivity: posterior EV differs by 0.87 pp on average between power, multiplicative, Shin and additive de-vigging (max 15.5 pp; by market: spread 0.10, total 0.08, moneyline 2.43). It is largest for heavy moneyline favourites.

## Closest candidates

| Game | Selection | Odds | EV (market-only + model) | Min acceptable | Gap (pp) | Primary | Secondary |
|---|---|---|---|---|---|---|---|
| CIN @ IND (W16) | IND +7.5 | -105 | -1.0% (-4.4% +3.4%) | +105 | 2.3 | DATA_STARTER_UNCONFIRMED | PRICE_INTERNALLY_INCONSISTENT, NEGATIVE_EV, EDGE_WITHIN_MODEL_UNCERTAINTY, NOT_ROBUST_TO_PARAMETERS, MARKET_MOVED_AGAINST, PRICE_INSUFFICIENT_OPERATORS |
| MIA @ GB (W15) | GB ML | -870 | -1.3% (-1.3% -0.1%) | -708 | 2.1 | NEGATIVE_EV | EDGE_WITHIN_MODEL_UNCERTAINTY, NOT_ROBUST_TO_PARAMETERS, MODEL_FAMILIES_DISAGREE, UNPROVEN_QB, PRICE_INSUFFICIENT_OPERATORS |
| DET @ MIN (W15) | DET +4.5 | -117 | -1.4% (-4.0% +2.6%) | -107 | 2.2 | NEGATIVE_EV | EDGE_WITHIN_MODEL_UNCERTAINTY, NOT_ROBUST_TO_PARAMETERS, MARKET_MOVED_AGAINST, PRICE_INSUFFICIENT_OPERATORS |
| NE @ NYJ (W16) | NE +2.5 | -110 | -1.4% (-4.5% +3.1%) | -100 | 2.4 | DATA_STARTER_UNCONFIRMED | NEGATIVE_EV, EDGE_WITHIN_MODEL_UNCERTAINTY, NOT_ROBUST_TO_PARAMETERS, QB_STATUS_UNCERTAIN, MARKET_MOVED_AGAINST, PRICE_INSUFFICIENT_OPERATORS |
| JAX @ HOU (W15) | JAX +3 | -114 | -1.4% (-4.0% +2.5%) | -103 | 2.3 | NEGATIVE_EV | EDGE_WITHIN_MODEL_UNCERTAINTY, NOT_ROBUST_TO_PARAMETERS, QB_STATUS_UNCERTAIN, PRICE_INSUFFICIENT_OPERATORS |
| NYJ @ ARI (W15) | ARI +5.5 | -110 | -1.5% (-4.3% +2.8%) | -100 | 2.3 | NEGATIVE_EV | EDGE_WITHIN_MODEL_UNCERTAINTY, NOT_ROBUST_TO_PARAMETERS, LINEUP_CHANGE, UNPROVEN_QB, MARKET_MOVED_AGAINST, PRICE_INSUFFICIENT_OPERATORS |
| SEA @ PHI (W15) | SEA ML | -650 | -1.7% (-1.4% -0.3%) | -539 | 2.3 | NEGATIVE_EV | EDGE_WITHIN_MODEL_UNCERTAINTY, NOT_ROBUST_TO_PARAMETERS, UNPROVEN_QB, PRICE_INSUFFICIENT_OPERATORS |
| SF @ LAC (W15) | SF ML | -565 | -1.8% (-1.5% -0.3%) | -475 | 2.3 | PRICE_INTERNALLY_INCONSISTENT | NEGATIVE_EV, EDGE_WITHIN_MODEL_UNCERTAINTY, NOT_ROBUST_TO_PARAMETERS, PRICE_INSUFFICIENT_OPERATORS |

