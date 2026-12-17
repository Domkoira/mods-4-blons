"""Price ingestion -> normalized, timestamped, operator-attributed quote table.

Every adapter returns rows (COLS):
    source, book, operator, op_group, fetched_utc, book_updated_utc, game_id, market
    (spread|total|moneyline), side (home|away|over|under), line (spread: nflverse
    home-margin convention, + = home favoured; total: points; ML: None), odds
    (American), verified, open_line, open_odds

Hard rules
  * Never fabricate or impute a price.  A market side that is not quoted is absent.
  * `verified` is True only for quotes pulled from an operator/aggregator API at run time.
  * Adapters fail closed (return no rows) and save raw responses for audit.

Source status (probed 2026-12-17 from this environment)
  * ESPN scoreboard/summary (site.api.espn.com): OK, keyless; one operator (DraftKings) with
    current + opening prices; summary also carries injuries and ESPN FPI projections.
  * The Odds API (api.the-odds-api.com): reachable; needs a key.  The key is accepted in the
    `x-api-key` HEADER (verified: dummy key -> INVALID_KEY), so it can be injected by the
    environment's proxy and never enter this code or the repo.  The only multi-operator feed.
  * DraftKings direct (sportsbook.draftkings.com): 403 Access Denied (bot protection).
  * Action Network (api.actionnetwork.com): 403 CloudFront 'Request blocked'.
"""
from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime, timezone

import pandas as pd

from . import data

TEAM_NAMES = {
    "Arizona Cardinals": "ARI", "Atlanta Falcons": "ATL", "Baltimore Ravens": "BAL", "Buffalo Bills": "BUF",
    "Carolina Panthers": "CAR", "Chicago Bears": "CHI", "Cincinnati Bengals": "CIN", "Cleveland Browns": "CLE",
    "Dallas Cowboys": "DAL", "Denver Broncos": "DEN", "Detroit Lions": "DET", "Green Bay Packers": "GB",
    "Houston Texans": "HOU", "Indianapolis Colts": "IND", "Jacksonville Jaguars": "JAX", "Kansas City Chiefs": "KC",
    "Las Vegas Raiders": "LV", "Los Angeles Chargers": "LAC", "Los Angeles Rams": "LA", "Miami Dolphins": "MIA",
    "Minnesota Vikings": "MIN", "New England Patriots": "NE", "New Orleans Saints": "NO", "New York Giants": "NYG",
    "New York Jets": "NYJ", "Philadelphia Eagles": "PHI", "Pittsburgh Steelers": "PIT", "San Francisco 49ers": "SF",
    "Seattle Seahawks": "SEA", "Tampa Bay Buccaneers": "TB", "Tennessee Titans": "TEN", "Washington Commanders": "WAS",
}
ESPN_ABBR_FIX = {"WSH": "WAS", "LAR": "LA"}

