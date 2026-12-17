# 08 — Operator ownership and pricing independence (v1.2)

Verified 2026-12-17 from public reporting. The registry is in `edge/odds.py::REGISTRY`.

## Rule used by gate G1

Two sportsbooks count as **one** independent source if they share **either** the ultimate owner **or** the odds supplier.

A book whose owner and pricing source are not both confirmed (`checked=False`) **never** counts toward `MIN_INDEPENDENT_OPERATORS = 2`. It is still recorded and still shown, and its quotes still enter the consensus price. It just cannot help a candidate pass G1. This makes G1 stricter, never looser.

Before v1.2, an unknown key could have been counted as a new independent book.

## Registry

| Feed key | Owner | Pricing / odds supplier | Independence group | Checked | Notes |
|---|---|---|---|---|---|
| draftkings | DraftKings Inc. | in-house | draftkings | yes | **ESPN's official sportsbook and odds provider since 2025-12-01.** ESPN odds = DraftKings odds. |
| fanduel | Flutter Entertainment | in-house | flutter | yes | |
| betfair_ex_eu / _uk | Flutter Entertainment | exchange (customer-set prices) | **flutter** | yes | Prices are peer-to-peer, but the owner is the same as FanDuel's, so it is grouped with FanDuel under the conservative rule. It is still used as a sharp anchor for fair price. |
| betmgm | BetMGM LLC (50/50 MGM Resorts / Entain) | Entain platform | betmgm_entain | yes | |
| williamhill_us, caesars | Caesars Entertainment | in-house (ex-William Hill) | caesars | yes | Two keys for one book. |
| thescorebet | PENN Entertainment | in-house (theScore) | penn | yes | PENN's US book, rebranded from ESPN BET on 2025-12-01. |
| **espnbet** | **unresolved** | unresolved | espnbet_unresolved | **no** | After 2025-12-01 the ESPN BET brand belongs to ESPN, whose odds partner is DraftKings. A feed still labelled `espnbet` could be either theScore Bet or DraftKings. It is never counted until compared against both. |
| fanatics | Fanatics Betting & Gaming | in-house (Amelco code plus licensed Banach/PointsBet technology) | fanatics | yes | Acquired PointsBet US in 2024. |
| betrivers | Rush Street Interactive | **Kambi** (core trading and risk; extended 2024) | kambi | yes | |
| betparx | Greenwood Gaming (Parx) | **Kambi** | kambi | yes | |
| ballybet | Bally's Corporation | **Kambi** (2023 long-term deal) | kambi | yes | |
| hardrockbet | Seminole Hard Rock Digital | **Kambi Odds Feed+** (pre-match and live, from Q4 2024) on an in-house platform | **kambi** | yes | It has its own platform but takes its odds from Kambi, so it is the same pricing source as BetRivers, betPARX and Bally Bet. |
| unibet_us | Kindred (FDJ) | Kambi | kambi | yes | **Inactive:** Kindred left North America in 2024. |
| betonlineag, lowvig, sportsbetting_ag | BetOnline group (Panama) | shared platform | betonline_group | yes | Offshore and unlicensed in US states. The LowVig link is reported, not documented in a registry filing, so it is grouped conservatively. |
| bovada, mybookieag, betus | unverified | unverified | own group | **no** | Offshore. Do not count. |
| pinnacle | Pinnacle | market maker | pinnacle | yes | Sharp anchor. |
| circasports | Circa | market maker | circa | yes | Sharp anchor. |
| *any other key* | — | — | key | **no** | Recorded, never counted. |

## What independence does and does not buy

