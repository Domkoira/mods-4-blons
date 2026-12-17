# NFL opportunity scan — 2026-12-17T20:31:11+00:00 (model v1.0.1-2026W15)

Universe: **32 games × 3 markets × 2 sides = 192 candidates** (every priced upcoming game, weeks 15–16). Quote sources: espn; verified live quotes present: **True**.

## Primary recommendations

**NO QUALIFIED OPPORTUNITIES IDENTIFIED.**

## Qualification funnel

| Gate | Candidates passing |
|---|---|
| G1 verified & current price | 0 / 192 |
| G2 reliable data | 192 / 192 |
| G3 independent estimate (model families agree) | 140 / 192 |
| G4 posterior EV ≥ 1% after vig | 0 / 192 |
| G5 robust (conservative c & ≥90% variants) | 0 / 192 |
| G6 adversarial review (no blocking flag) | 43 / 192 |
| **All six** | **0** |

## Watchlist (separate from recommendations — not bets)

No candidate reached positive posterior EV, so the formal watchlist is empty. Below are the **closest candidates** and the **price at which each would clear G4 and G5**, i.e. conditions to check against live multi-book prices, not opinions about the games.

| Game | Selection | Listed odds | Model Δ (pts) | Δ needed | Posterior EV | Price needed to qualify | Blocking flags |
|---|---|---|---|---|---|---|---|
| CIN @ IND (W16) | IND +7.5 | -105 | +5.8 | +7.5 | -1.0% | +104 | LINEUP_UNCONFIRMED, MARKET_MOVED_AGAINST, PRICES_INTERNALLY_INCONSISTENT |
| MIA @ GB (W15) | GB ML | -870 | +1.6 | — | -1.3% | -709 | MODEL_FAMILIES_DISAGREE, UNPROVEN_QB |
| DET @ MIN (W15) | DET +4.5 | -117 | +4.7 | +7.2 | -1.4% | -107 | MARKET_MOVED_AGAINST |
| NE @ NYJ (W16) | NE +2.5 | -110 | +5.4 | +7.9 | -1.4% | +100 | LINEUP_UNCONFIRMED, MARKET_MOVED_AGAINST |
| JAX @ HOU (W15) | JAX +3 | -114 | +4.6 | +7.2 | -1.5% | -104 | QB_STATUS_UNCERTAIN |
| NYJ @ ARI (W15) | ARI +5.5 | -110 | +5.0 | +7.5 | -1.5% | -100 | LINEUP_CHANGE, MARKET_MOVED_AGAINST, UNPROVEN_QB |
| SEA @ PHI (W15) | SEA ML | -650 | -0.3 | — | -1.7% | -540 | UNPROVEN_QB |
| SF @ LAC (W15) | SF ML | -580 | +0.3 | — | -1.8% | -487 | MODEL_FAMILIES_DISAGREE, PRICES_INTERNALLY_INCONSISTENT |
| DEN @ LV (W15) | DEN ML | -310 | +2.4 | — | -1.9% | -277 | UNPROVEN_QB |
| NE @ KC (W15) | KC ML | -575 | -2.8 | — | -2.0% | -476 | — |

### Pre-registered hypotheses tracked prospectively (never bet until confirmed out-of-sample)

- **H1_2026_unproven_qb** — In 2026 games with an unproven QB (<250 career dropbacks), the model's spread disagreement is informative (c >= 0.5). Found in-sample (31 games, c=2.15±0.59) vs 2018-25 c=0.05 (n=558): likely noise; tracked prospectively, never bet on until confirmed.  
  This scan: 8 tagged candidate(s): SEA @ PHI PHI +11.5 (Δ +0.3); MIA @ GB GB -13.5 (Δ +1.6); NYJ @ ARI ARI +5.5 (Δ +5.0); DEN @ LV DEN -7 (Δ +2.4); HOU @ PHI HOU -6.5 (Δ +0.9); ARI @ NO NO -3.5 (Δ +3.3); LAC @ MIA LAC -3.5 (Δ +1.8); TEN @ LV TEN +2.5 (Δ +3.6)

- **H2_large_disagreement** — When |model - market| >= 5 points on the spread, the model side covers > 52.4%. 2018-26: 55.4% for |Δ|>=6 (n=101, ~1.1σ): tracked prospectively.  
  This scan: 2 tagged candidate(s): CIN @ IND IND +7.5 (Δ +5.8); NE @ NYJ NE +2.5 (Δ +5.4)

