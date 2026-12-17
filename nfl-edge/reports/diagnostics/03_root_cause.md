# 3. Root-cause analysis: why EDGE produces zero qualified opportunities

**Short answer: the zero is the correct output of the current inputs, not a malfunction.** The binding constraint is economic. With one reachable operator, every price is that operator's price, and its margin (about 4.4% on spreads and totals) exceeds anything the model can add (at most +3.4% on this slate). The model's demonstrated information beyond the closing line has a 90% interval that includes zero, so G5a correctly reduces to "the price must beat the consensus no-vig price". One operator cannot beat itself.

The evidence, ordered from binding to non-binding:

## RC1: Single operator. No price can beat the consensus (binding, structural)

- Every quote comes from one independent operator group: DraftKings, read via ESPN. The Odds API (dozens of operators) returned 401 for lack of a key. DraftKings direct and Action Network refuse automated clients (403).
- **Market-only EV** is the posterior at c = 0: the price against the consensus no-vig price at the bet line. It averages −4.3% (spread), −4.4% (total) and −5.1% (moneyline). The best value in each market is −3.7%, −4.0% and −1.3%.
- G5a needs EV > 0 at c = max(c₁₀, 0) = 0, i.e. market-only EV > 0. With one operator that is impossible by construction. **Every candidate needs at least 2.0–2.6 pp of implied probability better than DraftKings offers** (median 2.6–2.8 pp; see `06_revised_funnel.md`).
- **No gate is a sole blocker for any candidate.** Every candidate fails at least 4 gates, and switching off G1, G2, G3 and G6 together still yields 0 qualifiers, because G4 and G5 fail all 192 on their own.

## RC2: The model has no demonstrated information beyond the close (binding)

- Information slope c, walk-forward 2018–26 against closing lines: spread +0.097 [−0.058, +0.231], total +0.004 [−0.139, +0.149], moneyline +0.047 [−0.126, +0.219]. It is stable across 2018–21 and 2022–26 (spread 0.103 vs 0.100).
- Probabilities: the raw model is worse than the market (Brier skill −2.6% spread, −2.7% total, −3.5% moneyline). Its spread-cover calibration slope is 0.06: its confident ATS opinions have almost no resolution. The market-anchored posterior EDGE actually uses ties the market (Brier skill −0.02%), as it should when c ≈ 0.
- Point accuracy: margin RMSE 12.94 (model) vs 12.69 (closing line); ATS 50.6% vs 52.4% break-even.
- On this slate, the largest model contribution to EV is +3.4% (spread) and +4.4% (moneyline), against a −4.3% to −5.1% price cost. Even at a perfect single-book price, the model could not carry a bet past 1% EV.

## RC3: Information lag makes the largest disagreements the least trustworthy (contributing)

- Across the 32 games, model Δ is anti-correlated with the line's move since open: r = −0.46, p = 0.008. Every spread candidate with Δ ≥ 4 sits on the side the market moved away from by 4–9 points (e.g. NE@NYJ moved 9 after a QB injury).
- The model sees injuries only through listed starters, so the largest Δs are mostly news the market has already priced. 26 candidates carry `MARKET_MOVED_AGAINST` and 30 `QB_STATUS_UNCERTAIN`.

## RC4: Half the universe is scanned before its inputs exist (contributing, by design)

- Week-16 candidates (96 of 192) fail G2 because starters are not listed yet. That is correct: their primary reason is `DATA_STARTER_UNCONFIRMED`. It also means half of every reported funnel is structurally unqualifiable.
- For the bettable week 15, the primary reasons are `NEGATIVE_EV` 90 and `PRICE_INTERNALLY_INCONSISTENT` 6.

## RC5: G3 is not an independence check, and filters the wrong way (not binding today)

- The two families correlate 0.83 in predictions and 0.49 (spread) / 0.80 (total) in deviations from the market. Agreement rates (68% / 77%) are roughly what that correlation alone implies, so "both families agree" is mostly one signal counted twice.
- Agreement does not select informative cases. Combined-model c is +0.05 [−0.10, +0.21] when the families agree and +0.51 [+0.07, +0.98] when they disagree. The pattern holds in both halves of the sample (2018–21: 0.07 vs 0.40; 2022–26: 0.05 vs 0.62). ATS of the combined model when they agree is 49.9% (n = 1,611).
- In a joint regression, the points family carries **negative** incremental information (−0.14 [−0.29, −0.00]) and the EPA family positive (+0.21 [+0.07, +0.35]). This is consistent with the market over-weighting the scoreboard, but it was found by examining many slices. It is pre-registered as **H5** and must be confirmed prospectively before it changes anything.
- G3 does not bind today, because no candidate passes G1/G4/G5. If those pass in future, G3 would reject the wrong candidates. See backlog item P1-2.

## RC6: The model compresses spreads (contributing to noise in Δ)

- Model margin regressed on the closing line has slope 0.855 (se 0.009), while outcomes on the line have slope 1.039. Δ correlates −0.31 with the line. Part of every disagreement is a scale bias, which systematically favours underdogs on big spreads: the model backed underdogs in 1,510 of 2,376 non-push games.
- Removing the line-explained part (walk-forward) raises c from 0.084 to 0.150 on the same games. Both intervals still include 0. Pre-registered as **H6**.

## Ruled out as causes

| Candidate cause | Finding |
|---|---|
| Calculation bugs | 14 defects fixed (`01_pipeline_audit.md`). None changes any verdict on this slate. A4 leaned permissive |
| Thresholds too strict | Market-only EV is negative for every candidate. Any MIN_EV ≥ 0 would still reject all 192. Lowering standards would only admit bets that are negative-EV under the model's own posterior |
| Push modelling | Signed, pooled and pmf push estimators are indistinguishable out of sample. The EV impact is < 0.1% |
| De-vig method | 0.1 pp effect on spreads and totals. For moneylines it averages 2.4 pp, up to 15 pp on longshots, and it is the reason heavy ML favourites (GB −870, SEA −650) look closest under power de-vigging (−1.3%); multiplicative gives −4.3%. **It inflates near-misses and does not hide qualifiers** (backlog P1-1) |
| Stale data | pbp is current through week 14, scores reconcile, and quotes were fetched within minutes of the scan |

## What would have to be true for a qualified opportunity to appear (standards unchanged)

1. **A genuine price dislocation between independent operators**, i.e. one operator's price beating the multi-operator no-vig consensus at the same line, or a better line through a key number at a standard price, while that quote is fresh, consistent and not an outlier artefact. This needs RC1 fixed (the Odds API key). How often it happens is **unmeasured**; the new line-history store will measure it within 2–3 weeks of multi-operator data.
2. **Or a model whose information slope has a lower confidence bound above zero.** H5 (EPA side when families split), H6 (de-compressed Δ) and an injury-aware model (RC3) are the candidates. Each must be confirmed prospectively from the ledger, not on the data that suggested it.