# ------------------------------------------------------------------ operator registry
# Verified 2026-12-17 from public reporting (sources in reports/diagnostics/08_operator_independence.md).
#   owner   = ultimate corporate owner;  pricing = who sets / supplies the odds.
#   group   = INDEPENDENCE GROUP.  Conservative rule: two books are one source if they share EITHER
#             the owner OR the pricing supplier (e.g. Hard Rock takes Kambi's odds feed -> kambi;
#             Betfair Exchange and FanDuel are both Flutter -> flutter).
#   checked = ownership AND pricing relationship confirmed from at least one public source.
#             Unchecked books never count toward MIN_INDEPENDENT_OPERATORS (posterior.consensus):
#             an unknown feed could be a duplicate of a book already counted.
#   active  = False for books known to have left the US market (kept so old data still maps).
# Ownership independence is necessary, not sufficient: US retail books largely follow the market
# makers, so even independent groups are strongly correlated.  The >=2-group rule protects against
# a single bad feed; it does not make two books two independent opinions.
REGISTRY = {
    "draftkings":     dict(operator="draftkings", owner="DraftKings Inc.", pricing="draftkings (in-house)", group="draftkings", sharp=False, checked=True, active=True, region="US regulated",
                           note="ESPN's official sportsbook and odds provider since 2025-12-01: ESPN-sourced odds ARE DraftKings odds."),
    "fanduel":        dict(operator="fanduel", owner="Flutter Entertainment", pricing="flutter (in-house)", group="flutter", sharp=False, checked=True, active=True, region="US regulated", note=""),
    "betfair_ex_eu":  dict(operator="betfair_exchange", owner="Flutter Entertainment", pricing="exchange (customer-set)", group="flutter", sharp=True, checked=True, active=True, region="non-US",
                           note="peer-to-peer prices, but same owner as FanDuel: counted with FanDuel under the conservative rule"),
    "betfair_ex_uk":  dict(operator="betfair_exchange", owner="Flutter Entertainment", pricing="exchange (customer-set)", group="flutter", sharp=True, checked=True, active=True, region="non-US", note="as betfair_ex_eu"),
    "betmgm":         dict(operator="betmgm", owner="BetMGM LLC (50/50 MGM Resorts / Entain)", pricing="entain platform", group="betmgm_entain", sharp=False, checked=True, active=True, region="US regulated", note=""),
    "williamhill_us": dict(operator="caesars", owner="Caesars Entertainment", pricing="caesars (ex-William Hill, in-house)", group="caesars", sharp=False, checked=True, active=True, region="US regulated", note="Odds API key for Caesars Sportsbook"),
    "caesars":        dict(operator="caesars", owner="Caesars Entertainment", pricing="caesars (in-house)", group="caesars", sharp=False, checked=True, active=True, region="US regulated", note=""),
    "thescorebet":    dict(operator="thescorebet", owner="PENN Entertainment", pricing="penn/theScore (in-house)", group="penn", sharp=False, checked=True, active=True, region="US regulated",
                           note="PENN's US sportsbook, rebranded from ESPN BET on 2025-12-01"),
    "espnbet":        dict(operator="espnbet", owner="UNRESOLVED (PENN until 2025-11-30; brand now ESPN's, whose odds partner is DraftKings)", pricing="unresolved", group="espnbet_unresolved",
                           sharp=False, checked=False, active=False, region="US regulated",
                           note="a feed still labelled espnbet after 2025-12-01 may be theScore Bet OR DraftKings odds shown by ESPN: never counted toward independence until compared against both"),
    "fanatics":       dict(operator="fanatics", owner="Fanatics Betting & Gaming", pricing="fanatics (in-house; Amelco code + licensed Banach/PointsBet tech)", group="fanatics", sharp=False, checked=True, active=True, region="US regulated", note="acquired PointsBet US 2024"),
    "betrivers":      dict(operator="betrivers", owner="Rush Street Interactive", pricing="kambi (core trading & risk; extended 2024)", group="kambi", sharp=False, checked=True, active=True, region="US regulated", note=""),
    "unibet_us":      dict(operator="unibet", owner="Kindred Group (FDJ)", pricing="kambi", group="kambi", sharp=False, checked=True, active=False, region="US regulated", note="Kindred exited North America in 2024"),
    "ballybet":       dict(operator="ballybet", owner="Bally's Corporation", pricing="kambi (2023 long-term deal)", group="kambi", sharp=False, checked=True, active=True, region="US regulated", note=""),
    "betparx":        dict(operator="betparx", owner="Greenwood Gaming (Parx)", pricing="kambi", group="kambi", sharp=False, checked=True, active=True, region="US regulated", note=""),
    "hardrockbet":    dict(operator="hardrock", owner="Seminole Hard Rock Digital", pricing="kambi Odds Feed+ (pre-match and live, from Q4 2024) on an in-house platform", group="kambi", sharp=False, checked=True, active=True, region="US regulated",
                           note="own platform but Kambi-supplied odds: same pricing source as BetRivers/betPARX/Bally Bet"),
    "betonlineag":    dict(operator="betonline", owner="BetOnline group (Panama)", pricing="betonline", group="betonline_group", sharp=False, checked=True, active=True, region="offshore (unlicensed in US states)", note=""),
    "lowvig":         dict(operator="lowvig", owner="BetOnline group (reported sister site; no registry filing found)", pricing="betonline platform (reported)", group="betonline_group", sharp=True, checked=True, active=True, region="offshore (unlicensed in US states)",
                           note="grouped with BetOnline conservatively"),
    "sportsbetting_ag": dict(operator="sportsbetting_ag", owner="BetOnline group (sister site)", pricing="betonline platform", group="betonline_group", sharp=False, checked=True, active=True, region="offshore (unlicensed in US states)", note=""),
    "bovada":         dict(operator="bovada", owner="unverified", pricing="unverified", group="bovada", sharp=False, checked=False, active=True, region="offshore (unlicensed in US states)", note=""),
    "mybookieag":     dict(operator="mybookie", owner="unverified", pricing="unverified", group="mybookie", sharp=False, checked=False, active=True, region="offshore (unlicensed in US states)", note=""),
    "betus":          dict(operator="betus", owner="unverified", pricing="unverified", group="betus", sharp=False, checked=False, active=True, region="offshore (unlicensed in US states)", note=""),
    "pinnacle":       dict(operator="pinnacle", owner="Pinnacle", pricing="pinnacle (market maker)", group="pinnacle", sharp=True, checked=True, active=True, region="non-US", note=""),
    "circasports":    dict(operator="circa", owner="Circa Resort & Casino", pricing="circa (market maker)", group="circa", sharp=True, checked=True, active=True, region="US regulated (NV and others)", note=""),
}
OPERATORS = {k: (v["operator"], v["group"], v["sharp"], v["checked"]) for k, v in REGISTRY.items()}
SHARP_OPERATORS = {v[0] for v in OPERATORS.values() if v[2]}


