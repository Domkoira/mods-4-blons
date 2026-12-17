# 1. Pipeline audit

Scope: every calculation between a fetched price and a gate decision, and between a final score and a graded result. Each defect below was reproduced on the v1.0.1 code before it was fixed. Each fix has a regression test (see `02_calculation_tests.md`).

**Headline: none of these defects caused the zero-qualifier result.** Re-running v1.0.1's own inputs through the fixed code leaves every candidate rejected. One defect (A4) leaned the *permissive* way: it could have let a candidate through G1 that should have failed.

## Defects found and fixed

| ID | Area | Defect (v1.0.1) | Evidence | Severity | Fix (v1.1) |
|---|---|---|---|---|---|
| A1 | Odds conversion | `american_to_decimal` accepted impossible odds | +50 → 1.5, −50 → 3.0, 0 → inf, NaN → NaN, all silently | Medium: a malformed feed value becomes a fake price | `validate_american` rejects non-finite values and \|odds\| < 100 (`OddsError`). `quality.annotate` drops such quotes and counts them (`dropped_invalid` in scan meta) |
| A2 | Kelly | Push handling wrong | p = .45, push = .10, +110: code 0.0409 vs log-optimal 0.0455 | Low: Kelly is not used in any gate | `f* = (b·p − q) / (b·(p + q))`, tested against numerical maximisation |
| A3 | De-vig | Shin crashed on zero or negative overround (boosted or arbitrage prices) | +110/+110 → `ValueError`, aborting the whole scan | Medium: one boosted price could kill a scan | Shin falls back to proportional when overround ≤ 0. Power solves for k < 1 |
| **A4** | **Consensus / G1** | **"Verified books" counted feeds, not independent operators.** DraftKings via ESPN plus the nflverse snapshot (unknown book, likely also DK) counted as 2 verified books | `n_books = 2, n_verified_books = 2` on SF@LAC | **High: latent false pass of G1's "≥ 2 books" requirement** | Operator registry with independence groups (e.g. Caesars and William Hill = 1; Kambi-platform books = 1). One vote per operator (latest snapshot). Unverified sources are excluded whenever verified ones exist. G1 counts `n_verified_operators` by group |
| A5 | G3 | G3 never evaluated for totals (`fam_disagree = False`) | 64 totals passed G3 trivially; true G3 on spread + ML was 76/128 | Medium: a gate reported as passing was never run | Totals compare an EPA-sum family with a points-total family. Moneylines compare against the ML-implied margin, not the spread |
| A6 | Settlement / EV | Moneyline ties ignored | Tie rate since 2012 = 0.35% (n = 4,037) | Low | Two-way ML: tie = push (refund) in settlement, posterior, EV and CLV. Three-way rule set available |
| A7 | Report | "Price needed to qualify" used the consensus-line fair price, not the conservative posterior at the bet line | — | Medium: a watchlist price target could be wrong when line-shopping across lines | `min_odds_for_g4`, `min_odds_for_g5` and `min_acceptable_odds` are computed per candidate from the bet-line posterior (point c and conservative c) |
| A8 | Push tables | Spread pushes pooled over ±L | +3: 9.8% (n = 328) vs −3: 8.1% (n = 258); +7: 9.4% vs −7: 4.8% | Low (see note) | Signed-line table shrunk (k = 60) toward the pooled \|L\| table. **Note:** out of sample the signed table is *not* measurably better than pooled or pmf-only (Δ log loss −0.0004 ± 0.0012), and a 1.5 pp push change moves EV < 0.1%. Kept for fidelity at ±3/±7; it is not a performance improvement |
| A9 | G5b | Robustness variants never perturbed `alpha_pts`, one of the six tuned hyperparameters | Found by a coverage test | Medium: G5b was blind to one source of parameter uncertainty | Added `alpha_pts ×0.5 / ×2` (13 variants). 90% of 13 still allows exactly one failing variant, the same tolerance as 10 of 11 |
| A10 | Grading | Moneyline CLV ignored ties; postponed games could be graded as played | — | Low | Tie-aware CLV. A game played > 36 h after the logged kickoff is VOID (`Rules.postpone_hours`) |
| A11 | Attribution | Data and price failures were filed under G6 (adversarial): LINEUP_UNCONFIRMED, PRICES_INTERNALLY_INCONSISTENT, STALE_QUOTE | Funnel showed G2 192/192 while half the slate had no listed starter | Medium: the funnel misreported *why* candidates failed | Reclassified: unconfirmed starter → G2 (DATA); stale / inconsistent price → G1 (PRICE). Same candidates fail; the reason is now correct |
| A12 | Diagnostics | `consensus_fair` (P(win \| no push)) stored next to `p_posterior_win` (unconditional) | Not comparable side by side | Low | Both are stored, plus `p_novig_win_at_bet_line` (unconditional, at the bet line), `p_market_implied` (vig-inclusive) and `p_breakeven` |
| A13 | Min odds | Rounding required prices to the nearest integer could round to a price that fails the threshold | — | Low | Required prices round toward the stricter side (ceiling in American odds, both branches) |
| A14 | Settlement data | Score integrity not checked | — | Low | Each scan reconciles pbp final scores with the schedule file for the last two weeks (`DATA_SCORE_MISMATCH`). Tests reconcile schedule `result`/`total` with its own scores for every game since 1999 |

