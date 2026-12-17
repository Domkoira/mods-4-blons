# EDGE research report — 2026 week 15

Generated 2026-12-17T22:10:36+00:00. Ledger: ok (1227 records, chain intact). Line history: ok (960 records, chain intact).

Purpose: measure whether EDGE carries information beyond the closing market. Pick volume is not a success metric.

## Scans of record this week

| seq | run (UTC) | model | candidates | model outputs |
|---|---|---|---|---|
| 0 | 2026-12-17T20:25:36+00:00 | v1.0-2026W15 | 192 | 0 |
| 193 | 2026-12-17T20:28:03+00:00 | v1.0.1-2026W15 | 192 | 0 |
| 386 | 2026-12-17T20:31:11+00:00 | v1.0.1-2026W15 | 192 | 0 |
| 579 | 2026-12-17T21:00:52+00:00 | v1.1.0-2026W15 | 192 | 0 |
| 773 | 2026-12-17T21:55:01+00:00 | v1.2.0-2026W15 | 192 | 33 |
| 1000 | 2026-12-17T22:00:02+00:00 | v1.2.1-2026W15 | 192 | 33 |

## 1. Data coverage

- Play-by-play through week 14 (scan week 15). Score mismatches: none.
- Data fingerprint: `{'games_csv_sha': 'd160362441e1938f', 'pbp_2026_sha': '5a37fbd716c2733c'}`. Invalid quotes dropped: 0.

## 2. Independent book coverage

- **espn**: ok, 192 quotes, operators ['draftkings']
- **the-odds-api**: UNAVAILABLE (HTTP 401: b'{"message":"API key is not valid. Get an API key at https://the-odds-api.com",)
- Games priced: 32. Games with ≥ 2 independent, ownership-checked groups: **0**.
- Operators seen: ['draftkings']; independent groups: ['draftkings'].
- Market status (game × market): moneyline: {'SINGLE_OPERATOR_GROUP': 32}; spread: {'SINGLE_OPERATOR_GROUP': 32}; total: {'SINGLE_OPERATOR_GROUP': 32}
- Closing-price capture: 0/0 kicked-off games have our own quote ≤ 60 min before kickoff.

## 3. Candidates and rejection reasons (latest scan of record)

- Candidates evaluated: 192; status {'REJECTED': 192}.
- Primary rejection category: {'DATA': 96, 'NEGATIVE_EV': 90, 'PRICE': 6}.
- Primary code: {'DATA_STARTER_UNCONFIRMED': 96, 'NEGATIVE_EV': 90, 'PRICE_INTERNALLY_INCONSISTENT': 6}.
- Candidates failing for each category (primary or secondary): {'MODEL_UNCERTAINTY': 192, 'ROBUSTNESS': 192, 'PRICE': 192, 'NEGATIVE_EV': 192, 'DATA': 96, 'ADVERSARIAL': 89, 'MODEL_AGREEMENT': 70}.
- Market-only EV (what the price costs): -0.0460 [-0.0491, -0.0429] (n=192); model component: +0.0008 [-0.0011, +0.0027] (n=192).

**NO QUALIFIED OPPORTUNITIES IDENTIFIED.**

## 4. Model calibration (prospective, raw model vs closing price)

- Eligible graded games: 0.
- No post-freeze game has been graded yet.

## 5. H5 / H6 (pre-registered, protocol `EDGE-PREREG-H5H6-v1`, T0 2026-12-17T21:51:14+00:00, amendments 1)

- **Prospective (interim — no decision):** n=0 graded games (disagree 0, agree 0). fewer than 10 games or 3 weeks: nothing estimable yet Decisions: {'H5': 'NOT ESTIMABLE', 'H6': 'NOT ESTIMABLE'}.
- Ineligible/pending records: {'kickoff_before_freeze': 0, 'logged_before_freeze': 0, 'logged_at_or_after_kickoff': 0, 'model_version_below_1.2.0': 0, 'params_not_frozen': 0, 'model_code_not_frozen': 33, 'records': 66, 'games_with_eligible_prediction': 33, 'awaiting_result': 33, 'missing_closing_spread': 0}.
- **Untouched holdout 2002–2015 (run once, ledger seq 1226):** n=3738 (disagree 1292). Decisions: {'H5': 'HOLDOUT - NOT REPLICATED', 'H6': 'HOLDOUT - REPLICATED (replication evidence only; cannot promote)'}.
  - theta5: -0.020 (se 0.271, one-sided 95% LB -0.469)
  - theta6: +0.057 (se 0.023, one-sided 95% LB +0.019)
  - c_all: +0.271 (se 0.082, one-sided 95% LB +0.140)
  - c_D: +0.253 (se 0.258, one-sided 95% LB -0.169)
  - c_A: +0.273 (se 0.086, one-sided 95% LB +0.138)
- Discovery reference (in-sample, never evidence; v1 model): theta5 +0.452 (se 0.296), theta6 +0.040 (se 0.030), c_all +0.097.
- Discovery reference with the franchise-code fix (v1.2.1, in-sample): theta5 +0.401 (se 0.297), theta6 +0.041 (se 0.030), c_all +0.131.

## 6. CLV and ROI (graded candidate records)

- Prediction records: 192; graded: 0.
- No graded candidates yet.

## 7. Uncertainty and sample size

- Planned look 1 (after the 2027 season) is expected to read INSUFFICIENT SAMPLE for H5 (≈111 disagreement games < 150).
- Power for an outcome-based prospective H5 test stays below 15% through look 3 even at the inflated discovery effect (protocol section 10).
- Line-movement endpoints (theta5_clv, c_clv_all) are roughly 10× less noisy and are the first prospective signal worth watching. They measure whether the market moves toward EDGE, not whether EDGE beats the close.
- Weekly numbers are interim. No model, gate or threshold changes in response to them (protocol section 8).
