# 7. Prioritized engineering backlog

Ordering principle: fix what makes the pipeline's verdicts *trustworthy* first, then what would make a genuine edge *detectable*. Nothing here lowers a threshold. Items that would change a qualification rule are marked **[standards decision]**: they need your sign-off and, where marked, prospective validation first.

## P0: unblocks the binding constraint (RC1, RC4)

| # | Item | Why | Acceptance |
|---|---|---|---|
| P0-1 | **Add The Odds API key** as a network secret on the "mods-4-blons" environment (steps in `04_odds_integration.md`). *Your action; code is ready* | G1 needs ≥ 2 independent operators; G5a needs a price that can beat a multi-operator consensus. Neither is possible with DraftKings alone | Scan header shows ≥ 2 independent operator groups on ≥ 90% of game-markets; `PRICE_INSUFFICIENT_OPERATORS` disappears as a reason |
| P0-2 | **Scheduled scans at the cadence in `04`** (opening, T−48 h, T−90 min after inactives, T−15 min), each `--live --context --log`, ledger + line history committed after each | Starters are confirmed only near kickoff (RC4). Frozen-line detection and own-close CLV need ≥ 3 snapshots | Each game has ≥ 3 snapshots per operator in line history before kickoff; week-N candidates at T−90 min pass G2 when starters are listed |
| P0-3 | **Report funnels per week** (bettable week vs look-ahead week) | Half of every current funnel is week N+1, structurally DATA-failed (`DATA_STARTER_UNCONFIRMED`), which obscures the bettable slate | The report shows separate funnels; week N+1 is labelled "early-line tracking (H3)", not qualification |
| P0-4 | **Measure cross-operator price dispersion** from line history after 2–3 weeks | Whether price dislocations that beat the consensus *exist* at a usable rate is currently unmeasured, and it decides whether EDGE can ever qualify anything with today's model | Weekly table: share of game-markets where the best fresh, non-outlier price beats the consensus no-vig price, by market and operator |

## P1: correctness and statistical honesty of the gates

| # | Item | Why | Acceptance |
|---|---|---|---|
| P1-1 | **Include de-vig method uncertainty in G5a** (EV > 0 under all four de-vig methods) **[standards decision: stricter]** | Method choice moves moneyline EV by 2.4 pp on average (up to 15 pp on longshots), and 4,022 historical moneylines can't tell the methods apart. Already recorded per candidate (`ev_by_devig_method`) | Gate uses min EV across methods; unit-tested |
| P1-2 | **Replace G3 with a genuinely independent check**, only after prospective validation **[standards decision]** | The two families correlate 0.49–0.80 and agreement selects the *less* informative games (RC5). Options: ESPN FPI (H4, external), or EPA-vs-points split (H5) | Pre-registered rule: replace only if the alternative's prospective c has a 90% lower bound > 0 over ≥ 1 full season. Until then G3 stays as is (it doesn't bind today) |
| P1-3 | **Fix spread compression** in stage 2 (scale calibration) or use de-compressed Δ (H6) | Model margin vs line slope 0.855: part of Δ is a scale artefact favouring big underdogs | Walk-forward slope of model on line within 0.95–1.05; prospective c of the corrected Δ ≥ current c |
| P1-4 | **Injury- and roster-aware ratings**: use ESPN injury statuses, depth charts and inactives inside the model, not only as flags | Information lag (RC3, r = −0.46 between Δ and line move). The largest disagreements are news the model hasn't seen | Correlation of Δ with post-open line move falls toward 0 in prospective weeks; `MARKET_MOVED_AGAINST` rate falls |
| P1-5 | **Make own-close CLV the primary early metric** once line history has ≥ 4 weeks | nflverse "close" has unknown timing; CLV converges ~10× faster than ROI | `edge.grade` reports CLV vs our own last pre-kickoff consensus, by market and price band |
| P1-6 | **Verify unchecked operator groupings** (Kambi platform, Bally, Hard Rock, offshore books) | G1's independence count is only as good as the registry | Each operator `checked = True` with a source note, or grouped conservatively |
| P1-7 | **CI**: run `pytest` on every push (GitHub Actions; synthetic tests need no data) | 254 tests pin down the calculations; they protect only if they run | Workflow green on the branch; data-dependent tests skip cleanly in CI |

## P2: coverage and depth

| # | Item | Why |
|---|---|---|
| P2-1 | Weather (wind, precipitation) for totals | 38 total candidates carry `WEATHER_UNKNOWN`; wind is the best-documented totals effect the model lacks |
| P2-2 | Sharp anchor access (Pinnacle / Betfair via The Odds API `eu` region; direct APIs need accounts) | A sharp anchor makes the consensus fair price much tighter than a retail median |
| P2-3 | Player props: feed + model (settlement rules already defined and tested) | Props are where retail mispricing is most often reported. It needs its own data and validation, so it is a new model, not an extension |
| P2-4 | Alternate lines / key-number shopping across operators | With multi-operator data, a half point through 3 or 7 can be worth 4–5 pp. This is the most plausible source of qualifying price dislocations |
| P2-5 | Drift alarms: weekly c, family correlation, Brier vs market, posted to the report | Family correlation fell 0.65 → 0.29 (2018 → 2026); 2026 c +0.68 on a partial season |
| P2-6 | Archive ESPN FPI snapshots weekly | Builds the history needed to validate H4 faster than waiting for outcomes alone |

## Pre-registered hypotheses (tracked from the ledger; never bet on until confirmed out of sample)

H1 unproven-QB games, H2 large disagreement, H3 early-line lean CLV, H4 FPI shadow, **H5 EPA side when families split** (new), **H6 de-compressed disagreement** (new). Tags are written on every candidate. `edge.grade` evaluates each tag prospectively.
