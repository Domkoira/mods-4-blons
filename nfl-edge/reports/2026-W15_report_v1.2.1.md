# NFL opportunity scan — 2026-12-17T22:00:02+00:00 (model v1.2.1-2026W15)

Universe: **32 games × 3 markets × 2 sides = 192 candidates** (every priced upcoming game, weeks 15–16). Quote sources: espn; verified live quotes present: **True**.

Operator feeds this run: espn: ok (192 quotes, operators ['draftkings']); the-odds-api: unavailable — HTTP 401: b'{"message":"API key is not valid. Get an API key at https://the-odds-api.com","error_code":"INVALID_KEY","details_url":"https://the-odds-api.com/liveapi/guides/v4/api-error-codes.html#invalid-key"}\n'

## Primary recommendations

**NO QUALIFIED OPPORTUNITIES IDENTIFIED.**

## Qualification funnel

| Gate | Pass (marginal) | Sole blocker |
|---|---|---|
| G1 price: verified, current, consistent, ≥2 independent operators | 0 / 192 | 0 |
| G2 data: games, pbp current, starters listed, scores reconcile | 96 / 192 | 0 |
| G3 model agreement: EPA-only and points-only families same side | 122 / 192 | 0 |
| G4 posterior EV ≥ 1% after vig | 0 / 192 | 0 |
| G5a EV > 0 at conservative c (edge outside model uncertainty) | 0 / 192 | 0 |
| G5b EV > 0 in ≥ 90% of hyperparameter variants | 0 / 192 | 0 |
| G6 adversarial review: no blocking flag | 103 / 192 | 0 |
| **All gates** | **0** | |

Sequential (dependency order): G2 96 → G1 0 → G4 0 → G5a 0 → G5b 0 → G3 0 → G6 0

### Primary rejection reason (one per candidate)

| Category | Candidates | | Category (anywhere in reasons) | Candidates |
|---|---|---|---|---|
| DATA | 96 | | ROBUSTNESS | 192 |
| NEGATIVE_EV | 90 | | MODEL_UNCERTAINTY | 192 |
| PRICE | 6 | | NEGATIVE_EV | 192 |
|  |  | | PRICE | 192 |
|  |  | | DATA | 96 |
|  |  | | ADVERSARIAL | 89 |
|  |  | | MODEL_AGREEMENT | 70 |

Primary codes: `DATA_STARTER_UNCONFIRMED` 96, `NEGATIVE_EV` 90, `PRICE_INTERNALLY_INCONSISTENT` 6

## Watchlist (separate from recommendations — not bets)

No candidate reached G4 with reliable data, so the formal watchlist is empty. Below: the **closest candidates** by posterior EV, the **minimum acceptable odds** (the price at which G4 and G5a would both pass at the current probability estimate) and what else blocks them.

