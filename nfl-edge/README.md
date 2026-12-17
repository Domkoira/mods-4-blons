# nfl-edge — high-selectivity NFL opportunity discovery

The goal is a durable, independently validated edge, not betting activity. The system scans every priced
NFL game and market, and recommends a bet only if it passes six gates. Every evaluated candidate, rejected
ones included, goes into a tamper-evident ledger **before kickoff**.

> This directory is self-contained and unrelated to the Roblox project in the repository root. Consider
> moving it to its own repository.

## Current status (2026 Week 15–16, model v1.1.0)

**NO QUALIFIED OPPORTUNITIES IDENTIFIED.** See `reports/2026-W15_report_v1.1.md`.

`reports/diagnostics/` holds the v1.1 pipeline diagnostic:

1. `01_pipeline_audit.md`: 14 calculation defects plus timestamp findings, all fixed. None changed a verdict.
2. `02_calculation_tests.md`: 254 unit tests.
3. `03_root_cause.md`: the price is the binding constraint. With one operator, no price can beat the consensus, and the model's information beyond the close has a CI that includes 0.
4. `04_odds_integration.md`
5. `05_model_validation.md`: the two model families are not independent.
6. `06_revised_funnel.md`
7. `07_backlog.md`

Historical scans (`reports/2026-W15_report.md`, v1.0.1) are kept unchanged.

## Design in one paragraph

An independent model (EPA and points ridge ratings with QB effects, refit weekly, walk-forward) produces
a margin and total forecast. The model is *never* trusted directly. Out of sample, the regression
`(outcome − closing line) = a + c·(model − closing line)` measures what fraction *c* of the model's
disagreement with the market is real. Betting probabilities are **market-anchored**:
`p = p_market_fair + [P(line + c·Δ) − P(line)]`. A key-number-aware pmf supplies the local slope, and
push rates come from empirical tables. An edge exists only if the posterior beats the price after vig,
stays positive at a conservative *c* (10th percentile) and across ≥ 90% of model variants, and survives
adversarial checks. With today's evidence (spread c = 0.10, 90% CI [−0.06, 0.23]), the conservative
bound is ≤ 0. So in practice a bet qualifies only when a book's price beats the consensus no-vig fair
price (line shopping), and the model cannot argue otherwise.

## Gates

| Gate (v1.1) | Rule | Failure codes |
|---|---|---|
| G1 price | best quote verified live, fresh (fetch ≤ 30 min, ≤ 10 min behind the freshest operator, sides ≤ 2 min apart, not frozen), consistent (ML-implied margin vs spread \|z\| ≤ 2), and the consensus has ≥ 2 **independent operator groups** | `PRICE_UNVERIFIED`, `PRICE_STALE`, `PRICE_INTERNALLY_INCONSISTENT`, `PRICE_INSUFFICIENT_OPERATORS` |
| G2 data | both teams ≥ 8 games; pbp through last week; both starters listed; pbp scores reconcile with the schedule | `DATA_*` |
| G3 agreement | EPA-only and points-only families on the same side of the market (spread, total **and** moneyline) | `MODEL_FAMILIES_DISAGREE` |
| G4 +EV | posterior EV ≥ +1% per unit at the point estimate of *c* | `NEGATIVE_EV`, `EV_BELOW_THRESHOLD` |
| G5a uncertainty | EV > 0 at *c* = 10th bootstrap percentile (floored at 0) | `EDGE_WITHIN_MODEL_UNCERTAINTY` |
| G5b robustness | EV > 0 in ≥ 90% of 13 hyperparameter variants (every tuned parameter perturbed) | `NOT_ROBUST_TO_PARAMETERS` |
| G6 adversarial | no blocking red-team flag | `LINEUP_CHANGE`, `UNPROVEN_QB`, `QB_STATUS_UNCERTAIN` (nflverse or ESPN), `EXTREME_DISAGREEMENT` (> 2.5 sd), `MARKET_MOVED_AGAINST` |

Thresholds are unchanged from v1.0, and a unit test guards them. Every rejected candidate gets a
**primary reason**: the first failure in dependency order (data → price integrity → EV → uncertainty →
robustness → agreement → adversarial → operator count). All other failures are recorded as **secondary
reasons**, each with a category: DATA, PRICE, NEGATIVE_EV, MODEL_UNCERTAINTY, ROBUSTNESS, MODEL_AGREEMENT
or ADVERSARIAL.

Each candidate also records:

* probabilities: raw model probability with its range across variants; vig-inclusive implied, no-vig (conditional and at the bet line), posterior with its interval (c 90% CI × variants), conservative posterior, and break-even;
* EV: point, interval and conservative; split into market-only and model components; per variant; per de-vig method;
* prices: minimum acceptable odds for G4, for G5a and combined, and the price gap in pp;
* sensitivities: EV per pp of probability, pp needed to qualify, dEV/dc, and break-even disagreement;
* context: operators and independence groups, quote-quality flags, and the FPI shadow probability.

Consensus fair price: median power-devig across operators (one vote each, latest snapshot, both sides from the same snapshot, never imputed) at the modal line. When market-making books
(Pinnacle, Circa, …) quote the game, they become the anchor, because an outlier at a sharp book is the
market *leading*, not a stale price.

