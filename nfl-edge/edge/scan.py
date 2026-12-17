"""Scan every priced upcoming game/market, apply the six qualification gates,
run adversarial checks, and (optionally) log every evaluated candidate.

Gates
  G1 price     : price is from a verified, timestamped, current sportsbook source
  G2 data      : both teams have adequate current-season data; starters identified
  G3 estimate  : independent model produced a finite estimate; model families agree in sign
  G4 +EV       : posterior EV (market-anchored, c = point estimate) >= MIN_EV after vig
  G5 robust    : EV > 0 at the conservative c (10th pct) AND in >= 90% of model variants
  G6 adversarial: no blocking red-team flag (lineup, unproven QB, extreme disagreement...)
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import brentq

from . import data, market as mk, backtest as bt, ledger, odds
from .model import Params, build_dists, fit_stage2, MARGIN_FEATS
from .pipeline import prepare, walk_forward_features, stage2_predictions, build_team_games
from .posterior import PushTables, spread_posterior, total_posterior, moneyline_posterior, consensus

ROOT = Path(__file__).resolve().parent.parent
MIN_EV = 0.01
VARIANT_PASS_SHARE = 0.90
EXTREME_DISAGREE_SD = 2.5
MODEL_VERSION = "v1.0.1-2026W15"
INCONSISTENCY_Z = 2.0


def load_params() -> Params:
    return Params(**json.loads((ROOT / "params.json").read_text()))


def variants(p: Params):
    r = dataclasses.replace
    return {
        "base": p,
        "half_life_x0.7": r(p, half_life=p.half_life * 0.7), "half_life_x1.4": r(p, half_life=p.half_life * 1.4),
        "alpha_team_x0.6": r(p, alpha_team=p.alpha_team * 0.6), "alpha_team_x1.5": r(p, alpha_team=p.alpha_team * 1.5),
        "alpha_qb_x0.5": r(p, alpha_qb=p.alpha_qb * 0.5), "alpha_qb_x2": r(p, alpha_qb=p.alpha_qb * 2),
        "no_qb_effects": r(p, use_qb=False), "garbage_0.25": r(p, garbage_weight=0.25),
        "offseason_8": r(p, offseason_gap=8.0), "offseason_20": r(p, offseason_gap=20.0),
    }


def fill_projected_qbs(games: pd.DataFrame, tg: pd.DataFrame, season: int):
    """For upcoming games without a listed starter, assume the team's most recent
    listed/actual starter and mark it unconfirmed."""
    g = games.copy()
    g["home_qb_confirmed"] = g.home_qb_id.notna()
    g["away_qb_confirmed"] = g.away_qb_id.notna()
    last = {}
    for r in tg[tg.season == season].sort_values(["week"]).itertuples():
        last[r.posteam] = (r.qb_id, r.qb_name)
    up = g[(g.season == season) & g.result.isna()].sort_values("gameday")
    for r in up.itertuples():  # listed projections override last starter
        for side in ("home", "away"):
            qid = getattr(r, f"{side}_qb_id")
            if isinstance(qid, str):
                last[getattr(r, f"{side}_team")] = (qid, getattr(r, f"{side}_qb_name"))
    for i in up.index:
        for side in ("home", "away"):
            if pd.isna(g.at[i, f"{side}_qb_id"]):
                q = last.get(g.at[i, f"{side}_team"])
                if q:
                    g.at[i, f"{side}_qb_id"], g.at[i, f"{side}_qb_name"] = q
    return g


def data_fingerprint():
    h = hashlib.sha256((data.DATA_DIR / "games.csv").read_bytes()).hexdigest()[:16]
    p = data.DATA_DIR / f"pbp_2026.parquet"
    ph = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    return dict(games_csv_sha=h, pbp_2026_sha=ph)


def family_predictions(df: pd.DataFrame, season: int, upcoming_idx):
    """Single-family margin models (EPA-only / points-only) for disagreement checks."""
    from sklearn.linear_model import LinearRegression
    tr = df[(df.season < season) & df.result.notna() & (df.game_type == "REG")]
    out = {}
    for name, feats in [("epa", ["epa_net", "home", "rest_diff"]), ("pts", ["pts_margin", "home", "rest_diff"])]:
        m = LinearRegression().fit(tr[feats], tr.result)
        out[name] = pd.Series(m.predict(df.loc[upcoming_idx, feats]), index=upcoming_idx)
    return out


def ml_implied_margin(mdist, fair_home, sigma=12.7):
    def pwin(mu):
        pm = mdist.pmf(mu, sigma)
        return pm[mdist.ks > 0].sum() / (1 - pm[mdist.ks == 0].sum())
    return brentq(lambda mu: pwin(mu) - fair_home, -45, 45)


def ml_spread_gap_calibration(games, mdist, since=2022):
    """Distribution of (ML-implied margin - spread) at the close, when both prices share a timestamp."""
    h = games[games.result.notna() & games.home_moneyline.notna() & (games.season >= since)]
    gap = np.array([ml_implied_margin(mdist, mk.devig_power(r.home_moneyline, r.away_moneyline)) - r.spread_line
                    for r in h.itertuples()])
    return float(gap.mean()), float(gap.std())


def breakeven_delta(fn_ev, lo=-25, hi=25):
    """Disagreement Δ (in model units) at which posterior EV crosses zero, if any."""
    try:
        return brentq(fn_ev, lo, hi)
    except ValueError:
        return None


def run(refresh=False, log=False, season=2026, now=None, quotes: pd.DataFrame | None = None,
        hypotheses=True):
    now = now or datetime.now(timezone.utc)
    P = load_params()
    games, pbp = prepare(season, refresh=refresh)
    games_all = pd.read_csv(data.DATA_DIR / "games.csv")
    fp = data_fingerprint()
    tg = build_team_games(games, pbp, P)
    games = fill_projected_qbs(games, tg, season)
    mdist, tdist = build_dists(games)
    pushes = PushTables(games_all, max_season=season - 1)
    inj = data.load_injuries(season, refresh=refresh)
    if quotes is None:
        quotes = odds.from_nflverse_snapshot(games)
    quotes = odds.validate_quotes(quotes) if quotes.verified.any() else quotes

    # ---- main model + every robustness variant (walk-forward, cached)
    preds, info_hat = {}, {}
    for name, vp in variants(P).items():
        d = stage2_predictions(walk_forward_features(games, pbp, vp, data_tag=fp["games_csv_sha"] + fp["pbp_2026_sha"]))
        d = bt.add_model_probs(d, mdist, tdist)
        preds[name] = d
        hist = d[d.result.notna() & d.pred_margin.notna() & (d.season >= 2018)]
        cs = np.polyfit(hist.pred_margin - hist.spread_line, hist.result - hist.spread_line, 1)[0]
        ct = np.polyfit(hist.pred_total - hist.total_line, hist.total - hist.total_line, 1)[0]
        info_hat[name] = dict(spread=float(cs), total=float(ct))
    base = preds["base"]
    hist = base[base.result.notna() & base.pred_margin.notna() & (base.season >= 2018)]
    info = bt.info_test(hist, n_boot=1000)
    sd_disagree = float((hist.pred_margin - hist.spread_line).std())
    sd_disagree_t = float((hist.pred_total - hist.total_line).std())

    up = base[(base.season == season) & base.result.isna() & base.game_id.isin(quotes.game_id)].copy()
    up["kick_utc"] = (pd.to_datetime(up.gameday.dt.strftime("%Y-%m-%d") + " " + up.gametime)
                      .dt.tz_localize("America/New_York").dt.tz_convert("UTC"))
    up = up[up.kick_utc > now]
    fam = family_predictions(base, season, up.index)
    current_week = int(up.week.min())

    # ---- context for adversarial review
    tg26 = tg[tg.season == season].sort_values("week")
    recent = {t: g.tail(4) for t, g in tg26.groupby("posteam")}
    games_played = tg26.groupby("posteam").size().to_dict()
    last_pbp_week = int(tg26.week.max())
    inj_w = inj[(inj.week == current_week) & (inj.position == "QB")]

    def qb_flags(team, qb_id, qb_name, confirmed, career_inexp, week):
        flags = []
        r = recent.get(team)
        if r is not None and len(r):
            last_qb = r.qb_id.iloc[-1]
            starts = int((r.qb_id == qb_id).sum())
            if qb_id != last_qb or starts < 2:
                flags.append(("LINEUP_CHANGE", True, f"{team}: projected {qb_name} started {starts}/{len(r)} recent games; team ratings built partly on other QBs"))
        if career_inexp:
            flags.append(("UNPROVEN_QB", True, f"{team}: {qb_name} <250 career dropbacks; model QB effect is mostly prior, market has more info"))
        if not confirmed or week > current_week:
            flags.append(("LINEUP_UNCONFIRMED", True, f"{team}: week-{week} starter not confirmed (assumed {qb_name})"))
        ij = inj_w[(inj_w.team == team) & (inj_w.gsis_id == qb_id)]
        for x in ij.itertuples():
            st, pr = str(x.report_status), str(x.practice_status)
            if st in ("Out", "Doubtful", "Questionable") or "Did Not" in pr:
                flags.append(("QB_STATUS_UNCERTAIN", True, f"{team}: {qb_name} report={st}, practice={pr}"))
            elif "Limited" in pr:
                flags.append(("QB_LIMITED_PRACTICE", False, f"{team}: {qb_name} limited in practice"))
        return flags

    c_s, c_t, c_m = info["spread"], info["total"], info["moneyline"]
    sig_s, sig_t = c_s["resid_sd"], c_t["resid_sd"]
    gap_mu, gap_sd = ml_spread_gap_calibration(games, mdist)
    cands = []
    for i, r in up.iterrows():
        gq = quotes[quotes.game_id == r.game_id]
        base_flags = []
        for side in ("home", "away"):
            base_flags += qb_flags(r[f"{side}_team"], r[f"{side}_qb_id"], r[f"{side}_qb_name"],
                                   bool(r[f"{side}_qb_confirmed"]), bool(r[f"{side}_qb_inexp"]), int(r.week))
        g2_ok = (min(games_played.get(r.home_team, 0), games_played.get(r.away_team, 0)) >= 8
                 and last_pbp_week >= current_week - 1
                 and isinstance(r.home_qb_id, str) and isinstance(r.away_qb_id, str))
        fam_e, fam_p = fam["epa"][i], fam["pts"][i]
        cs_, cm_ = consensus(gq[gq.market == "spread"], "spread", "home", "away"), consensus(gq[gq.market == "moneyline"], "moneyline", "home", "away")
        if cs_ and cm_:
            gap = ml_implied_margin(mdist, cm_["fair"]) - cs_["line"]
            z = (gap - gap_mu) / gap_sd
            if abs(z) > INCONSISTENCY_Z:
                base_flags = base_flags + [("PRICES_INTERNALLY_INCONSISTENT", True,
                    f"moneyline implies home margin {cs_['line'] + gap:+.1f} vs spread {cs_['line']:+.1f} (z={z:+.1f}); quotes likely from different times — at least one is stale")]

        for market, sides in (("spread", ("home", "away")), ("total", ("over", "under")), ("moneyline", ("home", "away"))):
            mq = gq[gq.market == market]
            cons = consensus(mq, market, sides[0], sides[1])
            if cons is None:
                continue
            L = cons["line"]
            if market == "spread":
                delta = r.pred_margin - L
                v_delta = {v: preds[v].loc[i, "pred_margin"] - L for v in preds}
                fam_disagree = np.sign(fam_e - L) != np.sign(fam_p - L)
            elif market == "total":
                delta = r.pred_total - L
                v_delta = {v: preds[v].loc[i, "pred_total"] - L for v in preds}
                fam_disagree = False
            else:
                delta = r.pred_margin - (r.spread_line if pd.notna(r.spread_line) else 0.0)
                fam_disagree = np.sign(fam_e - r.spread_line) != np.sign(fam_p - r.spread_line)

            def side_ev(side, q, dlt, c, p_model_home=None):
                """EV of one quote for `side` given disagreement dlt and info slope c."""
                if market == "spread":
                    s = spread_posterior(mdist, pushes, L, cons["fair"], q.line, dlt, c, sig_s)
                    pw = s["home_win"] if side == "home" else s["away_win"]
                    return mk.ev_per_unit(pw, s["p_push"], q.odds), pw, s["p_push"]
                if market == "total":
                    s = total_posterior(tdist, pushes, L, cons["fair"], q.line, dlt, c, sig_t)
                    pw = s["over_win"] if side == "over" else s["under_win"]
                    return mk.ev_per_unit(pw, s["p_push"], q.odds), pw, s["p_push"]
                s = moneyline_posterior(cons["fair"], p_model_home, c)
                pw = s["post_home"] if side == "home" else 1 - s["post_home"]
                return mk.ev_per_unit(pw, 0.0, q.odds), pw, 0.0

            for k, side in enumerate(sides):
                sq = mq[mq.side == side]
                if sq.empty:
                    continue
                c_hat = {"spread": c_s, "total": c_t, "moneyline": c_m}[market]
                pmh = r.p_home_win_model
                scored = [(side_ev(side, q, delta, c_hat["c"], pmh)[0], q) for q in sq.itertuples()]
                ev_hat, best = max(scored, key=lambda t: t[0])
                _, pw, ppush = side_ev(side, best, delta, c_hat["c"], pmh)
                ev_lo = side_ev(side, best, delta, max(c_hat["lo10"], 0.0), pmh)[0]
                if market == "moneyline":
                    v_ok = [side_ev(side, best, delta, c_m["c"], preds[v].loc[i, "p_home_win_model"])[0] > 0 for v in preds]
                else:
                    v_ok = [side_ev(side, best, v_delta[v], info_hat[v][market], pmh)[0] > 0 for v in preds]
                sign = 1 if k == 0 else -1
                if market == "spread":
                    raw_p = r.p_home_cover_model if side == "home" else 1 - r.p_home_cover_model - r.p_spread_push_model
                    raw_push = r.p_spread_push_model
                    team = r[f"{side}_team"]
                    hcap = -best.line if side == "home" else best.line
                    selection = f"{team} {hcap:+g}"
                    be = breakeven_delta(lambda d: side_ev(side, best, d, c_s["c"])[0])
                elif market == "total":
                    raw_p = r.p_over_model if side == "over" else 1 - r.p_over_model - r.p_total_push_model
                    raw_push = r.p_total_push_model
                    selection = f"{side.title()} {best.line:g}"
                    be = breakeven_delta(lambda d: side_ev(side, best, d, c_t["c"])[0], -40, 40)
                else:
                    raw_p = r.p_home_win_model if side == "home" else 1 - r.p_home_win_model
                    raw_push = 0.0
                    selection = f"{r[f'{side}_team']} ML"
                    be = None
                flags = list(base_flags)
                if fam_disagree:
                    flags.append(("MODEL_FAMILIES_DISAGREE", True, f"EPA-only and points-only models disagree on side vs line {L if L is not None else r.spread_line:g}"))
                sd_ref = sd_disagree_t if market == "total" else sd_disagree
                if abs(delta) > EXTREME_DISAGREE_SD * sd_ref:
                    flags.append(("EXTREME_DISAGREEMENT", True, f"|Δ|={abs(delta):.1f} > {EXTREME_DISAGREE_SD}×sd({sd_ref:.1f}): market likely priced information the model lacks"))
                if pd.notna(best.book_updated_utc) and mq.book_updated_utc.notna().sum() > 1:
                    lag = (pd.to_datetime(mq.book_updated_utc, utc=True).max() - pd.to_datetime(best.book_updated_utc, utc=True)).total_seconds() / 60
                    if lag > 10:
                        flags.append(("STALE_QUOTE", True, f"best quote last updated {lag:.0f} min before the freshest book: likely to move or be pulled"))
                if cons.get("fair_source") != "sharp" and (ev_hat >= MIN_EV) and bool(best.verified):
                    flags.append(("NO_SHARP_ANCHOR", False, "no market-making book in consensus; fair price is a median of retail books"))
                if "open_line" in mq and market in ("spread", "total"):
                    oq = mq[(mq.side == sides[0]) & mq.open_line.notna()]
                    if len(oq):
                        move = float(oq.line.iloc[0] - oq.open_line.iloc[0])   # + = toward home / over
                        against = move * (1 if k == 0 else -1) < 0             # market moved away from this side
                        if abs(move) >= 3 and against and sign * delta > 0:
                            flags.append(("MARKET_MOVED_AGAINST", True, f"line moved {move:+.1f} pts since open against this side: market priced information (often injury) after open"))
                        elif abs(move) >= 1.5:
                            flags.append(("LINE_MOVE", False, f"line moved {move:+.1f} pts since open ({oq.open_line.iloc[0]:+g} -> {oq.line.iloc[0]:+g})"))
                if market == "total" and r.outdoor == 1:
                    flags.append(("WEATHER_UNKNOWN", False, "outdoor December game; wind/precip not in model"))
                gates = dict(
                    G1_price=bool(best.verified) and cons["n_verified_books"] >= 2,
                    G2_data=bool(g2_ok),
                    G3_estimate=bool(np.isfinite(raw_p)) and not fam_disagree,
                    G4_positive_ev=ev_hat >= MIN_EV,
                    G5_robust=(ev_lo > 0) and (np.mean(v_ok) >= VARIANT_PASS_SHARE),
                    G6_adversarial=not any(f[1] for f in flags),
                )
                status = "RECOMMENDED" if all(gates.values()) else (
                    "WATCHLIST" if (gates["G4_positive_ev"] and gates["G2_data"]) else "REJECTED")
                cands.append(dict(
                    record_type="prediction", model_version=MODEL_VERSION, game_id=r.game_id, season=int(r.season),
                    week=int(r.week), kickoff_utc=r.kick_utc.isoformat(), matchup=f"{r.away_team} @ {r.home_team}",
                    home_qb=r.home_qb_name, away_qb=r.away_qb_name, pred_margin=float(r.pred_margin),
                    pred_total=float(r.pred_total), market=market, side=side, selection=selection,
                    book=f"{best.source}|{best.book}", odds=float(best.odds), line=None if best.line is None or pd.isna(best.line) else float(best.line),
                    price_verified=bool(best.verified), consensus_line=None if L is None else float(L),
                    consensus_fair=float(cons["fair"] if k == 0 else 1 - cons["fair"]), n_books=cons["n_books"],
                    fair_source=cons.get("fair_source"),
                    p_model_raw=float(raw_p), ev_model_raw=float(mk.ev_per_unit(raw_p, raw_push, best.odds)),
                    p_posterior_win=float(pw), p_push=float(ppush), ev_posterior=float(ev_hat), ev_conservative=float(ev_lo),
                    variant_pass_share=float(np.mean(v_ok)), disagreement=float(sign * delta),
                    breakeven_disagreement=None if be is None else float(sign * be),
                    c_used=float(c_hat["c"]), gates=gates, status=status, data_fingerprint=fp,
                    flags=[dict(code=f[0], blocking=f[1], detail=f[2]) for f in flags],
                ))
    cdf = pd.DataFrame(cands)
    if hypotheses and len(cdf):
        cdf = add_hypothesis_tags(cdf)
    meta = dict(run_utc=now.isoformat(timespec="seconds"), model_version=MODEL_VERSION, params=dataclasses.asdict(P),
                info_test=info, info_hat_by_variant=info_hat, sd_disagreement_spread=sd_disagree,
                sd_disagreement_total=sd_disagree_t, current_week=current_week, last_pbp_week=last_pbp_week,
                data_fingerprint=fp, quote_sources=sorted(quotes.source.unique().tolist()),
                any_verified_quotes=bool(quotes.verified.any()), n_candidates=len(cdf))
    if log:
        recs = cdf.to_dict("records")
        ledger.append([dict(record_type="scan_meta", **meta)] + recs)
    return meta, cdf


HYPOTHESES = {
    "H1_2026_unproven_qb": ("In 2026 games with an unproven QB (<250 career dropbacks), the model's spread "
                            "disagreement is informative (c >= 0.5). Found in-sample (31 games, c=2.15±0.59) "
                            "vs 2018-25 c=0.05 (n=558): likely noise; tracked prospectively, never bet on until confirmed."),
    "H2_large_disagreement": ("When |model - market| >= 5 points on the spread, the model side covers > 52.4%. "
                              "2018-26: 55.4% for |Δ|>=6 (n=101, ~1.1σ): tracked prospectively."),
    "H3_early_lean_clv": ("The model's lean against EARLY-week lines (first scan of the week) earns positive CLV to close. "
                          "Motivation: W15 model-minus-open tracked 77% of the post-open move, but that is contaminated "
                          "(model saw week-14 results the lookahead openers did not). Measured from first-scan records only."),
}


def add_hypothesis_tags(cdf: pd.DataFrame) -> pd.DataFrame:
    def tags(r):
        t = []
        if r["market"] == "spread" and r["disagreement"] > 0:
            if any(f["code"] == "UNPROVEN_QB" for f in r["flags"]):
                t.append("H1_2026_unproven_qb")
            if r["disagreement"] >= 5:
                t.append("H2_large_disagreement")
        return t
    cdf = cdf.copy()
    cdf["hypotheses"] = cdf.apply(tags, axis=1)
    return cdf


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--log", action="store_true", help="append all evaluated candidates to the ledger")
    ap.add_argument("--live", action="store_true", help="pull live quotes (ESPN, Action Network, The Odds API)")
    ap.add_argument("--out", default=str(ROOT / "reports" / "latest_scan.json"))
    a = ap.parse_args()
    q = None
    if a.live:
        g, _ = prepare(2026, refresh=a.refresh)
        up = g[g.result.isna() & g.spread_line.notna()]
        d0, d1 = up.gameday.min().strftime("%Y%m%d"), up.gameday.max().strftime("%Y%m%d")
        parts = [odds.from_espn(g, 2026, sorted(up.week.unique())), odds.from_the_odds_api(g)]
        parts += [odds.from_action_network(g, d.strftime("%Y%m%d")) for d in sorted(up.gameday.unique())]
        q = pd.concat([p for p in parts if len(p)], ignore_index=True) if any(len(p) for p in parts) else None
        if q is None:
            print("[scan] no live quotes retrieved; falling back to unverified snapshot")
    meta, df = run(refresh=a.refresh, log=a.log, quotes=q)
    Path(a.out).write_text(json.dumps(dict(meta=meta, candidates=df.to_dict("records")), indent=1, default=str))
    print(json.dumps({k: meta[k] for k in ("run_utc", "current_week", "n_candidates", "quote_sources")}, indent=1))
    print(df.status.value_counts().to_string())
