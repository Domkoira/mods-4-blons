"""Grade logged predictions and evaluate performance — append-only.

Result records reference the prediction by hash; predictions are never edited.

Metrics (computed only from the ledger, i.e. strictly out-of-sample):
  * ROI / units for RECOMMENDED bets (and shadow ROI for every candidate)
  * CLV: EV of the logged bet re-priced at the closing de-vigged probability
    (adjusted for line differences via the key-number pmf).  CLV converges ~10x
    faster than ROI and is the primary early indicator of real skill.
  * "Model-lean CLV": CLV of the side the RAW model preferred on every game-market,
    whether or not it was bet — tests whether the model's opinions move with the market.
  * Brier / log loss of raw model, posterior and consensus probabilities
  * Calibration tables; breakdowns by market and price band
  * Drift: weekly series of model-vs-market Brier difference and lean-CLV
  * Prospective tracking of pre-registered hypotheses
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import data, ledger, market as mk, settlement, lines
from .model import build_dists
from .posterior import PushTables, spread_posterior, total_posterior

ROOT = Path(__file__).resolve().parent.parent


def _hours_late(rec, g):
    """Hours between the kickoff logged with the prediction and the kickoff the game was played at."""
    try:
        played = (pd.Timestamp(f"{pd.Timestamp(g.gameday).strftime('%Y-%m-%d')} {g.gametime}")
                  .tz_localize("America/New_York").tz_convert("UTC"))
        return float((played - pd.Timestamp(rec["kickoff_utc"])).total_seconds() / 3600)
    except Exception:  # noqa: BLE001
        return 0.0


def _outcome(rec, g, rules=settlement.DEFAULT_RULES):
    if settlement.settle_game_status(_hours_late(rec, g), rules) == "void":
        return "void"
    return settlement.settle_record(rec, int(g.home_score), int(g.away_score), rules)


def _closing(rec, g, mdist, tdist, pushes):
    """Closing fair probability for the logged side AT THE LOGGED LINE, and CLV EV."""
    m, side = rec["market"], rec["side"]
    try:
        if m == "spread":
            fair_home = mk.devig_power(g.home_spread_odds, g.away_spread_odds)
            s = spread_posterior(mdist, pushes, g.spread_line, fair_home, rec["line"], 0.0, 0.0, 12.7)
            pw = s["home_win"] if side == "home" else s["away_win"]
            close_line, close_odds = g.spread_line, (g.home_spread_odds if side == "home" else g.away_spread_odds)
            ppush = s["p_push"]
        elif m == "total":
            fair_over = mk.devig_power(g.over_odds, g.under_odds)
            s = total_posterior(tdist, pushes, g.total_line, fair_over, rec["line"], 0.0, 0.0, 13.2)
            pw = s["over_win"] if side == "over" else s["under_win"]
            close_line, close_odds = g.total_line, (g.over_odds if side == "over" else g.under_odds)
            ppush = s["p_push"]
        else:
            f = mk.devig_power(g.home_moneyline, g.away_moneyline)
            ppush = pushes.ml_tie                              # two-way moneyline: a tie is refunded
            pw = (1 - ppush) * (f if side == "home" else 1 - f)
            close_line, close_odds = None, (g.home_moneyline if side == "home" else g.away_moneyline)
        clv = mk.ev_per_unit(pw, ppush, rec["odds"])
        return dict(closing_line=None if close_line is None else float(close_line), closing_odds=float(close_odds),
                    closing_fair_at_bet_line=float(pw), closing_push=float(ppush), clv_ev=float(clv))
    except Exception as e:  # noqa: BLE001
        return dict(closing_error=str(e))


def _own_closing(rec, cache):
    """Closing price for the logged operator/market/side from OUR line history (if recorded)."""
    season = rec.get("season")
    if season not in cache:
        try:
            cache[season] = lines.load(season)
        except Exception:  # noqa: BLE001
            cache[season] = pd.DataFrame()
    h = cache[season]
    if h.empty:
        return None
    c = lines.closing(h, rec["game_id"], rec["kickoff_utc"])
    c = c[(c.market == rec["market"]) & (c.side == rec["side"])]
    if c.empty:
        return None
    return c[["operator", "line", "odds", "fetched_utc"]].to_dict("records")


def grade(refresh=True):
    games = data.load_games(refresh=refresh)
    games_all = pd.read_csv(data.DATA_DIR / "games.csv")
    mdist, tdist = build_dists(games)
    pushes = PushTables(games_all, max_season=2025)
    gi = games.set_index("game_id")
    hist_cache = {}
    new = []
    for rec in ledger.open_predictions():
        if rec["game_id"] not in gi.index:
            continue
        g = gi.loc[rec["game_id"]]
        if pd.isna(g.result):
            continue
        out = _outcome(rec, g)
        pnl = settlement.pnl(out, rec["odds"])
        new.append(dict(record_type="result", ref_hash=rec["hash"], ref_seq=rec["seq"], game_id=rec["game_id"],
                        market=rec["market"], side=rec["side"], status_at_log=rec["status"], outcome=out,
                        settlement_rules=settlement.DEFAULT_RULES.version,
                        own_closing=_own_closing(rec, hist_cache),
                        pnl_units=pnl, home_score=int(g.home_score), away_score=int(g.away_score),
                        **_closing(rec, g, mdist, tdist, pushes)))
    if new:
        ledger.append(new)
    return len(new)


def _joined(which="last"):
    """which='last': scan of record (last pre-kickoff prediction); 'first': earliest scan (H3 / early CLV)."""
    recs = ledger.read()
    preds = pd.DataFrame([r for r in recs if r.get("record_type") == "prediction"])
    if not preds.empty:
        preds = preds[pd.to_datetime(preds.logged_utc) < pd.to_datetime(preds.kickoff_utc)]
        preds = preds.sort_values("seq").drop_duplicates(["game_id", "market", "side"], keep=which)
    res = pd.DataFrame([r for r in recs if r.get("record_type") == "result"])
    if preds.empty or res.empty:
        return preds, pd.DataFrame()
    j = preds.merge(res.drop(columns=["game_id", "market", "side", "seq", "prev_hash", "logged_utc"]),
                    left_on="hash", right_on="ref_hash", suffixes=("", "_res"))
    return preds, j


def _brier_block(d):
    d = d[d.outcome != "push"]
    if d.empty:
        return {}
    y = (d.outcome == "win").astype(float)
    nopush = lambda p: np.clip(p / (1 - d.p_push.clip(upper=0.5)), 1e-4, 1 - 1e-4)
    out = {}
    for name, p in [("model_raw", nopush(d.p_model_raw)), ("posterior", nopush(d.p_posterior_win)),
                    ("consensus", d.consensus_fair.clip(1e-4, 1 - 1e-4))]:
        out[name] = dict(brier=float(np.mean((p - y) ** 2)),
                         logloss=float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))))
    out["n"] = int(len(d))
    return out


def price_band(o):
    if o <= -300: return "<= -300"
    if o <= -150: return "-300..-151"
    if o < 100: return "-150..-101"
    if o <= 150: return "+100..+150"
    if o <= 300: return "+151..+300"
    return "> +300"


def evaluate():
    preds, j = _joined()
    rep = dict(n_predictions=int(len(preds)), n_graded=int(len(j)))
    if j.empty:
        return rep
    j["band"] = j.odds.apply(price_band)
    rec = j[j.status == "RECOMMENDED"]
    def roi(d):
        if d.empty:
            return dict(n=0)
        return dict(n=int(len(d)), units=float(d.pnl_units.sum()), roi=float(d.pnl_units.mean()),
                    roi_se=float(d.pnl_units.std(ddof=1) / np.sqrt(len(d))) if len(d) > 1 else None,
                    mean_clv=float(d.clv_ev.mean()), clv_t=float(d.clv_ev.mean() / (d.clv_ev.std(ddof=1) / np.sqrt(len(d)))) if len(d) > 2 else None)
    rep["recommended"] = roi(rec)
    rep["recommended_by_market"] = {m: roi(d) for m, d in rec.groupby("market")}
    rep["recommended_by_price_band"] = {b: roi(d) for b, d in rec.groupby("band")}
    rep["watchlist_shadow"] = roi(j[j.status == "WATCHLIST"])
    rep["all_candidates_shadow"] = {m: roi(d) for m, d in j.groupby("market")}
    # model-lean CLV: per game-market, the side the raw model liked more
    lean = j.sort_values("ev_model_raw", ascending=False).drop_duplicates(["game_id", "market"])
    rep["model_lean_clv"] = {m: roi(d) for m, d in lean.groupby("market")}
    rep["probability_scores"] = {m: _brier_block(d) for m, d in j.groupby("market")}
    # calibration of posterior (no-push)
    d = j[j.outcome != "push"].copy()
    d["p"] = d.p_posterior_win / (1 - d.p_push.clip(upper=0.5))
    d["bin"] = pd.cut(d.p, [0, .2, .35, .45, .5, .55, .65, .8, 1])
    rep["calibration_posterior"] = d.groupby("bin", observed=True).apply(
        lambda x: dict(n=int(len(x)), mean_p=float(x.p.mean()), freq=float((x.outcome == "win").mean()))).to_dict()
    # drift: weekly
    wk = []
    for (s, w), x in j.groupby(["season", "week"]):
        b = _brier_block(x)
        l = lean[(lean.season == s) & (lean.week == w)]
        wk.append(dict(season=s, week=w, n=b.get("n", 0),
                       brier_model_minus_consensus=(b["model_raw"]["brier"] - b["consensus"]["brier"]) if b else None,
                       lean_clv=float(l.clv_ev.mean()) if len(l) else None))
    rep["weekly_drift"] = wk
    _, early = _joined("first")
    if not early.empty:
        el = early.sort_values("ev_model_raw", ascending=False).drop_duplicates(["game_id", "market"])
        rep["H3_early_scan_model_lean_clv"] = {m: roi(x) for m, x in el.groupby("market")}
    # pre-registered hypotheses
    if "hypotheses" in j:
        hyp = {}
        for h in {t for ts in j.hypotheses.dropna() for t in ts}:
            x = j[j.hypotheses.apply(lambda ts: isinstance(ts, list) and h in ts)]
            hyp[h] = roi(x) | dict(cover_rate=float((x.outcome == "win").sum() / max(1, (x.outcome != "push").sum())))
        rep["hypotheses_prospective"] = hyp
    return rep


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-refresh", action="store_true")
    a = ap.parse_args()
    ok, msg = ledger.verify()
    print("ledger:", msg)
    if not ok:
        raise SystemExit(1)
    n = grade(refresh=not a.no_refresh)
    print(f"graded {n} new predictions")
    rep = evaluate()
    (ROOT / "reports" / "performance.json").write_text(json.dumps(rep, indent=1, default=str))
    print(json.dumps({k: rep[k] for k in rep if k in ("n_predictions", "n_graded", "recommended", "model_lean_clv")}, indent=1, default=str))