1. **Ownership independence is not opinion independence.** US retail books largely move with the market makers and with one another. Two independent groups protect against **a single bad or stale feed**. They do not provide two independent estimates of the fair price, and the posterior does not treat them as such: the fair price is the median, or the sharp anchor when one exists.
2. **The Kambi cluster is large.** BetRivers, betPARX, Bally Bet and Hard Rock Bet are one source. A slate where only Kambi books, or only DraftKings and ESPN, quote a game cannot pass G1.
3. **Current live coverage is exactly one group.** ESPN supplies DraftKings odds only. The Odds API returns 401 (no key saved), and Action Network returns 403. G1 therefore fails for every candidate. That is correct behaviour, not a defect.

## Still unverified

- The exact Odds API key names (for example, whether `espnbet` still exists or `thescorebet` was added). The provider's bookmaker page is outside this environment's network allowlist. Once a key is saved, `GET /v4/sports/americanfootball_nfl/odds` returns the live key list. Any key not in the registry is recorded as unchecked automatically.
- BetRivers' 2025–26 platform status. The last public report (2024) is a Kambi extension.
- The owners of Bovada, MyBookie and BetUS.

## Sources

- ESPN–DraftKings partnership and ESPN BET → theScore Bet: [BNN Bloomberg, 2025-11-06](https://www.bnnbloomberg.ca/business/2025/11/06/espn-taps-draftkings-as-sports-betting-partner-after-ending-penn-deal/), [Sports Illustrated](https://www.si.com/media/espn-bet-shutting-down-enters-new-gambling-agreement-draftkings), [Casino.org](https://www.casino.org/news/penn-espn-announce-early-termination-of-partnership/)
- Kambi–RSI (BetRivers) extension: [SBC News, 2024-08-28](https://sbcnews.co.uk/sportsbook/2024/08/28/kambi-extends-rsi-deal/), [Gambling Insider](https://www.gamblinginsider.com/news/26573/kambi-extends-sportsbook-partnership-with-rsi), [Action Network](https://www.actionnetwork.com/general/rush-street-kambi-extend-partnership)
- Kambi–betPARX: [iGaming Business](https://igamingbusiness.com/company-news/kambi-group-and-betparx-extend-sportsbook-partnership). Kambi–Bally's: [Sports Betting Dime](https://www.sportsbettingdime.com/news/betting/ballys-kambi-agree-long-term-sportsbook-partnership/)
- Kambi Odds Feed+ for Hard Rock Digital: [Covers, 2024-10-14](https://www.covers.com/industry/kambi-strikes-deal-to-provide-odds-feed-to-hard-rock-digital-oct-14-2024), [SBC News](https://sbcnews.co.uk/sportsbook/2024/10/15/kambi-hard-rock-bet/)
- Kindred/Unibet exit from North America: [Covers](https://www.covers.com/industry/unibet-owner-kindred-exit-north-america-us-canada-november-2023), [SBC Americas](https://sbcamericas.com/2023/11/29/kindred-north-america-q2-2024/)
- Fanatics acquisition of PointsBet US: [Fanatics IR](https://investor.fanatics.com/news/news-details/2024/Fanatics-Betting-and-Gaming-Closes-its-Acquisition-of-the-US-Businesses-of-PointsBet/default.aspx), [Gambling Insider](https://www.gamblinginsider.com/?p=66043)
- BetMGM ownership and platform: [Entain](https://entaingroup.com/news-insights/insights/2021/betmgm-deep-dive), [BetMGM Q3 2026 update](https://www.morningstar.com/news/pr-newswire/20261013la70490/betmgm-q3-2026-business-update)
- BetOnline / SportsBetting.ag / LowVig: [Tennessee SWC, 2025](https://www.tn.gov/swac/about/tennessee-sports-wagering-council-newroom/2025/6/18/illegal-offshore-sportsbooks-lowvig--sportsbetting-ag-fined--50-000-each-by-the-swc.html), [Michigan Gaming Control Board letters](https://content.govdelivery.com/attachments/MIGCB/2025/04/28/file_attachments/3243042/2025.04.28-PR-CDLetters-SportsBetting_and_BetOnline.pdf), [Gambling911](https://gambling911.com/node/18217)
