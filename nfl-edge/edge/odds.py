"""Price ingestion -> normalized, timestamped quote table.

Every adapter returns rows:
    source, book, fetched_utc, book_updated_utc, game_id, market (spread|total|moneyline),
    side (home|away|over|under), line (home handicap for spreads, i.e. nflverse
    spread_line convention; total for totals; None for ML), odds (American), verified

`verified` is True only for quotes pulled directly from a sportsbook/aggregator
API at run time (not from a cached third-party file).  Raw responses are saved
under $NFL_EDGE_DATA/odds_raw/ for audit.

STATUS: the nflverse snapshot and ESPN adapters are tested (2026-12-17).  The Action Network and
The Odds API adapters are written against their documented/observed JSON shapes
but could not be exercised from this sandbox (hosts not allowlisted when built).
Each fails closed: on any parse problem it returns no quotes rather than guesses.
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
COLS = ["source", "book", "fetched_utc", "book_updated_utc", "game_id", "market", "side", "line", "odds", "verified"]


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _get_json(url: str, tag: str):
    raw_dir = data.DATA_DIR / "odds_raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    out = subprocess.run(["curl", "-sSL", "--fail", "--max-time", "30", url], capture_output=True, check=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    (raw_dir / f"{tag}_{stamp}.json").write_bytes(out.stdout)
    return json.loads(out.stdout)


def _game_lookup(games: pd.DataFrame):
    up = games[games.result.isna()]
    return {(r.home_team, r.away_team): r.game_id for r in up.itertuples()}


# ------------------------------------------------------------------ nflverse snapshot
def from_nflverse_snapshot(games: pd.DataFrame) -> pd.DataFrame:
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
    return pd.DataFrame(rows, columns=COLS).dropna(subset=["odds"])


# ------------------------------------------------------------------ The Odds API (key required)
def from_the_odds_api(games: pd.DataFrame, api_key: str | None = None, regions="us,us2,eu") -> pd.DataFrame:
    api_key = api_key or os.environ.get("ODDS_API_KEY")
    if not api_key:
        print("[odds] the-odds-api skipped: set ODDS_API_KEY (the key goes in the query string)")
        return pd.DataFrame(columns=COLS)
    url = (f"https://api.the-odds-api.com/v4/sports/americanfootball_nfl/odds?regions={regions}"
           f"&markets=h2h,spreads,totals&oddsFormat=american&apiKey={api_key}")
    try:
        js = _get_json(url, "theoddsapi")
    except Exception as e:  # noqa: BLE001
        print(f"[odds] the-odds-api unavailable: {e}")
        return pd.DataFrame(columns=COLS)
    look, ts, rows = _game_lookup(games), _now(), []
    for ev in js:
        h, a = TEAM_NAMES.get(ev.get("home_team")), TEAM_NAMES.get(ev.get("away_team"))
        gid = look.get((h, a))
        if gid is None:
            continue
        for bk in ev.get("bookmakers", []):
            for m in bk.get("markets", []):
                for o in m.get("outcomes", []):
                    base = dict(source="the-odds-api", book=bk.get("key"), fetched_utc=ts,
                                book_updated_utc=m.get("last_update") or bk.get("last_update"), game_id=gid, verified=True)
                    team = TEAM_NAMES.get(o.get("name"))
                    if m["key"] == "h2h" and team:
                        rows.append(dict(base, market="moneyline", side="home" if team == h else "away", line=None, odds=o["price"]))
                    elif m["key"] == "spreads" and team and o.get("point") is not None:
                        side = "home" if team == h else "away"
                        home_line = -o["point"] if side == "home" else o["point"]  # nflverse: + = home favoured
                        rows.append(dict(base, market="spread", side=side, line=home_line, odds=o["price"]))
                    elif m["key"] == "totals" and o.get("point") is not None:
                        rows.append(dict(base, market="total", side=o["name"].lower(), line=o["point"], odds=o["price"]))
    return pd.DataFrame(rows, columns=COLS)


# ------------------------------------------------------------------ ESPN scoreboard (keyless; DraftKings feed)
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
            js = _get_json(f"https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?seasontype={seasontype}&week={wk}&dates={season}", f"espn_w{wk}")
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
    return pd.DataFrame(rows, columns=COLS + ["open_line", "open_odds"])


# ------------------------------------------------------------------ Action Network (keyless, multi-book)
def from_action_network(games: pd.DataFrame, date: str, book_ids="15,30,68,69,71,75,76,79,123,972") -> pd.DataFrame:
    """NOTE 2026-12-17: api.actionnetwork.com answered 403 (CloudFront 'Request blocked') to this
    client, i.e. the site refuses automated access; this adapter is kept but returns nothing then.
    date like '20261220'.  Field names follow the public web API as commonly observed;
    book ids are kept as ids because the response does not reliably name them."""
    try:
        js = _get_json(f"https://api.actionnetwork.com/web/v1/scoreboard/nfl?period=game&bookIds={book_ids}&date={date}", "actionnetwork")
    except Exception as e:  # noqa: BLE001
        print(f"[odds] Action Network unavailable: {e}")
        return pd.DataFrame(columns=COLS)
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
    return pd.DataFrame(rows, columns=COLS)


def validate_quotes(q: pd.DataFrame, max_age_minutes: int = 30) -> pd.DataFrame:
    """Drop impossible quotes and stale ones; keep audit columns."""
    if q.empty:
        return q
    q = q.copy()
    q["odds"] = pd.to_numeric(q.odds, errors="coerce")
    q = q[q.odds.notna() & ((q.odds >= 100) | (q.odds <= -100))]
    ts = pd.to_datetime(q.fetched_utc, utc=True)
    fresh = (pd.Timestamp.now(tz="UTC") - ts).dt.total_seconds() <= max_age_minutes * 60
    q.loc[~fresh, "verified"] = False
    return q
