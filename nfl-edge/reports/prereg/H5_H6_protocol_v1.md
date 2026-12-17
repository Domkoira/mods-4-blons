# Pre-registration: H5 (family disagreement) and H6 (spread compression)

**Protocol id:** `EDGE-PREREG-H5H6-v1`
**Status:** FROZEN at the ledger record of `record_type = "preregistration"` that carries this file's SHA-256. The freeze time **T0** is that record's `logged_utc`.
**Evaluation code (frozen):** `edge/prereg.py`, `edge/holdout.py`, `tests/test_prereg.py`. Their hashes are in the same record.
**Parent commit at freeze:** `968130d` (EDGE v1.1).

This document fixes, before any new observation, what H5 and H6 claim, how they are measured, which data count as evidence, and what result would support or fail them. It is never edited after T0. A change requires a new protocol version and a ledger record of `record_type = "preregistration_amendment"` (section 12).

---

## 1. Why this exists

EDGE v1.1 found two patterns in its own 2018–2026 walk-forward predictions:

- **H5:** when the model's two feature families disagree about which side of the closing spread is right, the model's deviation from the market seems to carry more information than when they agree.
- **H6:** the model's spread deviations are compressed toward zero in a way the market's own errors do not explain.

Both were found by looking at the same data they would be tested on. They are therefore **hypotheses, not findings**. Neither is used by any qualification gate, and neither may be used by one until this protocol says it is supported.

The question this protocol answers is narrow. Does EDGE carry measurable, repeatable information beyond the closing market in the specific ways H5 and H6 claim? It does not ask for more picks.

## 2. What had been seen before T0 (disclosure)

| Data | Seen before T0? | How |
|---|---|---|
| 2016–2026 (through week 14) games, play-by-play, closing lines | **Yes** | Model development. Params tuned on 2018–21 RMSE. H5/H6 generated from 2018–26 walk-forward output (n = 2435). |
| 2018–2026 discovery statistics for H5/H6 | **Yes** | Section 9 reproduces them. They are reference values only and never count as evidence. |
| 1999–2015 nflverse schedule rows (`games.csv`) | Partly | The file was loaded and then filtered to seasons ≥ 2016 for modelling. Column availability (spread_line, QB ids) was counted for 1999–2015. The v1.1 de-vig diagnostic used 2012–2015 closing moneylines and their results, but **no model prediction**. |
| 1999–2015 play-by-play | **No** | Never downloaded. No model prediction, family prediction, deviation or H5/H6 statistic has ever been computed for any game before 2016. |
| Games kicking off after T0 | **No** | Outcomes unknown at T0. |

General knowledge of NFL betting markets (for example, that closing spreads are hard to beat) is not "untouched" for anyone. The 1999–2015 holdout is untouched only in the sense stated in the table.

## 3. Hypotheses (directional, one-sided)

**H5 (family disagreement):** the information slope of the combined model's deviation from the closing spread is larger in games where the EPA-only and scoreboard-only families disagree about the side than in games where they agree.
θ5 = c_D − c_A > 0.

**H6 (compression):** removing the line-dependent compression component from the model's deviation raises the information slope.
θ6 = c(Δ_dc) − c(Δ_raw) > 0, computed on the same games.

The null for each is θ ≤ 0. There is no two-sided claim. A negative estimate counts against the hypothesis; it is not a "reverse finding".

## 4. Definitions

Unit: **one NFL game** (regular season and playoffs), spread market only, home-margin convention.

| Symbol | Definition |
|---|---|
| `result` | home score − away score (nflverse `result`) |
| `L` | **nflverse closing `spread_line`** (home expected margin; + = home favoured). This is the primary closing line. |
| `pred` | Combined two-stage model margin (`pred_margin`), frozen params `{"half_life":20,"offseason_gap":12.0,"alpha_team":16,"alpha_qb":4,"alpha_pts":10,"use_qb":true,"garbage_weight":1.0}` |
| `E`, `P` | Single-family margins: EPA family `["epa_net","home","rest_diff"]` and points family `["pts_margin","home","rest_diff"]`. OLS, fit on REG games of seasons < S. |
| `y` | `result − L` (market residual) |
| `x` | `pred − L` (model deviation) |
| group | **A** if sign(E − L) = sign(P − L) ≠ 0. **D** if the signs are opposite and both nonzero. **X** (excluded from group statistics, counted) if E = L or P = L exactly, or either is missing. |
| c(·) | Information slope: OLS slope, with intercept, of `y` on the stated deviation. |
| c_G | c(x) within group G |
| C1 (frozen) | Calibrated margin `pred_cal = −0.00233791 + 0.98969928 · pred` |
| C2 (frozen) | Compression component `K = 0.21833229 − 0.14483672 · L`; `Δ_raw = x`; `Δ_dc = x − K` |

