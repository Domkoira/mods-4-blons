# nfl-edge — high-selectivity NFL opportunity discovery

The goal is a durable, independently validated edge, not betting activity. The system scans every priced
NFL game and market, and recommends a bet only if it passes six gates. Every evaluated candidate, rejected
ones included, goes into a tamper-evident ledger **before kickoff**.

> This directory is self-contained and unrelated to the Roblox project in the repository root. Consider
> moving it to its own repository.

## Current status (2026 Week 15–16 scan)

**NO QUALIFIED OPPORTUNITIES IDENTIFIED.** See `reports/2026-W15_report.md` and `reports/validation.md`.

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

| Gate | Rule |
|---|---|
| G1 price | best quote is from a live API, ≤ 30 min old, and ≥ 2 verified books form the consensus |
| G2 data | both teams ≥ 8 current-season games of play-by-play; data through the previous week; starters identified |
| G3 estimate | finite model estimate and EPA-only/points-only model families agree on the side |
| G4 +EV | posterior EV ≥ +1% per unit at the point estimate of *c* |
| G5 robust | EV > 0 at *c* = 10th bootstrap percentile (floored at 0) **and** EV > 0 in ≥ 90% of 11 hyperparameter variants |
| G6 adversarial | no blocking flag: `LINEUP_CHANGE`, `UNPROVEN_QB`, `LINEUP_UNCONFIRMED`, `QB_STATUS_UNCERTAIN`, `MODEL_FAMILIES_DISAGREE`, `EXTREME_DISAGREEMENT` (> 2.5 sd), `PRICES_INTERNALLY_INCONSISTENT` (ML-implied margin vs spread, \|z\| > 2), `MARKET_MOVED_AGAINST` (line moved ≥ 3 pts since open away from the model's side), `STALE_QUOTE` |

Consensus fair price: median power-devig across books at the modal line. When market-making books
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

To promote a hypothesis, the prospective (ledger-only) data must have a 90% CI lower bound for *c* above 0.
Once promoted, it gets a new model version; it is never retro-fitted.

## Weekly runbook

```bash
export NFL_EDGE_DATA=~/.cache/nfl-edge              # raw data cache (outside the repo)
pip install pandas numpy pyarrow scipy scikit-learn
python -m edge.scan --refresh --live --log --out reports/<season>-W<wk>_scan.json   # Tue/Wed openers, Fri after injury designations, Sun AM
python -m edge.report reports/<...>_scan.json --out reports/<...>_report.md
git add ledger reports && git commit -m "scan W<wk>" && git push   # before kickoff: external timestamp
python -m edge.grade                                # after games: append results, CLV, metrics
python -m edge.validate                             # re-run out-of-sample validation (monthly)
```

`--live` pulls current and opening prices from three sources:

* **ESPN** (keyless; currently the DraftKings feed). Tested 2026-12-17.
* **Action Network**. It answered 403 "Request blocked" (CloudFront bot protection) to this client.
* **The Odds API**. Needs `ODDS_API_KEY` (passed in the query string). This is the only practical
  multi-book source, and **G1 needs ≥ 2 independent books**, so no bet can qualify until it, or another
  multi-book feed, is configured.

Every adapter fails closed and saves raw responses for audit. Without live quotes the scanner falls back
to the unverified nflverse snapshot.

## Governance

* Parameters (`params.json`) were tuned only on 2018–21 forecast RMSE (market-free) and then frozen.
  Re-tuning happens only in the off-season, on completed seasons, under a new `MODEL_VERSION`.
* Never edit or delete ledger records. Corrections are new records.
* Model confidence (raw EV) and estimated profitability (posterior EV) are reported separately. Out of
  sample, the raw model claimed +11.5% EV on spreads and realized −2.8%.

## Modules

`data` ingestion · `model` ratings, stage-2 and key-number pmf · `pipeline` walk-forward · `backtest`
information test, calibration and naive ROI · `posterior` market-anchored probabilities, consensus and
push tables · `odds` quote adapters · `scan` gates and adversarial checks · `ledger` hash chain · `grade`
CLV, ROI, Brier, calibration and drift · `report`, `validate` markdown outputs.
