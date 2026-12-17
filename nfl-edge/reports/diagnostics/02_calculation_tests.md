# 2. Calculation test results

`python -m pytest -v tests/`: **254 passed, 0 failed, 0 skipped** (full log: `test_results.txt`). Data-dependent tests use the nflverse cache (`NFL_EDGE_DATA`) and skip, rather than fail, when it is absent. Everything else runs on synthetic inputs with hand-computed expectations.

| Module | Tests | What is pinned down |
|---|---|---|
| `test_market.py` | 166 | American ↔ decimal on a 20-price grid (round-trip, ±100 equivalence); rejection of impossible prices (A1); implied probability and overround; all four de-vig methods normalise on 8 price pairs, give 0.5 when symmetric, and survive zero or negative overround (A3); power solves its own equation; power and Shin shift vig toward the longshot; EV known values; push refund (exactly +p_push); EV vs a 200k-trial settlement simulation; invalid probabilities rejected; break-even gives EV = 0 (60 cases); minimum odds hit the target EV exactly; dEV/dp = decimal odds; Kelly equals numerical log-optimum with pushes (A2), including the 0.0455 regression value |
| `test_settlement.py` | 16 | Spread (favourite, underdog, pick'em, exact landing), total, moneyline ties (two-way push vs three-way loss, A6), props (DNP void, push, missing stat raises), postponement void, P&L, dispatch. **Every completed game since 1999**: settlement agrees with nflverse `result`/`total` and the schedule's scores reconcile |
| `test_posterior.py` | 14 | Key-number pmf normalised, symmetric, with mass spikes at 3 and 7; spread and total posterior equal the market at c = 0 for 5 lines; win + loss + push = 1; monotone in c·Δ; exact value of a half point through 3; moneyline limits (c = 0 → market, c = 1 → model); signed push table differs by sign and is shrunk between raw and pooled (A8); tie rate; no look-ahead in push tables |
| `test_consensus.py` | 16 | Operator registry and independence groups; **DK via ESPN + snapshot = 1 verified operator (A4)**; same-group books count once; a missing side is never imputed; sides from different snapshots are rejected; latest snapshot per operator; modal line; stale quotes excluded; sharp anchor; median without a sharp; unverified-only → 0 verified; de-vig method selectable |
| `test_quality.py` | 9 | Invalid odds dropped and counted; fetch age → stale and unverified; lag behind freshest operator; side skew; robust outlier flagged but not stale; frozen-line detection from history; timestamp report |
| `test_ledger_lines.py` | 7 | Append/verify; editing a historical prediction is detected and further appends are refused; deleted record → sequence break; open predictions; **the committed ledger verifies**; line history record/load/movement/closing (post-kickoff quotes excluded, missing timestamps stored as null, never invented) |
| `test_odds_sources.py` | 6 | ESPN parser and handicap convention; ESPN missing price is skipped, not filled; ESPN outage → empty frame; The Odds API parser (3 operators, per-market timestamps, key sent only in the `x-api-key` header); Odds API 401 → empty quotes + error status; snapshot is unverified |
| `test_scan_logic.py` | 18 | **Thresholds unchanged** (MIN_EV = 1%, 90% variants, ≥ 2 operators, 2.5 sd); every reason code has a category and rank; attribution precedence (data → price integrity → EV → uncertainty → robustness → agreement → adversarial → operator count); required prices round to the stricter side (A13); ML-implied margin round-trip; break-even disagreement root; G3 families use disjoint signal features; every hyperparameter is perturbed (A9) with a one-failure tolerance |
| `test_report.py` | 1 | Marginal, sequential and sole-blocker funnel arithmetic |
| `test_grade.py` | 1 | End-to-end grading of 13 predictions on real 2025 games: outcome = settlement rule, P&L, tie-aware ML CLV, postponement → void, ledger stays valid, a second grading appends nothing |

## Guardrails encoded as tests

- **Standards.** `test_qualification_thresholds_unchanged` fails if MIN_EV, the variant share, the operator minimum or the extreme-disagreement bound is loosened.
- **Never fabricate prices.** Four tests: a missing side, a missing ESPN price, an ESPN outage and an Odds API 401 each leave the quote absent.
- **Never modify history.** Tamper and deletion tests, plus the committed-ledger verification.