C1 and C2 were estimated on the discovery sample and are frozen as constants. They are never refit on holdout or prospective data. Refitting them later would create a new protocol version.

**Primary estimands**
- θ5 = c_D − c_A
- θ6 = c(Δ_dc) − c(Δ_raw)

**Pre-specified secondary estimands.** These are reported every time. They support interpretation but never decide on their own.

| id | Estimand | Discovery direction |
|---|---|---|
| S1 | Joint regression `y = a + b_E·(E − L) + b_P·(P − L)`: b_E, b_P | b_E > 0, b_P ≤ 0 |
| S2 | EPA-side ATS rate in D games: side = sign(E − L), pushes excluded; vs 50% and vs 52.38% (−110 breakeven) | > 50% |
| S3 | c_D, c_A, c_all separately | c_D > c_A |
| S4 | *(prospective only)* **H5-CLV:** θ5_clv = c_clv,D − c_clv,A, where c_clv is the slope of line movement `L − L_pred` on `pred − L_pred`. Groups are formed against `L_pred` (information available at prediction time). `L_pred` is the multi-source consensus spread recorded at the scan of record. | > 0 (no discovery estimate exists) |
| S5 | *(prospective only)* EPA-side movement in D: mean of sign(E − L_pred)·(L − L_pred) | > 0 |

S4 tests a **different claim**: "disagreement predicts where the market moves", not "disagreement predicts outcomes". A supported S4 is never reported as support for H5.

**H6 tracking.** Reported every time, descriptive only.
- Per-game table: raw margin, calibrated margin, closing spread, actual margin, raw and de-compressed deviation, residuals.
- Mean residual of `result − pred_cal` (calibration-in-the-large).
- Calibration slope of `result` on `pred_cal`.
- RMSE of the raw model, the calibrated model and the closing line.
- Compression index: slope of `pred` on `L`. Discovery value is 0.855.

**Sensitivity.** Descriptive only; no decision. Repeat θ5 and θ6 with `L` replaced by EDGE's own recorded close (the last consensus snapshot in `ledger/lines` before kickoff), on games where one exists.

## 5. Samples

### (a) Untouched historical holdout. Run once, replication evidence only.
- Built by `python -m edge.holdout` in its own process:
  - `data.FIRST_SEASON = 1999` for that process only;
  - a separate walk-forward cache;
  - games and play-by-play restricted to seasons ≤ 2015;
  - the same frozen model code and params.
- Seasons 1999–2001 are **burn-in** and never evaluated (cold ratings, cold QB-experience counts, and stage-2 needs a prior season).
- **Evaluation seasons 2002–2015**, REG + POST.
- Inclusion: non-missing `result`, `L`, `pred`, `E`, `P`. Nothing else is filtered.
- The holdout result and a hash of its frame are appended to the ledger as `record_type = "holdout_result"`. The code refuses to run a second time unless given `--rerun-reason`. A rerun is a reported deviation, and both results stay in the ledger.
- The C2 map was fit on 2018–26 and is applied to 2002–15. This tests whether it transfers across eras. It is not a forward-in-time test. Only the prospective sample is that.
- A holdout result **cannot promote** H5 or H6 to "validated". It counts as replication evidence for or against.

### (b) Prospective sample. The only sample that can support H5 or H6.

Unit: a game whose kickoff is after T0 and that has an eligible `model_output` ledger record. A record is eligible only if:
1. `logged_utc ≥ T0` and `logged_utc < kickoff_utc`;
2. `model_version ≥ 1.2.0`;
3. `params_sha` equals the frozen params hash;
4. `model_code_sha` equals the frozen model-code hash, or an accepted `model_equivalence` record covers it (section 11).

When a game has several eligible records, the **last pre-kickoff** one is used.

`result` and `L` come from nflverse `games.csv` at evaluation time; its SHA-256 is stored with every result. Games awaiting a result, missing a closing spread, or without an eligible record are counted and reported, **never imputed**.

### (c) Discovery sample: 2018–2026 through week 14
In-sample reference only (section 9). It never counts as evidence. Games from 2026 week 15 onward that kick off before T0 belong to no sample.

## 6. Inference

- Week-clustered percentile bootstrap. A cluster is a season-week. B = 2000, seed 20261217.
- All statistics are computed on the same resamples, so θ5 and θ6 are paired differences.
- Reported for every statistic: estimate, bootstrap se, one-sided lower bounds at α = 0.05 and α = 0.05/3, and a 90% interval.
- The EPA-side ATS rate also gets a naive binomial p-value, labelled as ignoring clustering.
- Nothing is estimated with fewer than 10 games or 3 week clusters.