- **H3_early_lean_clv** — The model's lean against EARLY-week lines (first scan of the week) earns positive CLV to close. Motivation: W15 model-minus-open tracked 77% of the post-open move, but that is contaminated (model saw week-14 results the lookahead openers did not). Measured from first-scan records only.  
  This scan: 0 tagged candidate(s)

## Price verification (gate 1) — adversarial findings

- **Live verification succeeded for one book.** After network access was granted, ESPN's scoreboard API returned current and opening DraftKings prices for all 32 games. They match the nflverse snapshot (e.g. SF −10, total 50.5, ML −580/+434). The scan of record uses these verified prices. G1 still fails, by design: one book cannot form an independent consensus, and at a single book the market-anchored posterior EV is about −vig.
- Action Network answered 403 (CloudFront 'Request blocked'), so the site refuses automated clients. The Odds API needs an API key (not configured). Multi-book consensus is therefore still unavailable.
- Public reporting conflicted with DraftKings' feed. SI cited DK SF −12.5, FanDuel −11.5, BetMGM −11, against DK/ESPN −10. These are snapshots from different times in the week; ESPN's live feed is the authoritative one.
- **DraftKings' own board is internally inconsistent in two games.** Historically the ML-implied margin and spread agree at the close (sd 1.3 pts). Here: SF @ LAC ML implies SF by 12.7 against spread 10 (z = −2.3), and CIN @ IND (W16) ML implies CIN by 11.3 against spread 7.5 (z = −3.2). One leg is stale or shaded, and which one cannot be told. Both games are blocked (`PRICES_INTERNALLY_INCONSISTENT`). Correction: an earlier draft of this note said the snapshot mixed a fresh ML with a stale spread. The live feed shows the inconsistency is in the book's own prices.
- **Line movement explains the near-misses.** Across all 32 games, the model's disagreement with the current line is anti-correlated with the line's move since open (r = -0.46, p = 0.008). Every spread candidate with model Δ ≥ 4 is on the side the market moved away from by 4–9 points (NE @ NYJ +9 after Drake Maye's injury; DET @ MIN +6; CIN @ IND −6; NYJ @ ARI −4). Where the model knows the QB change it tracks 12–13-point moves to within 0.3 (SEA @ PHI, SF @ LAC). The model's apparent edges are **information lag**, not market error. New blocking check: `MARKET_MOVED_AGAINST` (≥ 3 pts against the model's side).

## Why the bar is where it is — model vs market, out of sample

Information test: `(outcome − line) = a + c·(model − line)`, cluster-bootstrapped by week, 2018–2026 walk-forward predictions vs **closing** lines.

| Market | c (info beyond market) | 90% CI | n | sd of model–market gap |
|---|---|---|---|---|
| spread | +0.097 | [-0.058, +0.231] | 2435 | 2.84 |
| total | +0.004 | [-0.139, +0.149] | 2435 | 3.24 |
| moneyline | +0.047 | [-0.126, +0.219] | 2426 | 0.42 |

With c ≈ 0.1 on spreads, a 5-point disagreement moves the posterior ~0.5 pt — worth ~1.5% win probability, less than the ~2.4% needed to beat −110. Breaking even requires a ~7.5-point disagreement, which historically is almost always a model blind spot (QB change, injury) rather than market error. Because the lower CI bound of c is ≤ 0 in every market, G5 currently reduces to *the price must beat the consensus no-vig fair price*: the only qualifying edge class today is price dislocation across books, with the model as a tie-breaker.

## Rejections by blocking flag (candidate count)

- `LINEUP_UNCONFIRMED`: 96
- `MODEL_FAMILIES_DISAGREE`: 52
- `UNPROVEN_QB`: 48
- `MARKET_MOVED_AGAINST`: 26
- `PRICES_INTERNALLY_INCONSISTENT`: 12
- `QB_STATUS_UNCERTAIN`: 12
- `LINEUP_CHANGE`: 12

## Raw-model 'edges' that were rejected (illustration of model confidence ≠ profitability)

| Game | Selection | Odds | Raw model EV | Posterior EV |
|---|---|---|---|---|
| CIN @ IND | IND ML | +368 | +109.9% | -8.1% |
| NE @ KC | NE ML | +431 | +49.0% | -12.1% |
| NYJ @ ARI | ARI ML | +199 | +44.6% | -4.9% |
| DET @ MIN | DET ML | +179 | +41.5% | -4.5% |
| CIN @ IND | IND +7.5 | -105 | +35.9% | -1.0% |
| CHI @ BUF | Under 56.5 | -105 | +32.4% | -4.3% |

Over 2018–26 the same raw model claimed +11.5% average EV on 2,001 spread bets and realised −2.8% (closing prices).
