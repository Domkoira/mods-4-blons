# 4. Odds integration improvements

## Source status (probed 2026-12-17 from this environment)

| Source | Status | Operators | Timestamps | Use |
|---|---|---|---|---|
| ESPN scoreboard / summary API | **Working** | DraftKings only | Fetch time only; no operator update time | Verified live prices, opening lines, QB injuries, FPI (shadow) |
| The Odds API v4 | **Blocked: no key** (401 `INVALID_KEY`). Header `x-api-key` is accepted; `apiKey:` header and `Authorization: Bearer` are not | Dozens of US/EU operators incl. Pinnacle, Betfair Exchange, Circa, LowVig | Per bookmaker and per market `last_update` | Multi-operator consensus, sharp anchor, lag and skew checks |
| DraftKings direct | 403 (Akamai) | — | — | Not usable |
| Action Network | 403 (CloudFront "Request blocked") | — | — | Refuses automated clients; adapter returns nothing |
| nflverse `games.csv` | Working | Unknown | None | Historical closing lines for validation; **never** a verified current price |

## What was built

1. **Operator registry and independence groups** (`odds.OPERATORS`). Each feed key maps to an operator, an independence group, a sharp flag and a "checked" flag. Caesars and William Hill US are one group; BetRivers, Unibet and betPARX are grouped as one platform (marked unchecked); BetOnline and LowVig are one group. Unknown books are their own unchecked group.
2. **Consensus that respects independence** (`posterior.consensus`). One vote per operator (latest snapshot). Both sides must come from the same snapshot, and a missing side is never imputed. Modal line; stale quotes excluded; verified-only when live quotes exist. A sharp operator anchors the fair price when present, otherwise the median across operators. Every candidate records `n_independent_operators`, operators, groups and the dispersion of their fair prices.
3. **Quote quality layer** (`quality.annotate`). It never changes a price. It drops impossible prices (and counts them), then records:
   - fetch age (stale > 30 min) and lag behind the freshest operator (> 10 min);
   - side skew (> 2 min between the two sides of one operator's market);
   - robust outlier z of the operator's no-vig price against the others (logit space, MAD; flagged above 3.5 but not stale by itself);
   - frozen lines (≥ 3 identical snapshots while consensus moved ≥ 2 pp).

   A stale quote is set `verified = False`, so it can never satisfy G1.
4. **Timestamped snapshots and historical line tracking** (`lines.py`). Every live quote is appended to `ledger/lines/lines_<season>.jsonl`, hash-chained like the prediction ledger. `movement()` gives first-seen vs latest vs feed-reported open per operator; `closing()` gives our own last pre-kickoff price per operator. The first 192 quotes were recorded with the v1.1 scan.
5. **Own-close CLV.** Grading now attaches our own recorded closing price per operator (`own_closing`) next to the nflverse close, whose timing is unknown.
6. **Source status in every scan.** Which feeds answered, how many quotes and which operators each delivered, and the error for those that failed are written into the scan meta and the report header. The Odds API quota headers (`x-requests-remaining`, `x-requests-used`) are kept.
7. **Credential handling.** The key travels only in the `x-api-key` header and is never placed in a URL. Raw response bodies saved for audit therefore never contain it. In this environment the network proxy injects it, so the code sends a placeholder.

## Never fabricate missing prices

These are enforced by tests:

- A side with no price contributes nothing.
- A game-market without both sides from one operator snapshot has no consensus.
- A failed feed yields an empty frame plus an error status.
- A missing operator timestamp is stored as null and reported, never invented.

## Credential status, and what you need to do

A personal cloud environment **"mods-4-blons"** was created for this repository with the same five allowed hosts and a setup script that installs the Python dependencies. This session now runs on it. Saving the key from this session was refused by the platform, so it has to be added by hand:

1. Open the cloud environment menu in the session title bar → **mods-4-blons** → **Edit**.
2. Under **Network secrets**, add host `api.the-odds-api.com`, header `x-api-key`, no prefix, value = your key.
3. Start a new session on that environment and run `python -m edge.scan --live --context --log`. The report header will show the operators delivered.

Avoid the fallback of an `ODDS_API_KEY` environment variable if possible: environment variables are stored in plain text.

## Recommended cadence once multi-operator data flows

| When | Why |
|---|---|
| Opening (Sun/Mon for next week) | Logs first-scan predictions (H3 early-line CLV); never a qualification window, since starters aren't confirmed |
| T−48 h | Injury reports; line movement |
| T−90 min (after inactives) | Starters confirmed → G2 can pass; the qualification scan |
| T−15 min | Last pre-kickoff record = scan of record and our closing line |

Each call's quota cost scales with the number of markets and regions requested. The default is 3 markets × `us,us2,eu`. Monitor `x-requests-remaining` in the scan meta and trim regions if needed; `eu` carries Pinnacle and Betfair, the sharp anchors.