## 7. Decision rules (fixed)

| Sample | Rule | Labels |
|---|---|---|
| Discovery | none | `IN-SAMPLE REFERENCE - NOT EVIDENCE` |
| Holdout | one-sided 95% lower bound > 0, and n_D, n_A ≥ 150 | `HOLDOUT - REPLICATED (replication evidence only; cannot promote)`, `HOLDOUT - NOT REPLICATED`, `HOLDOUT - INSUFFICIENT SAMPLE` |
| Prospective, weekly | none | `INTERIM - NO DECISION` |
| Prospective, planned look k ∈ {1, 2, 3} | Look k uses all eligible games through the Super Bowl of season 2026 + k. **Supported** iff the one-sided lower bound at α = 0.05/3 ≈ 0.0167 is > 0 and (H5 only) n_D, n_A ≥ 150. | `LOOK k - SUPPORTED (prospective)`, `LOOK k - NOT YET SUPPORTED`, `LOOK k - INSUFFICIENT SAMPLE`, and at k = 3 `LOOK 3 - NOT CONFIRMED` |

- Bonferroni across the three looks keeps the familywise one-sided error per hypothesis at or below 0.05 whenever looks are taken.
- H5 and H6 are separate hypotheses, each with its own α.
- H5-CLV (S4) uses the same look rule. Its label says "line movement only; not outcome evidence".

**What "SUPPORTED" permits.** Only that a v2 qualification design may cite the hypothesis. It does not change any existing gate or threshold, and it does not create recommendations.

**What "NOT CONFIRMED" at look 3 means.** The hypothesis is retired for this model. Its scan tag stays informational and is labelled "not confirmed".

**No early stopping** for success or futility. No action is conditional on interim numbers.

## 8. What this protocol forbids

- Using prospective outcomes, or holdout results, to tune any model parameter, family definition, C1/C2 coefficient, gate threshold, de-vig method or sample filter.
- Changing the closing-line source, the grouping rule, the clustering unit, B, the seed or α after T0.
- Reporting subgroups (by season, spread size, favourite/underdog and so on) as confirmatory. They may be shown only labelled "exploratory, not pre-registered".
- Dropping games after their outcome is known. Every exclusion is by the rules in section 5 and is counted.
- Rewriting or deleting ledger records. Corrections are new records that reference the old ones.
- Promoting a discovery or holdout pattern to "validated".

Allowed and part of the frozen procedure: the model's routine weekly refit of team/QB ratings on newly completed games, and the yearly refit of stage-2 and family maps on all seasons before S. That is how every discovery prediction was made.

## 9. Discovery reference (in-sample; reproduced by the frozen code)

`python -m edge.prereg --sample discovery --frame <validation frame>`: n = 2435 games (2018–2026 wk14), 187 week clusters, agree 1652, disagree 783 (32.2%), excluded 0.

| statistic | estimate | se | one-sided 95% LB | 90% CI |
|---|---|---|---|---|
| θ5 = c_D − c_A | +0.452 | 0.292 | −0.008 | [−0.008, +0.936] |
| c_D | +0.506 | 0.281 | +0.055 | [+0.055, +0.979] |
| c_A | +0.054 | 0.094 | −0.100 | [−0.100, +0.207] |
| c_all | +0.097 | 0.089 | −0.051 | [−0.051, +0.242] |
| b_E / b_P (joint) | +0.207 / −0.139 | 0.090 / 0.085 | | |
| EPA-side ATS in D (n = 765) | 53.3% | 1.8pp | 50.3% | naive p vs 52.38% = 0.31 |
| θ6 | +0.040 | 0.030 | −0.009 | [−0.009, +0.088] |
| compression slope (pred on L) | 0.855 | 0.011 | | |
| RMSE model / line | 12.94 / 12.69 | | | |

Even in-sample, neither hypothesis clears its own one-sided 95% bound, so the discovery evidence is weak. The closing line is a better point forecast than the model (lower RMSE). In D games the model's deviation is small: sd(x) is 1.53 points in D against 3.29 in A, because the two families pull in opposite directions. A real c_D therefore acts on small deviations, and its betting value is bounded even if the hypothesis is true.

The joint regression (b_E > 0, b_P < 0) gives an alternative reading of H5: the combined model may simply **over-weight the scoreboard family** relative to what the market leaves unpriced. That is a model-specification issue rather than a property of "disagreement" itself. Both readings predict θ5 > 0. They are separated by S1, which is reported every time.

## 10. Power and sample size (stated before any data)

These assume se(θ5) scales as 0.292·√(2435/n), with 32.2% of games in D. Prospective n assumes about 61 games remain in 2026 after T0 and about 285 per season after that.