## Ledger and evaluation (`ledger/ledger.jsonl`)

* Append-only JSONL. Each record holds `sha256(prev_hash + record)`, so editing any historical line breaks
  `ledger.verify()`. Committing and pushing before kickoff adds an external timestamp.
* Results, closing lines and CLV are appended as new `result` records that reference the prediction by hash.
* The scan of record is the **last pre-kickoff** prediction per game/market/side. Earlier scans stay for audit.
* `python -m edge.grade` reports:
  * ROI and CLV for recommended bets
  * shadow ROI and CLV for every candidate
  * **model-lean CLV**: the side the raw model preferred on every game, bet or not. This is the fastest
    test of whether the model has skill.
  * Brier score and log loss for the raw model, the posterior and the consensus
  * calibration tables
  * breakdowns by market and price band
  * weekly drift series
  * prospective tracking of pre-registered hypotheses

## Pre-registered hypotheses (tracked, never bet until confirmed prospectively)

* **H1**: in 2026, the model's spread disagreement in games with an unproven QB is informative. In-sample
  it was found after looking (31 games, c = 2.15 ± 0.59, against 0.05 over 2018–25), so it is presumed noise.
* **H2**: disagreements of ≥ 5 points cover above 52.4% (55.4% for ≥ 6, n = 101, about 1.1σ).
* **H3**: the model's lean against *early-week* lines (the first scan of the week) earns positive CLV to the
  close. In Week 15 the model's disagreement with the current line was anti-correlated with movement since
  open (r = −0.46, p = 0.008): today's apparent edges are information lag. Whether the model is ever *ahead*
  of the market can only be measured prospectively, so scan early in the week.

* **H4**: ESPN FPI (external, market-free) adds information. Logged as a shadow on every candidate since v1.1.
* **H5**: when the EPA-only and points-only families split, the EPA side covers above 52.4%. Walk-forward
  2018–26 showed 53.3% (n = 765), c +0.51 when split vs +0.05 when they agree. This is exploratory.
* **H6**: the de-compressed disagreement (the line-explained part removed) is more informative. Walk-forward c is 0.15 vs 0.08.

To promote a hypothesis, the prospective (ledger-only) data must have a 90% CI lower bound for *c* above 0.
Once promoted, it gets a new model version; it is never retro-fitted.

## Weekly runbook

```bash
export NFL_EDGE_DATA=~/.cache/nfl-edge              # raw data cache (outside the repo)
pip install pandas numpy pyarrow scipy scikit-learn pytest
python -m pytest tests/                             # 254 calculation tests; must pass before any scan of record
python -m edge.scan --refresh --live --context --log --out reports/<season>-W<wk>_scan.json   # cadence: reports/diagnostics/04
#   --live also appends every quote to ledger/lines/lines_<season>.jsonl (hash-chained line history)
python -m edge.report reports/<...>_scan.json --out reports/<...>_report.md
git add ledger reports && git commit -m "scan W<wk>" && git push   # before kickoff: external timestamp
python -m edge.grade                                # after games: append results, CLV, metrics
python -m edge.validate                             # re-run out-of-sample validation (monthly)
python -m edge.model_validation                     # family independence, calibration, bands, push tables, drift
python -m edge.diagnostics                          # revised funnel + attribution from the ledger
```

`--live` pulls current and opening prices:

* **ESPN** (keyless; currently the DraftKings feed only). Tested 2026-12-17.
* **The Odds API**: dozens of operators with per-market timestamps. The key is sent **only** in the
  `x-api-key` header. In a cloud session, save it as a network secret on the "mods-4-blons" environment
  (host `api.the-odds-api.com`, header `x-api-key`, no prefix). Elsewhere, set `ODDS_API_KEY`. This is the
  only practical multi-operator source, and **G1 needs ≥ 2 independent operator groups**, so no bet can
  qualify until it is configured.
* Action Network and DraftKings direct refuse automated clients (403).

Every adapter fails closed, records its status in the scan meta, and saves raw responses (never keys)
for audit. Missing prices are never imputed. Without live quotes the scanner falls back to the unverified
nflverse snapshot, which can never pass G1.

## Governance

* Parameters (`params.json`) were tuned only on 2018–21 forecast RMSE (market-free) and then frozen.
  Re-tuning happens only in the off-season, on completed seasons, under a new `MODEL_VERSION`.
* Never edit or delete ledger records. Corrections are new records.
* Model confidence (raw EV) and estimated profitability (posterior EV) are reported separately. Out of
  sample, the raw model claimed +11.5% EV on spreads and realized −2.8%.

## Modules

`data` ingestion · `model` ratings, stage-2 and key-number pmf · `pipeline` walk-forward · `backtest`
information test, calibration and naive ROI · `market` price math (conversions, de-vig, EV, minimum odds,
Kelly) · `settlement` explicit, versioned settlement rules · `posterior` market-anchored probabilities,
operator-independent consensus and push tables · `odds` operator registry and quote adapters · `quality`
staleness, skew, outlier and frozen-line checks · `lines` hash-chained line history · `scan` gates,
diagnostics and failure attribution · `ledger` hash chain · `grade` settlement, CLV, ROI, Brier,
calibration and drift · `report`, `validate`, `model_validation`, `diagnostics` markdown outputs ·
`tests/` unit tests.