def operator_of(source: str, book: str) -> dict:
    key = str(book).strip().lower().replace(" ", "")
    if str(source).startswith("nflverse"):
        return dict(operator="nflverse_snapshot", op_group="unknown_snapshot", sharp=False, checked=False)
    if key in OPERATORS:
        op, grp, sharp, chk = OPERATORS[key]
        return dict(operator=op, op_group=grp, sharp=sharp, checked=chk)
    return dict(operator=key, op_group=key, sharp=False, checked=False)


COLS = ["source", "book", "operator", "op_group", "fetched_utc", "book_updated_utc", "game_id", "market",
        "side", "line", "odds", "verified", "open_line", "open_odds"]


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _frame(rows):
    df = pd.DataFrame(rows)
    if df.empty:
        return pd.DataFrame(columns=COLS)
    ops = [operator_of(s, b) for s, b in zip(df.source, df.book)]
    df["operator"] = [o["operator"] for o in ops]
    df["op_group"] = [o["op_group"] for o in ops]
    for c in COLS:
        if c not in df:
            df[c] = None
    return df[COLS]


def _get_json(url: str, tag: str, headers: dict | None = None):
    """GET -> (json, response_headers).  Raw body saved for audit (never contains keys:
    keys travel only in headers injected by the network proxy)."""
    raw_dir = data.DATA_DIR / "odds_raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    hdr_file = raw_dir / f"{tag}_{stamp}.hdr"
    cmd = ["curl", "-sSL", "--compressed", "--max-time", "30", "-D", str(hdr_file), "-w", "%{http_code}"]
    for k, v in (headers or {}).items():
        cmd += ["-H", f"{k}: {v}"]
    out = subprocess.run(cmd + [url], capture_output=True, check=True)
    body, code = out.stdout[:-3], out.stdout[-3:].decode()
    (raw_dir / f"{tag}_{stamp}.json").write_bytes(body)
    hdrs = {}
    for line in hdr_file.read_text(errors="ignore").splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            hdrs[k.strip().lower()] = v.strip()
    if not code.startswith("2"):
        raise RuntimeError(f"HTTP {code}: {body[:200]!r}")
    return json.loads(body), hdrs


