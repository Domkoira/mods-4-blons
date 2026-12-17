"""Odds adapters: parsing, line conventions, failure handling (never fabricate)."""
import pandas as pd
import pytest

from edge import odds

GAMES = pd.DataFrame([dict(game_id="2026_15_SF_LAC", home_team="LAC", away_team="SF", result=float("nan"),
                           spread_line=-10.0, home_spread_odds=-112, away_spread_odds=-107, total_line=47.5,
                           over_odds=-110, under_odds=-110, home_moneyline=436, away_moneyline=-582)])


def espn_payload():
    side = lambda line, o, ol=None, oo=None: dict(close=dict(line=line, odds=o), open=dict(line=ol, odds=oo))
    return {"events": [{"id": "1", "competitions": [{
        "competitors": [{"homeAway": "home", "team": {"abbreviation": "LAC"}},
                        {"homeAway": "away", "team": {"abbreviation": "SF"}}],
        "odds": [{"provider": {"name": "DraftKings"},
                  "pointSpread": {"home": side("+10", "-112", "-2.5", "-110"), "away": side("-10", "-107", "+2.5", "-110")},
                  "total": {"over": side("o47.5", "-110", "o45.5", "-110"), "under": side("u47.5", "-110", "u45.5", "-110")},
                  "moneyline": {"home": side(None, "+436", None, "-130"), "away": side(None, "-582", None, "+110")}}]}]}]}


def test_espn_parse_and_convention(monkeypatch):
    monkeypatch.setattr(odds, "_get_json", lambda url, tag, headers=None: (espn_payload(), {}))
    q = odds.from_espn(GAMES, 2026, [15])
    assert len(q) == 6 and q.verified.all() and set(q.operator) == {"draftkings"}
    sp = q[q.market == "spread"].set_index("side")
    # ESPN gives the team's own handicap (LAC +10); nflverse convention is home-margin handicap (-10)
    assert sp.loc["home", "line"] == -10 and sp.loc["away", "line"] == -10
    assert sp.loc["home", "open_line"] == 2.5 and sp.loc["away", "open_line"] == 2.5
    tt = q[q.market == "total"].set_index("side")
    assert tt.loc["over", "line"] == 47.5 and tt.loc["under", "odds"] == -110
    ml = q[q.market == "moneyline"].set_index("side")
    assert ml.loc["home", "odds"] == 436 and ml.loc["away", "odds"] == -582
    assert q.book_updated_utc.isna().all()   # ESPN publishes no operator timestamp: none invented


def test_espn_missing_price_is_skipped_not_filled(monkeypatch):
    p = espn_payload()
    p["events"][0]["competitions"][0]["odds"][0]["pointSpread"]["away"]["close"]["odds"] = None
    monkeypatch.setattr(odds, "_get_json", lambda url, tag, headers=None: (p, {}))
    q = odds.from_espn(GAMES, 2026, [15])
    sp = q[q.market == "spread"]
    assert list(sp.side) == ["home"]


def test_espn_failure_returns_empty(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("HTTP 503")
    monkeypatch.setattr(odds, "_get_json", boom)
    q = odds.from_espn(GAMES, 2026, [15])
    assert q.empty and list(q.columns) == odds.COLS


def oddsapi_payload():
    oc = lambda name, price, point=None: dict(name=name, price=price, **({} if point is None else {"point": point}))
    bk = lambda key, sp, tot, h2h: dict(key=key, last_update="2026-12-17T20:00:00Z", markets=[
        dict(key="spreads", last_update="2026-12-17T19:59:00Z", outcomes=[oc("Los Angeles Chargers", sp[0], 10.0), oc("San Francisco 49ers", sp[1], -10.0)]),
        dict(key="totals", outcomes=[oc("Over", tot[0], 47.5), oc("Under", tot[1], 47.5)]),
        dict(key="h2h", outcomes=[oc("Los Angeles Chargers", h2h[0]), oc("San Francisco 49ers", h2h[1])])])
    return [dict(home_team="Los Angeles Chargers", away_team="San Francisco 49ers",
                 bookmakers=[bk("fanduel", (-110, -110), (-108, -112), (420, -560)),
                             bk("williamhill_us", (-105, -115), (-110, -110), (425, -575)),
                             bk("pinnacle", (-104, -106), (-103, -107), (440, -530))])]


def test_odds_api_parse(monkeypatch):
    seen = {}

    def fake(url, tag, headers=None):
        seen["headers"] = headers
        return oddsapi_payload(), {"x-requests-remaining": "499", "x-requests-used": "1"}
    monkeypatch.setattr(odds, "_get_json", fake)
    monkeypatch.delenv("ODDS_API_KEY", raising=False)
    q, st = odds.from_the_odds_api(GAMES)
    assert st["ok"] and st["requests_remaining"] == "499" and st["quotes"] == len(q) == 18
    assert seen["headers"] == {"x-api-key": odds.ODDS_API_PLACEHOLDER}   # key only ever in a header
    assert set(q.op_group) == {"flutter", "caesars", "pinnacle"}
    sp = q[(q.market == "spread") & (q.book == "fanduel")].set_index("side")
    assert sp.loc["home", "line"] == -10 and sp.loc["away", "line"] == -10
    assert sp.loc["home", "book_updated_utc"] == "2026-12-17T19:59:00Z"       # per-market timestamp kept
    tot = q[(q.market == "total") & (q.book == "fanduel")]
    assert tot.book_updated_utc.iloc[0] == "2026-12-17T20:00:00Z"            # falls back to bookmaker timestamp


def test_odds_api_failure_reports_status_and_no_quotes(monkeypatch):
    def unauthorized(*a, **k):
        raise RuntimeError('HTTP 401: b\'{"error_code":"INVALID_KEY"}\'')
    monkeypatch.setattr(odds, "_get_json", unauthorized)
    q, st = odds.from_the_odds_api(GAMES)
    assert q.empty and st["ok"] is False and "INVALID_KEY" in st["error"]


def test_nflverse_snapshot_is_unverified():
    q = odds.from_nflverse_snapshot(GAMES)
    assert len(q) == 6 and not q.verified.any()
    assert set(q.op_group) == {"unknown_snapshot"}