| Sample | n games | n_D | se(θ5) | Power at θ5 = 0.45 / 0.25 / 0.10 | se(θ6) | Power at θ6 = 0.04 |
|---|---|---|---|---|---|---|
| Prospective look 1 (through 2027), α = .0167 | ~346 | ~111 | 0.78 | 6% / 4% / 2% | 0.080 | 5% |
| Prospective look 2 (through 2028), α = .0167 | ~631 | ~203 | 0.57 | 9% / 5% / 3% | 0.059 | 7% |
| Prospective look 3 (through 2029), α = .0167 | ~916 | ~295 | 0.48 | 12% / 5% / 3% | 0.049 | 10% |
| Untouched holdout 2002–15, α = .05 | ~3738 | ~1204 | 0.24 | 60% / 28% / 11% | 0.024 | 50% |

Games needed for 80% power at α = 0.0167: about 9,000 at θ5 = 0.45, about 29,000 at θ5 = 0.25, and about 180,000 at 0.10. Discovery point estimates are usually inflated by selection, so the smaller values are the realistic ones.

**Consequences, accepted in advance:**
1. Look 1 will almost certainly read `INSUFFICIENT SAMPLE` for H5 (n_D ≈ 111 < 150).
2. An outcome-based prospective test of H5 or H6 is badly underpowered for any plausible effect within three seasons. "NOT YET SUPPORTED" is the expected result **even if the hypothesis is true**. It must not be read as evidence of no effect, nor used as a reason to loosen this protocol.
3. The holdout is the only well-powered test, and it is replication evidence only.
4. The line-movement endpoint S4 is roughly ten times less noisy: se(θ5_clv) ≈ 0.05–0.10 at look 1, assuming the sd of the movement from scan to close is 0.8–1.6 points. It is the fastest way to learn whether the disagreement signal is information the market later prices in. That is a different and weaker claim than H5, and is reported as such. The movement sd is a nuisance parameter and may be re-estimated. The rules may not be.

## 11. Model identity and changes

- `model_code_sha` hashes `edge/data.py`, `edge/model.py`, `edge/pipeline.py`, `scan.family_predictions`, `scan.FAMILIES` and `model_validation.family_walkforward` (see `prereg.model_code_sha()`). Its frozen value is in `edge/prereg.py` and in the freeze record.
- If any of that code changes, predictions from the new code enter the prospective sample only after a `model_equivalence` ledger record shows the new code reproduces the frozen code's predictions for all discovery-sample games: at least 2000 games compared, max |Δ| ≤ 1e-9 for `pred`, `E` and `P`.
- Otherwise the new code is **a new model**. Its prospective sample starts from zero under a new protocol version, and this protocol's sample stops accruing.
- Scanner, gate, report and odds code are outside the model hash. They may change without affecting eligibility, as long as `model_output` records keep logging the fields in section 13.

## 12. Amendments and deviations

- An amendment is allowed only for a defect that prevents computation (a crash, a data-format change, a missing column). It must be recorded **before** the affected estimand has been computed on the affected sample.
- Each amendment is:
  - a new protocol file (`..._v1.1.md`) and code version;
  - a `preregistration_amendment` ledger record with the reason, a diff hash, and the list of samples on which any estimand had already been computed.
- Any change made after an estimand was seen on a sample is reported as a **deviation**, with results under both versions side by side.

## 13. Logging requirements (prospective)

Every v1.2+ scan of record appends, before kickoff, one `model_output` record per game with:
- `game_id`, `season`, `week`, `kickoff_utc`, `logged_utc`;
- `model_version`, `params_sha`, `model_code_sha`;
- `pred_margin`, `pred_margin_calibrated` (C1), `spread_epa`, `spread_pts`;
- `pred_total`, `total_epa`, `total_pts`, `sigma_margin`, `sigma_total`;
- the QB ids used;
- `line_at_prediction` and `total_at_prediction` (multi-source consensus at scan time; null when no verified price), with their source, operator count and quote timestamp.

Each scan's ledger append is committed and pushed to git before kickoff. That gives an external timestamp in addition to the hash chain.

## 14. Freeze mechanics

The freeze record (`record_type = "preregistration"`, `protocol_id = EDGE-PREREG-H5H6-v1`) stores:
- the SHA-256 of this file, `edge/prereg.py`, `edge/holdout.py` and `tests/test_prereg.py`;
- the frozen model-code and params hashes;
- the SHA-256 of `games.csv` and `pbp_2026.parquet` as of T0;
- the parent git commit.

It is appended to the hash-chained ledger and pushed before any 1999–2015 play-by-play is downloaded and before the first game after T0 kicks off. `edge/holdout.py` refuses to run if any frozen file's hash differs from the record.