def _game_lookup(games: pd.DataFrame):
    up = games[games.result.isna()]
    return {(r.home_team, r.away_team): r.game_id for r in up.itertuples()}


# ------------------------------------------------------------------ nflverse snapshot
def from_nflverse_snapshot(games: pd.DataFrame) -> pd.DataFrame:
    """Unverified: no operator or timestamp is published with these prices."""
    rows, ts = [], _now()
    for r in games[games.result.isna() & games.spread_line.notna()].itertuples():
        base = dict(source="nflverse/nfldata games.csv", book="snapshot(unknown book)", fetched_utc=ts,
                    book_updated_utc=None, game_id=r.game_id, verified=False)
        rows += [dict(base, market="spread", side="home", line=r.spread_line, odds=r.home_spread_odds),
                 dict(base, market="spread", side="away", line=r.spread_line, odds=r.away_spread_odds),
                 dict(base, market="total", side="over", line=r.total_line, odds=r.over_odds),
                 dict(base, market="total", side="under", line=r.total_line, odds=r.under_odds),
                 dict(base, market="moneyline", side="home", line=None, odds=r.home_moneyline),
                 dict(base, market="moneyline", side="away", line=None, odds=r.away_moneyline)]
    return _frame(rows).dropna(subset=["odds"])


# ------------------------------------------------------------------ The Odds API (multi-operator)
ODDS_API_PLACEHOLDER = "proxy-injected"  # the environment's proxy replaces this header value


def from_the_odds_api(games: pd.DataFrame, regions="us,us2,eu", markets="h2h,spreads,totals") -> tuple[pd.DataFrame, dict]:
    """Returns (quotes, status).  The key is sent in the x-api-key header: from the
    ODDS_API_KEY env var if set, else a placeholder the network proxy replaces with the
    environment's saved secret.  Per-market `last_update` is kept as book_updated_utc."""
    key = os.environ.get("ODDS_API_KEY", ODDS_API_PLACEHOLDER)
    url = (f"https://api.the-odds-api.com/v4/sports/americanfootball_nfl/odds?regions={regions}"
           f"&markets={markets}&oddsFormat=american&dateFormat=iso")
    status = dict(source="the-odds-api", ok=False)
    try:
        js, hdrs = _get_json(url, "theoddsapi", headers={"x-api-key": key})
        status.update(ok=True, requests_remaining=hdrs.get("x-requests-remaining"),
                      requests_used=hdrs.get("x-requests-used"), events=len(js))
    except Exception as e:  # noqa: BLE001
        status["error"] = str(e)[:300]
        print(f"[odds] the-odds-api unavailable: {status['error']}")
        return _frame([]), status
    look, ts, rows = _game_lookup(games), _now(), []
    for ev in js:
        h, a = TEAM_NAMES.get(ev.get("home_team")), TEAM_NAMES.get(ev.get("away_team"))
        gid = look.get((h, a))
        if gid is None:
            continue
        for bk in ev.get("bookmakers", []):
            for m in bk.get("markets", []):
                upd = m.get("last_update") or bk.get("last_update")
                base = dict(source="the-odds-api", book=bk.get("key"), fetched_utc=ts, book_updated_utc=upd,
                            game_id=gid, verified=True)
                for o in m.get("outcomes", []):
                    team = TEAM_NAMES.get(o.get("name"))
                    if m["key"] == "h2h" and team:
                        rows.append(dict(base, market="moneyline", side="home" if team == h else "away", line=None, odds=o["price"]))
                    elif m["key"] == "spreads" and team and o.get("point") is not None:
                        side = "home" if team == h else "away"
                        home_line = -o["point"] if side == "home" else o["point"]  # -> nflverse convention
                        rows.append(dict(base, market="spread", side=side, line=home_line, odds=o["price"]))
                    elif m["key"] == "totals" and o.get("point") is not None and o.get("name") in ("Over", "Under"):
                        rows.append(dict(base, market="total", side=o["name"].lower(), line=o["point"], odds=o["price"]))
    q = _frame(rows)
    status["quotes"] = len(q)
    status["operators"] = sorted(q.operator.unique().tolist()) if len(q) else []
    return q, status