| Game | Selection | Odds | No-vig P | Posterior P [interval] | EV (market-only + model) | Min acceptable | Gap (pp) | Primary | Secondary |
|---|---|---|---|---|---|---|---|---|---|
| CIN @ IND (W16) | IND +7.5 | -105 | 0.490 | 0.513 [0.484, 0.537] | +0.1% (-4.4% +4.6%) | +104 | +2.1 | DATA_STARTER_UNCONFIRMED | PRICE_INTERNALLY_INCONSISTENT, EV_BELOW_THRESHOLD, EDGE_WITHIN_MODEL_UNCERTAINTY, NOT_ROBUST_TO_PARAMETERS, QB_STATUS_UNCERTAIN, MARKET_MOVED_AGAINST, PRICE_INSUFFICIENT_OPERATORS |
| NE @ NYJ (W16) | NE +2.5 | -110 | 0.500 | 0.522 [0.494, 0.546] | -0.3% (-4.5% +4.3%) | -100 | +2.2 | DATA_STARTER_UNCONFIRMED | NEGATIVE_EV, EDGE_WITHIN_MODEL_UNCERTAINTY, NOT_ROBUST_TO_PARAMETERS, MARKET_MOVED_AGAINST, PRICE_INSUFFICIENT_OPERATORS |
| JAX @ HOU (W15) | JAX +3 | -105 | 0.441 | 0.459 [0.437, 0.478] | -0.4% (-4.0% +3.6%) | +104 | +2.1 | NEGATIVE_EV | EDGE_WITHIN_MODEL_UNCERTAINTY, NOT_ROBUST_TO_PARAMETERS, QB_STATUS_UNCERTAIN, PRICE_INSUFFICIENT_OPERATORS |
| DET @ MIN (W15) | DET +4.5 | -117 | 0.517 | 0.537 [0.513, 0.556] | -0.5% (-4.0% +3.6%) | -107 | +2.0 | NEGATIVE_EV | EDGE_WITHIN_MODEL_UNCERTAINTY, NOT_ROBUST_TO_PARAMETERS, MARKET_MOVED_AGAINST, PRICE_INSUFFICIENT_OPERATORS |
| NYJ @ ARI (W15) | ARI +5.5 | -110 | 0.501 | 0.521 [0.496, 0.542] | -0.5% (-4.3% +3.9%) | -101 | +2.1 | NEGATIVE_EV | EDGE_WITHIN_MODEL_UNCERTAINTY, NOT_ROBUST_TO_PARAMETERS, LINEUP_CHANGE, UNPROVEN_QB, MARKET_MOVED_AGAINST, PRICE_INSUFFICIENT_OPERATORS |
| MIA @ GB (W15) | GB ML | -870 | 0.883 | 0.882 [0.879, 0.884] | -1.3% (-1.3% -0.1%) | -708 | +2.1 | NEGATIVE_EV | EDGE_WITHIN_MODEL_UNCERTAINTY, NOT_ROBUST_TO_PARAMETERS, MODEL_FAMILIES_DISAGREE, UNPROVEN_QB, PRICE_INSUFFICIENT_OPERATORS |
| TEN @ LV (W16) | TEN +2.5 | -104 | 0.487 | 0.501 [0.484, 0.516] | -1.6% (-4.4% +2.8%) | +105 | +2.1 | DATA_STARTER_UNCONFIRMED | NEGATIVE_EV, EDGE_WITHIN_MODEL_UNCERTAINTY, NOT_ROBUST_TO_PARAMETERS, MODEL_FAMILIES_DISAGREE, UNPROVEN_QB, PRICE_INSUFFICIENT_OPERATORS |
| SEA @ PHI (W15) | SEA ML | -650 | 0.851 | 0.849 [0.841, 0.857] | -1.7% (-1.4% -0.2%) | -539 | +2.3 | NEGATIVE_EV | EDGE_WITHIN_MODEL_UNCERTAINTY, NOT_ROBUST_TO_PARAMETERS, UNPROVEN_QB, PRICE_INSUFFICIENT_OPERATORS |
| SF @ LAC (W15) | SF ML | -577 | 0.837 | 0.834 [0.826, 0.843] | -1.8% (-1.5% -0.3%) | -484 | +2.3 | PRICE_INTERNALLY_INCONSISTENT | NEGATIVE_EV, EDGE_WITHIN_MODEL_UNCERTAINTY, NOT_ROBUST_TO_PARAMETERS, PRICE_INSUFFICIENT_OPERATORS |
| DEN @ LV (W15) | DEN ML | -310 | 0.738 | 0.739 [0.735, 0.743] | -1.9% (-2.0% +0.1%) | -276 | +2.2 | NEGATIVE_EV | EDGE_WITHIN_MODEL_UNCERTAINTY, NOT_ROBUST_TO_PARAMETERS, MODEL_FAMILIES_DISAGREE, UNPROVEN_QB, PRICE_INSUFFICIENT_OPERATORS |
| NE @ KC (W15) | KC ML | -599 | 0.841 | 0.837 [0.819, 0.854] | -2.0% (-1.5% -0.6%) | -492 | +2.6 | NEGATIVE_EV | EDGE_WITHIN_MODEL_UNCERTAINTY, NOT_ROBUST_TO_PARAMETERS, PRICE_INSUFFICIENT_OPERATORS |
| NE @ KC (W15) | NE +10.5 | -109 | 0.499 | 0.511 [0.494, 0.523] | -2.0% (-4.4% +2.3%) | +101 | +2.2 | NEGATIVE_EV | EDGE_WITHIN_MODEL_UNCERTAINTY, NOT_ROBUST_TO_PARAMETERS, MARKET_MOVED_AGAINST, PRICE_INSUFFICIENT_OPERATORS |