## Timestamp consistency

| ID | Finding | Consequence | Handling in v1.1 |
|---|---|---|---|
| T1 | ESPN publishes **no operator update timestamp**, only the fetch time is known (`book_updated_available = 0.0` in every scan) | The v1.0.1 `STALE_QUOTE` check compared operator timestamps only when ≥ 2 were present, so with ESPN it **could never fire**: it passed silently | Freshness = fetch age (≤ 30 min) for every quote. Lag (≤ 10 min behind the freshest operator) and side skew (≤ 2 min between the two sides) run whenever operator timestamps exist (The Odds API gives one per market). The scan's timestamp report records what could not be checked |
| T2 | The nflverse snapshot has neither a book nor a timestamp | It can never be "current" | Always `verified = False`. Excluded from consensus whenever live quotes exist (A4) |
| T3 | DraftKings' own board is internally inconsistent in two games (moneyline-implied margin vs spread: SF@LAC z = −2.3, CIN@IND z = −3.2; historical sd 1.3 pts) | One leg is likely stale or mid-move | `PRICE_INTERNALLY_INCONSISTENT` is now a G1 (price-integrity) failure with the z-score in the detail |
| T4 | Kickoffs are in US Eastern time in the schedule file | DST errors would mis-order "pre-kickoff" | Converted with `tz_localize("America/New_York")`. The scan of record is the last prediction logged before kickoff |
| T5 | Frozen lines (one operator unchanged while others move) need history | Not detectable from one snapshot | Line-history store (`ledger/lines/lines_<season>.jsonl`, hash-chained). `FROZEN_WHILE_MARKET_MOVED` after ≥ 3 identical snapshots while consensus moved ≥ 2 pp |

## Verified correct (no change needed)

- **Vig removal.** All four methods normalise to 1 and give 0.5 for symmetric prices. Power solves `q1^k + q2^k = 1`. Power and Shin move more of the margin onto the longshot than proportional de-vigging. On 4,022 closing moneylines (2012–26) power is the best-calibrated method, but not significantly (Δ log loss vs proportional −0.0003 ± 0.0004).
- **EV with refunded pushes.** `EV = p_win·(d − 1) − p_loss`. It matches a 200k-trial settlement simulation, and EV is exactly 0 at the break-even probability.
- **Spread convention.** nflverse `spread_line` is the home-margin handicap (positive = home favoured). Our spread settlement matches nflverse's `result`/`spread_line` for every game since 1999. ESPN and The Odds API team handicaps are converted (home +10 → −10) and tested.
- **Posterior.** At c = 0 the posterior equals the market at the consensus line. A better line has exactly the value the key-number pmf assigns (tested to 1e-9).
- **Ledger.** Edits, deletions and appends to a corrupted chain are detected or refused. The committed ledger verifies (772 records after the v1.1 scan).

## Player props

EDGE's scan universe does not include player props (no prop feed is reachable). Settlement rules are defined and tested for when one is added: DNP → void; exact landing on an integer line → push; official stats at settlement, with no re-grading after stat corrections. Rules are explicit data (`settlement.Rules`) and their version is written on every result record, because operators differ.