def _num(x):
    if x is None:
        return None
    x = str(x).strip().lstrip("ou").replace("EVEN", "+100")
    try:
        return float(x)
    except ValueError:
        return None


def from_espn(games: pd.DataFrame, season: int, weeks, seasontype: int = 2) -> pd.DataFrame:
    """Current ('close') and opening prices per provider from ESPN's scoreboard (tested 2026-12-17).
    Schema: competitions[0].odds[i].{provider.name, pointSpread|total|moneyline}.{home|away|over|under}.{close|open}.{line,odds}
    Spread lines are the team's own handicap (home '+10' = home +10)."""
    look, rows = _game_lookup(games), []
    for wk in weeks:
        try:
            js, _ = _get_json(f"https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?seasontype={seasontype}&week={wk}&dates={season}", f"espn_w{wk}")
        except Exception as e:  # noqa: BLE001
            print(f"[odds] ESPN week {wk} unavailable: {e}")
            continue
        ts = _now()
        for ev in js.get("events", []):
            try:
                comp = ev["competitions"][0]
                teams = {c["homeAway"]: ESPN_ABBR_FIX.get(c["team"]["abbreviation"], c["team"]["abbreviation"]) for c in comp["competitors"]}
                gid = look.get((teams["home"], teams["away"]))
                if gid is None:
                    continue
                for od in comp.get("odds", []):
                    book = od.get("provider", {}).get("name", "espn-provider")
                    base = dict(source="espn", book=book, fetched_utc=ts, book_updated_utc=None, game_id=gid, verified=True)
                    ps, tt, ml = od.get("pointSpread", {}), od.get("total", {}), od.get("moneyline", {})
                    for side in ("home", "away"):
                        cl, op = ps.get(side, {}).get("close", {}), ps.get(side, {}).get("open", {})
                        own, o = _num(cl.get("line")), _num(cl.get("odds"))
                        if own is not None and o is not None:
                            hl = -own if side == "home" else own          # -> nflverse home-margin convention
                            oo = _num(op.get("line"))
                            ol = None if oo is None else (-oo if side == "home" else oo)
                            rows.append(dict(base, market="spread", side=side, line=hl, odds=o, open_line=ol, open_odds=_num(op.get("odds"))))
                    for side in ("over", "under"):
                        cl, op = tt.get(side, {}).get("close", {}), tt.get(side, {}).get("open", {})
                        ln, o = _num(cl.get("line")), _num(cl.get("odds"))
                        if ln is not None and o is not None:
                            rows.append(dict(base, market="total", side=side, line=ln, odds=o, open_line=_num(op.get("line")), open_odds=_num(op.get("odds"))))
                    for side in ("home", "away"):
                        cl, op = ml.get(side, {}).get("close", {}), ml.get(side, {}).get("open", {})
                        o = _num(cl.get("odds"))
                        if o is not None:
                            rows.append(dict(base, market="moneyline", side=side, line=None, odds=o, open_line=None, open_odds=_num(op.get("odds"))))
            except (KeyError, TypeError, ValueError) as e:
                print(f"[odds] ESPN parse skip: {e}")
    return _frame(rows)