EV is split into the **market-only** part (posterior at c = 0: the price versus the consensus no-vig price at the bet line, i.e. vig and line shopping) and the **model** part (what the model's disagreement adds at the estimated c). Gap = percentage points of implied probability the price must improve.

### Pre-registered hypotheses tracked prospectively (never bet until confirmed out-of-sample)

- **H1_2026_unproven_qb** — In 2026 games with an unproven QB (<250 career dropbacks), the model's spread disagreement is informative (c >= 0.5). Found in-sample (31 games, c=2.15±0.59) vs 2018-25 c=0.05 (n=558): likely noise; tracked prospectively, never bet on until confirmed.  
  This scan: 8 tagged candidate(s): SEA @ PHI PHI +11.5 (Δ +0.3); MIA @ GB GB -13.5 (Δ +1.6); NYJ @ ARI ARI +5.5 (Δ +5.0); DEN @ LV DEN -7 (Δ +2.4); HOU @ PHI HOU -6.5 (Δ +0.9); ARI @ NO NO -3.5 (Δ +3.2); LAC @ MIA LAC -3.5 (Δ +1.8); TEN @ LV TEN +2.5 (Δ +3.5)

- **H2_large_disagreement** — When |model - market| >= 5 points on the spread, the model side covers > 52.4%. 2018-26: 55.4% for |Δ|>=6 (n=101, ~1.1σ): tracked prospectively.  
  This scan: 2 tagged candidate(s): CIN @ IND IND +7.5 (Δ +5.7); NE @ NYJ NE +2.5 (Δ +5.5)

- **H3_early_lean_clv** — The model's lean against EARLY-week lines (first scan of the week) earns positive CLV to close. Measured from first-scan records only.  
  This scan: 0 tagged candidate(s)

- **H4_fpi_shadow** — ESPN FPI (external, market-free) adds information beyond the market. Logged as a shadow opinion on every candidate since v1.1; validated prospectively before any use in gates.  
  This scan: 64 tagged candidate(s): SF @ LAC LAC ML (Δ +2.3); SF @ LAC SF ML (Δ -2.3); SEA @ PHI PHI ML (Δ +2.2); SEA @ PHI SEA ML (Δ -2.2); CHI @ BUF BUF ML (Δ +1.3); CHI @ BUF CHI ML (Δ -1.3); ATL @ WAS WAS ML (Δ -1.2); ATL @ WAS ATL ML (Δ +1.2); BAL @ PIT PIT ML (Δ -0.9); BAL @ PIT BAL ML (Δ +0.9); CIN @ CAR CAR ML (Δ +3.1); CIN @ CAR CIN ML (Δ -3.1)

- **H5_epa_side_when_families_split** — When the EPA-only and points-only families disagree on the spread side, the EPA side covers > 52.4%. Found 2026-12-17 in walk-forward 2018-26: 53.3% (n=765, se 1.8%), c +0.51 when split vs +0.05 when they agree; joint coefficients EPA +0.21, points -0.14. Exploratory (many slices examined). PRE-REGISTERED 2026-12-17 21:51 UTC as EDGE-PREREG-H5H6-v1 (theta5 = c_D - c_A > 0); evaluated only by edge.prereg on post-freeze games. Tag is informational; no gate uses it.  
  This scan: 13 tagged candidate(s): SF @ LAC SF -10 (Δ +0.3); ATL @ WAS WAS -5.5 (Δ -0.1); BAL @ PIT BAL +2.5 (Δ +1.6); MIA @ GB GB -13.5 (Δ +1.6); HOU @ PHI HOU -6.5 (Δ +0.9); LA @ SEA LA +4.5 (Δ +2.6); WAS @ MIN WAS +6.5 (Δ +0.7); ARI @ NO NO -3.5 (Δ +3.2); CAR @ PIT CAR +1.5 (Δ +1.0); CLE @ BAL CLE +2.5 (Δ +1.2); LAC @ MIA LAC -3.5 (Δ +1.8); TEN @ LV TEN +2.5 (Δ +3.5)

- **H6_decompressed_disagreement** — Removing the part of the spread disagreement explained by the line (the model compresses spreads, slope 0.86) raises the information slope: walk-forward c 0.15 vs 0.08 on the same games, both CIs include 0. Tagged when the de-compressed lean >= 1 pt. PRE-REGISTERED as EDGE-PREREG-H5H6-v1 (theta6 with the frozen C2 map); informational only.  
  This scan: 25 tagged candidate(s): SF @ LAC SF -10 (Δ +0.3); SEA @ PHI SEA -11.5 (Δ -0.3); CHI @ BUF BUF -3 (Δ +1.4); BAL @ PIT BAL +2.5 (Δ +1.6); CIN @ CAR CAR +3.5 (Δ +2.0); CLE @ NYG CLE +3 (Δ +1.9); IND @ TEN IND -1.5 (Δ +2.4); JAX @ HOU JAX +3 (Δ +4.6); MIA @ GB GB -13.5 (Δ +1.6); NYJ @ ARI ARI +5.5 (Δ +5.0); DAL @ LA LA -3.5 (Δ +3.0); DEN @ LV DEN -7 (Δ +2.4)

## Why the bar is where it is — model vs market, out of sample

Information test: `(outcome − line) = a + c·(model − line)`, cluster-bootstrapped by week, 2018–2026 walk-forward predictions vs **closing** lines.

| Market | c (info beyond market) | 90% CI | n | sd of model–market gap |
|---|---|---|---|---|
| spread | +0.131 | [-0.029, +0.267] | 2435 | 2.81 |
| total | +0.014 | [-0.128, +0.154] | 2435 | 3.30 |
| moneyline | +0.048 | [-0.134, +0.216] | 2426 | 0.42 |

Because the lower CI bound of c is ≤ 0 in every market, G5a reduces to *the price must beat the consensus no-vig price at the bet line*: with today's model the only edge class that can qualify is a price dislocation between independent operators, with the model as a tie-breaker.

## Adversarial review findings (candidates carrying each flag)

- `PRICE_INSUFFICIENT_OPERATORS` (blocking): 192
- `UNPROVEN_QB` (blocking): 48
- `MARKET_MOVED_AGAINST` (blocking): 25
- `QB_STATUS_UNCERTAIN` (blocking): 24
- `PRICE_INTERNALLY_INCONSISTENT` (blocking): 12
- `LINEUP_CHANGE` (blocking): 12
- `EXTREME_DISAGREEMENT` (blocking): 2
- `NO_SHARP_ANCHOR` (note): 192
- `LINE_MOVE` (note): 71
- `WEATHER_UNKNOWN` (note): 38

## Raw-model 'edges' that were rejected (model confidence ≠ profitability)

| Game | Selection | Odds | Raw model P [variant range] | Raw model EV | Posterior EV |
|---|---|---|---|---|---|
| CIN @ IND | IND ML | +368 | 0.447 [0.416, 0.466] | +109.1% | -8.1% |
| NE @ KC | NE ML | +446 | 0.282 [0.271, 0.374] | +53.9% | -12.4% |
| NYJ @ ARI | ARI ML | +195 | 0.484 [0.439, 0.554] | +42.8% | -5.0% |
| DET @ MIN | DET ML | +179 | 0.508 [0.487, 0.524] | +41.6% | -4.5% |
| CIN @ IND | IND +7.5 | -105 | 0.695 [0.664, 0.711] | +35.7% | +0.1% |
| JAX @ HOU | JAX ML | +142 | 0.549 [0.520, 0.572] | +32.9% | -3.6% |

Over 2018–26 the same raw model claimed +11.5% average EV on 2,001 spread bets and realised −2.8% (closing prices).

Full per-candidate diagnostics (probabilities, intervals, minimum odds, sensitivities, per-variant EV, all reasons) are in the scan JSON and the ledger.