# ------------------------------------------------------------------ Action Network (keyless, multi-book)
# ------------------------------------------------------------------ Action Network (keyless, multi-book)
def from_action_network(games: pd.DataFrame, date: str, book_ids="15,30,68,69,71,75,76,79,123,972") -> pd.DataFrame:
    """NOTE 2026-12-17: api.actionnetwork.com answered 403 (CloudFront 'Request blocked') to this
    client, i.e. the site refuses automated access; this adapter is kept but returns nothing then.
    date like '20261220'.  Field names follow the public web API as commonly observed;
    book ids are kept as ids because the response does not reliably name them."""
    try:
        js, _ = _get_json(f"https://api.actionnetwork.com/web/v1/scoreboard/nfl?period=game&bookIds={book_ids}&date={date}", "actionnetwork")
    except Exception as e:  # noqa: BLE001
        print(f"[odds] Action Network unavailable: {e}")
        return _frame([])
    look, ts, rows = _game_lookup(games), _now(), []
    for g in js.get("games", []):
        try:
            tm = {t["id"]: t.get("abbr") for t in g["teams"]}
            h, a = tm[g["home_team_id"]], tm[g["away_team_id"]]
            h, a = ESPN_ABBR_FIX.get(h, h), ESPN_ABBR_FIX.get(a, a)
            gid = look.get((h, a))
            if gid is None:
                continue
            for o in g.get("odds", []):
                base = dict(source="actionnetwork", book=f"an:{o.get('book_id')}", fetched_utc=ts,
                            book_updated_utc=o.get("inserted"), game_id=gid, verified=True)
                if o.get("spread_home") is not None and o.get("spread_home_line") and o.get("spread_away_line"):
                    hl = -float(o["spread_home"])
                    rows += [dict(base, market="spread", side="home", line=hl, odds=o["spread_home_line"]),
                             dict(base, market="spread", side="away", line=hl, odds=o["spread_away_line"])]
                if o.get("total") is not None and o.get("over") and o.get("under"):
                    rows += [dict(base, market="total", side="over", line=float(o["total"]), odds=o["over"]),
                             dict(base, market="total", side="under", line=float(o["total"]), odds=o["under"])]
                if o.get("ml_home") and o.get("ml_away"):
                    rows += [dict(base, market="moneyline", side="home", line=None, odds=o["ml_home"]),
                             dict(base, market="moneyline", side="away", line=None, odds=o["ml_away"])]
        except (KeyError, TypeError, ValueError) as e:
            print(f"[odds] Action Network parse skip: {e}")
    return _frame(rows)




# ------------------------------------------------------------------ ESPN game context (injuries, FPI)
def espn_context(season: int, weeks, seasontype: int = 2) -> pd.DataFrame:
    """Per game: ESPN FPI home win projection (an externally built, market-free model, logged
    as a SHADOW opinion for prospective validation, never used in gates until validated) and
    timestamped injury statuses for QBs."""
    rows = []
    for wk in weeks:
        try:
            sb, _ = _get_json(f"https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?seasontype={seasontype}&week={wk}&dates={season}", f"espn_w{wk}_ctx")
        except Exception as e:  # noqa: BLE001
            print(f"[odds] ESPN context week {wk} unavailable: {e}")
            continue
        for ev in sb.get("events", []):
            try:
                comp = ev["competitions"][0]
                teams = {c["homeAway"]: ESPN_ABBR_FIX.get(c["team"]["abbreviation"], c["team"]["abbreviation"]) for c in comp["competitors"]}
                summ, _ = _get_json(f"https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary?event={ev['id']}", f"espn_sum_{ev['id']}")
                pred = summ.get("predictor", {})
                fpi_home = pred.get("homeTeam", {}).get("gameProjection")
                qbs = []
                for t in summ.get("injuries", []):
                    ab = ESPN_ABBR_FIX.get(t.get("team", {}).get("abbreviation"), t.get("team", {}).get("abbreviation"))
                    for i in t.get("injuries", []):
                        ath = i.get("athlete", {})
                        if ath.get("position", {}).get("abbreviation") == "QB":
                            qbs.append(dict(team=ab, name=ath.get("displayName"), status=i.get("status"), updated=i.get("date")))
                rows.append(dict(home_team=teams["home"], away_team=teams["away"], espn_event=ev["id"],
                                 fpi_home_win=None if fpi_home is None else float(fpi_home) / 100.0,
                                 qb_injuries=qbs, fetched_utc=_now()))
            except Exception as e:  # noqa: BLE001
                print(f"[odds] ESPN context parse skip: {e}")
    return pd.DataFrame(rows)


def validate_quotes(q: pd.DataFrame, max_age_minutes: int = 30) -> pd.DataFrame:
    """Back-compat wrapper; see quality.annotate for the full checks."""
    from .quality import annotate
    return annotate(q, max_age_minutes=max_age_minutes)
