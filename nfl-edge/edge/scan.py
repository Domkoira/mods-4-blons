"""Scan every priced upcoming game/market, apply the qualification gates, record full
per-candidate diagnostics and a failure attribution, and (optionally) log everything.

Gates (unchanged thresholds; G5 is reported as two parts, both required)
  G1  price        : best quote verified, current, not stale; consensus from >= 2 independent
                     operator groups; spread and moneyline prices mutually consistent
  G2  data         : >= 8 current-season games per team; pbp through last week; both starting
                     QBs confirmed by a listing; pbp scores reconcile with the schedule file
  G3  agreement    : EPA-only and points-only model families on the same side of the market
                     (spread, total AND moneyline)
  G4  +EV          : posterior EV >= MIN_EV at the point estimate of c
  G5a uncertainty  : EV > 0 at the conservative c (10th bootstrap percentile, floored at 0)
  G5b robustness   : EV > 0 in >= 90% of hyperparameter variants
  G6  adversarial  : no blocking red-team flag

Failure attribution: every rejected candidate gets one PRIMARY reason (first failure in
PRECEDENCE order) and all other failures as SECONDARY reasons.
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

from . import data, market as mk, backtest as bt, ledger, odds, quality, lines
from .model import Params, build_dists
from .pipeline import prepare, walk_forward_features, stage2_predictions, build_team_games
from .posterior import PushTables, spread_posterior, total_posterior, moneyline_posterior, consensus

ROOT = Path(__file__).resolve().parent.parent
MIN_EV = 0.01
VARIANT_PASS_SHARE = 0.90
EXTREME_DISAGREE_SD = 2.5
MIN_INDEPENDENT_OPERATORS = 2
INCONSISTENCY_Z = 2.0
MOVE_AGAINST_PTS = 3.0
MODEL_VERSION = "v1.2.0-2026W15"

# ---------------------------------------------------------------- failure attribution
CATEGORIES = ("DATA", "PRICE", "NEGATIVE_EV", "MODEL_UNCERTAINTY", "ROBUSTNESS", "MODEL_AGREEMENT", "ADVERSARIAL")
CODE_CATEGORY = {
    "DATA_INSUFFICIENT_GAMES": "DATA", "DATA_PBP_NOT_CURRENT": "DATA", "DATA_STARTER_UNCONFIRMED": "DATA",
    "DATA_MISSING_QB_ID": "DATA", "DATA_SCORE_MISMATCH": "DATA",
    "PRICE_UNVERIFIED": "PRICE", "PRICE_STALE": "PRICE", "PRICE_INTERNALLY_INCONSISTENT": "PRICE",
    "PRICE_INSUFFICIENT_OPERATORS": "PRICE",
    "NEGATIVE_EV": "NEGATIVE_EV", "EV_BELOW_THRESHOLD": "NEGATIVE_EV",
    "EDGE_WITHIN_MODEL_UNCERTAINTY": "MODEL_UNCERTAINTY",
    "NOT_ROBUST_TO_PARAMETERS": "ROBUSTNESS",
    "MODEL_FAMILIES_DISAGREE": "MODEL_AGREEMENT",
    "UNPROVEN_QB": "ADVERSARIAL", "LINEUP_CHANGE": "ADVERSARIAL", "QB_STATUS_UNCERTAIN": "ADVERSARIAL",
    "EXTREME_DISAGREEMENT": "ADVERSARIAL", "MARKET_MOVED_AGAINST": "ADVERSARIAL",
}
# Dependency order: trustworthy inputs -> trustworthy price -> economics -> statistical confidence
# -> model consistency -> red-team.  "Only one operator reachable" is ranked LAST because it is an
# infrastructure gap that cannot by itself say anything about whether an edge exists.
PRECEDENCE = ["DATA_INSUFFICIENT_GAMES", "DATA_PBP_NOT_CURRENT", "DATA_SCORE_MISMATCH", "DATA_MISSING_QB_ID",
              "DATA_STARTER_UNCONFIRMED", "PRICE_UNVERIFIED", "PRICE_STALE", "PRICE_INTERNALLY_INCONSISTENT",
              "NEGATIVE_EV", "EV_BELOW_THRESHOLD", "EDGE_WITHIN_MODEL_UNCERTAINTY", "NOT_ROBUST_TO_PARAMETERS",
              "MODEL_FAMILIES_DISAGREE", "QB_STATUS_UNCERTAIN", "LINEUP_CHANGE", "UNPROVEN_QB",
              "MARKET_MOVED_AGAINST", "EXTREME_DISAGREEMENT", "PRICE_INSUFFICIENT_OPERATORS"]


def attribute(reasons: list[dict]) -> tuple[dict | None, list[dict]]:
    """reasons: [{code, detail}] for every failed check.  Returns (primary, secondary)."""
    if not reasons:
        return None, []
    rank = {c: i for i, c in enumerate(PRECEDENCE)}
    ordered = sorted(reasons, key=lambda r: rank.get(r["code"], len(rank)))
    tag = lambda r: dict(r, category=CODE_CATEGORY.get(r["code"], "ADVERSARIAL"))
    return tag(ordered[0]), [tag(r) for r in ordered[1:]]


# ---------------------------------------------------------------- model helpers
def load_params() -> Params:
    return Params(**json.loads((ROOT / "params.json").read_text()))


def variants(p: Params):
    r = dataclasses.replace
    return {
        "base": p,
        "half_life_x0.7": r(p, half_life=p.half_life * 0.7), "half_life_x1.4": r(p, half_life=p.half_life * 1.4),
        "alpha_team_x0.6": r(p, alpha_team=p.alpha_team * 0.6), "alpha_team_x1.5": r(p, alpha_team=p.alpha_team * 1.5),
        "alpha_qb_x0.5": r(p, alpha_qb=p.alpha_qb * 0.5), "alpha_qb_x2": r(p, alpha_qb=p.alpha_qb * 2),
        # v1.1: the points-ridge penalty was the one tuned hyperparameter never perturbed (audit A9)
        "alpha_pts_x0.5": r(p, alpha_pts=p.alpha_pts * 0.5), "alpha_pts_x2": r(p, alpha_pts=p.alpha_pts * 2),
        "no_qb_effects": r(p, use_qb=False), "garbage_0.25": r(p, garbage_weight=0.25),
        "offseason_8": r(p, offseason_gap=8.0), "offseason_20": r(p, offseason_gap=20.0),
    }


def fill_projected_qbs(games: pd.DataFrame, tg: pd.DataFrame, season: int):
    """For upcoming games without a listed starter, assume the team's most recent
    listed/actual starter and mark it unconfirmed (-> DATA_STARTER_UNCONFIRMED)."""
    g = games.copy()
    g["home_qb_confirmed"] = g.home_qb_id.notna()
    g["away_qb_confirmed"] = g.away_qb_id.notna()
    last = {}
    for r in tg[tg.season == season].sort_values(["week"]).itertuples():
        last[r.posteam] = (r.qb_id, r.qb_name)
    up = g[(g.season == season) & g.result.isna()].sort_values("gameday")
    for r in up.itertuples():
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
    ph = hashlib.sha256((data.DATA_DIR / "pbp_2026.parquet").read_bytes()).hexdigest()[:16]
    return dict(games_csv_sha=h, pbp_2026_sha=ph)


def score_integrity(games: pd.DataFrame, season: int, last_weeks: int = 2) -> list[str]:
    """Games whose final score in pbp differs from the schedule file (recent weeks)."""
    import pyarrow.parquet as pq
    p = pq.read_table(data.DATA_DIR / f"pbp_{season}.parquet", columns=["game_id", "home_score", "away_score"]).to_pandas()
    f = p.groupby("game_id").last()
    g = games[(games.season == season) & games.result.notna()]
    g = g[g.week > g.week.max() - last_weeks].set_index("game_id")
    j = g.join(f, rsuffix="_pbp", how="inner")
    bad = j[(j.home_score != j.home_score_pbp) | (j.away_score != j.away_score_pbp)]
    return bad.index.tolist()


FAMILIES = {"spread": {"epa": ["epa_net", "home", "rest_diff"], "pts": ["pts_margin", "home", "rest_diff"]},
            "total": {"epa": ["epa_sum", "outdoor_late", "dome"], "pts": ["pts_total", "outdoor_late", "dome"]}}


def family_predictions(df: pd.DataFrame, season: int, idx):
    """Single-family models (fit on earlier seasons) for margin AND total."""
    from sklearn.linear_model import LinearRegression
    tr = df[(df.season < season) & df.result.notna() & (df.game_type == "REG")]
    out = {}
    for market, fams in FAMILIES.items():
        y = tr.result if market == "spread" else tr.total
        for fam, feats in fams.items():
            m = LinearRegression().fit(tr[feats], y)
            out[(market, fam)] = pd.Series(m.predict(df.loc[idx, feats]), index=idx)
    return out


def ml_implied_margin(mdist, fair_home, sigma=12.7):
    def pwin(mu):
        pm = mdist.pmf(mu, sigma)
        return pm[mdist.ks > 0].sum() / (1 - pm[mdist.ks == 0].sum())
    return brentq(lambda mu: pwin(mu) - fair_home, -45, 45)


def ml_spread_gap_calibration(games, mdist, since=2022):
    h = games[games.result.notna() & games.home_moneyline.notna() & (games.season >= since)]
    gap = np.array([ml_implied_margin(mdist, mk.devig_power(r.home_moneyline, r.away_moneyline)) - r.spread_line
                    for r in h.itertuples()])
    return float(gap.mean()), float(gap.std())


def breakeven_delta(fn_ev, lo=-25, hi=25):
    try:
        return brentq(fn_ev, lo, hi)
    except ValueError:
        return None


def _am(x):
    """Round a REQUIRED American price toward the stricter side.  American odds are increasing
    in payout on both branches, so the ceiling is always at least as good as the requirement."""
    import math
    return None if x is None else float(math.ceil(x - 1e-9))


# ---------------------------------------------------------------- main
def kickoff_utc(df: pd.DataFrame) -> pd.Series:
    return (pd.to_datetime(df.gameday.dt.strftime("%Y-%m-%d") + " " + df.gametime)
            .dt.tz_localize("America/New_York").dt.tz_convert("UTC"))


def _nz(v):
    return None if v is None or (isinstance(v, float) and np.isnan(v)) else v


def model_output_records(base: pd.DataFrame, season: int, now, quotes: pd.DataFrame | None,
                         horizon_days: float = 15.0) -> list[dict]:
    """One record per upcoming game with the RAW model outputs (protocol EDGE-PREREG-H5H6-v1, section 13).

    Logged for every game kicking off within the horizon, priced or not, so the prospective sample
    is never filtered by price availability.  line_at_prediction is the verified multi-source
    consensus at scan time, or None when no verified price exists (never imputed)."""
    from . import prereg
    up = base[(base.season == season) & base.result.isna() & base.pred_margin.notna()].copy()
    if up.empty:
        return []
    up["kick_utc"] = kickoff_utc(up)
    now = pd.Timestamp(now)
    up = up[(up.kick_utc > now) & (up.kick_utc <= now + pd.Timedelta(days=horizon_days))]
    if up.empty:
        return []
    fam = family_predictions(base, season, up.index)
    code_sha = prereg.model_code_sha()
    psha = prereg.params_sha(json.loads((ROOT / "params.json").read_text()))
    out = []
    for i, r in up.iterrows():
        gq = quotes[quotes.game_id == r.game_id] if quotes is not None and len(quotes) else pd.DataFrame()
        cs = consensus(gq[gq.market == "spread"], "spread", "home", "away") if len(gq) else None
        ct = consensus(gq[gq.market == "total"], "total", "over", "under") if len(gq) else None
        cs = cs if cs and cs.get("n_verified_operators", 0) > 0 else None
        ct = ct if ct and ct.get("n_verified_operators", 0) > 0 else None

        def last_ts(m):
            x = gq[(gq.market == m) & gq.verified.astype(bool)] if len(gq) else gq
            return None if len(x) == 0 else pd.to_datetime(x.fetched_utc, utc=True).max().isoformat()
        E, Pf = float(fam[("spread", "epa")][i]), float(fam[("spread", "pts")][i])
        L = None if cs is None else float(cs["line"])
        out.append(dict(
            record_type="model_output", protocol_id=prereg.PROTOCOL_ID, model_version=MODEL_VERSION.lstrip("v"),
            params_sha=psha, model_code_sha=code_sha, game_id=r.game_id, season=int(r.season), week=int(r.week),
            game_type=r.game_type, kickoff_utc=r.kick_utc.isoformat(), matchup=f"{r.away_team} @ {r.home_team}",
            pred_margin=float(r.pred_margin),
            pred_margin_calibrated=float(prereg.C1_INTERCEPT + prereg.C1_SLOPE * r.pred_margin),
            spread_epa=E, spread_pts=Pf,
            pred_total=float(r.pred_total), total_epa=float(fam[("total", "epa")][i]), total_pts=float(fam[("total", "pts")][i]),
            sigma_margin=_nz(float(r.sigma_margin)), sigma_total=_nz(float(r.sigma_total)),
            home_qb_used=_nz(r.get("home_qb_used")), away_qb_used=_nz(r.get("away_qb_used")),
            home_qb_inexp=_nz(r.get("home_qb_inexp")), away_qb_inexp=_nz(r.get("away_qb_inexp")),
            line_at_prediction=L, total_at_prediction=None if ct is None else float(ct["line"]),
            spread_fair_home=None if cs is None else float(cs["fair"]),
            total_fair_over=None if ct is None else float(ct["fair"]),
            line_operators=None if cs is None else cs["operators"],
            line_n_independent_operators=None if cs is None else cs["n_independent_operators"],
            line_source=None if cs is None else sorted(gq.source.unique().tolist()),
            line_quote_utc=last_ts("spread"), total_quote_utc=last_ts("total"),
            compression_component=None if L is None else float(prereg.C2_INTERCEPT + prereg.C2_SLOPE * L),
            family_group_at_prediction=None if L is None else str(prereg.classify([E], [Pf], [L])[0]),
        ))
    return out


SIDES = {"spread": ("home", "away"), "total": ("over", "under"), "moneyline": ("home", "away")}


def availability_records(games_up: pd.DataFrame, quotes: pd.DataFrame | None, now,
                         history: pd.DataFrame | None = None, raw_counts: dict | None = None) -> list[dict]:
    """Per game x market: which operators priced it, which were stale/frozen, which sides were
    missing, and which operators priced it earlier but not now (pulled or suspended).  Nothing
    here is ever filled in: an unavailable market is recorded as unavailable."""
    now = pd.Timestamp(now)
    out = []
    for r in games_up.itertuples():
        for m, sides in SIDES.items():
            q = quotes[(quotes.game_id == r.game_id) & (quotes.market == m)] if quotes is not None and len(quotes) else pd.DataFrame()
            ops = sorted(q.operator.dropna().unique().tolist()) if len(q) else []
            stale_ops = sorted(q[q.stale.astype(bool)].operator.unique().tolist()) if len(q) and "stale" in q else []
            frozen_ops = sorted(q[q.frozen.astype(bool)].operator.unique().tolist()) if len(q) and "frozen" in q else []
            fresh = q[~q.stale.astype(bool)] if len(q) and "stale" in q else q
            two_sided = sorted(o for o, g in fresh.groupby("operator") if set(sides) <= set(g.side)) if len(fresh) else []
            groups = sorted(set(fresh[fresh.operator.isin(two_sided)].op_group.dropna())) if two_sided else []
            seen_before = []
            if history is not None and len(history):
                h = history[(history.game_id == r.game_id) & (history.market == m)
                            & (pd.to_datetime(history.fetched_utc, utc=True) < now - pd.Timedelta(minutes=1))]
                seen_before = sorted(set(h.operator.dropna()) - set(ops))
            if not ops:
                status = "UNAVAILABLE"
            elif not len(fresh):
                status = "STALE_ONLY"
            elif not two_sided:
                status = "ONE_SIDED"
            elif len(groups) < MIN_INDEPENDENT_OPERATORS:
                status = "SINGLE_OPERATOR_GROUP"
            else:
                status = "MULTI_OPERATOR"
            out.append(dict(record_type="availability", observed_utc=now.isoformat(timespec="seconds"), game_id=r.game_id,
                            kickoff_utc=r.kick_utc.isoformat() if hasattr(r, "kick_utc") else None, market=m, status=status,
                            operators=ops, two_sided_fresh_operators=two_sided, independent_groups=groups,
                            stale_operators=stale_ops, frozen_operators=frozen_ops,
                            missing_now_but_seen_before=seen_before,
                            sources=sorted(q.source.unique().tolist()) if len(q) else []))
    return out


def run(refresh=False, log=False, season=2026, now=None, quotes: pd.DataFrame | None = None,
        context: pd.DataFrame | None = None, line_history: pd.DataFrame | None = None, hypotheses=True,
        source_status: list | None = None, log_model_outputs: bool | None = None):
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
    quotes = quality.annotate(quotes, now=pd.Timestamp(now), history=line_history)
    ts_report = quality.snapshot_timestamp_report(quotes)
    try:
        score_mismatch = score_integrity(games, season)
    except Exception as e:  # noqa: BLE001
        score_mismatch = [f"integrity check failed: {e}"]

    # ---- main model + variants (walk-forward, cached)
    preds, info_hat = {}, {}
    for name, vp in variants(P).items():
        d = stage2_predictions(walk_forward_features(games, pbp, vp, data_tag=fp["games_csv_sha"] + fp["pbp_2026_sha"]))
        d = bt.add_model_probs(d, mdist, tdist)
        preds[name] = d
        h = d[d.result.notna() & d.pred_margin.notna() & (d.season >= 2018)]
        info_hat[name] = dict(spread=float(np.polyfit(h.pred_margin - h.spread_line, h.result - h.spread_line, 1)[0]),
                              total=float(np.polyfit(h.pred_total - h.total_line, h.total - h.total_line, 1)[0]))
    base = preds["base"]
    hist = base[base.result.notna() & base.pred_margin.notna() & (base.season >= 2018)]
    info = bt.info_test(hist, n_boot=1000)
    sd_dis = {"spread": float((hist.pred_margin - hist.spread_line).std()),
              "total": float((hist.pred_total - hist.total_line).std())}
    sd_dis["moneyline"] = sd_dis["spread"]
    # model compresses spreads (slope of model margin on the line ~0.86): the line-explained part of Δ
    comp_beta = np.polyfit(hist.spread_line, hist.pred_margin - hist.spread_line, 1)

    up = base[(base.season == season) & base.result.isna() & base.game_id.isin(quotes.game_id)].copy()
    up["kick_utc"] = kickoff_utc(up)
    up = up[up.kick_utc > now]
    mo_recs = model_output_records(base, season, now, quotes)
    avail = availability_records(up.drop_duplicates("game_id"), quotes, now, history=line_history)
    fam = family_predictions(base, season, up.index)
    current_week = int(up.week.min())

    tg26 = tg[tg.season == season].sort_values("week")
    recent = {t: g.tail(4) for t, g in tg26.groupby("posteam")}
    games_played = tg26.groupby("posteam").size().to_dict()
    last_pbp_week = int(tg26.week.max())
    inj_w = inj[(inj.week == current_week) & (inj.position == "QB")]
    ctx = {} if context is None or context.empty else {(r.home_team, r.away_team): r for r in context.itertuples()}

    def qb_checks(team, qb_id, qb_name, confirmed, career_inexp, week, espn_ctx):
        data_fail, adv, notes = [], [], []
        if not isinstance(qb_id, str):
            data_fail.append(dict(code="DATA_MISSING_QB_ID", detail=f"{team}: no projected starter"))
            return data_fail, adv, notes
        if not confirmed or week > current_week:
            data_fail.append(dict(code="DATA_STARTER_UNCONFIRMED", detail=f"{team}: week-{week} starter not listed (assumed {qb_name})"))
        r = recent.get(team)
        if r is not None and len(r):
            starts = int((r.qb_id == qb_id).sum())
            if qb_id != r.qb_id.iloc[-1] or starts < 2:
                adv.append(dict(code="LINEUP_CHANGE", detail=f"{team}: {qb_name} started {starts}/{len(r)} recent games"))
        if career_inexp:
            adv.append(dict(code="UNPROVEN_QB", detail=f"{team}: {qb_name} <250 career dropbacks"))
        for x in inj_w[(inj_w.team == team) & (inj_w.gsis_id == qb_id)].itertuples():
            st, pr = str(x.report_status), str(x.practice_status)
            if st in ("Out", "Doubtful", "Questionable") or "Did Not" in pr:
                adv.append(dict(code="QB_STATUS_UNCERTAIN", detail=f"{team}: {qb_name} nflverse report={st}, practice={pr}"))
            elif "Limited" in pr:
                notes.append(dict(code="QB_LIMITED_PRACTICE", detail=f"{team}: {qb_name} limited in practice"))
        if espn_ctx is not None:
            for q in espn_ctx.qb_injuries:
                if q["team"] == team and q["name"] == qb_name and q["status"] in ("Out", "Doubtful", "Questionable", "Injured Reserve"):
                    adv.append(dict(code="QB_STATUS_UNCERTAIN", detail=f"{team}: {qb_name} ESPN status={q['status']} ({q['updated']})"))
        return data_fail, adv, notes

    c_s, c_t, c_m = info["spread"], info["total"], info["moneyline"]
    c_by_market = {"spread": c_s, "total": c_t, "moneyline": c_m}
    sig = {"spread": c_s["resid_sd"], "total": c_t["resid_sd"]}
    gap_mu, gap_sd = ml_spread_gap_calibration(games, mdist)
    cands = []
    for i, r in up.iterrows():
        gq = quotes[quotes.game_id == r.game_id]
        ectx = ctx.get((r.home_team, r.away_team))
        data_fail, adv_game, notes_game = [], [], []
        if min(games_played.get(r.home_team, 0), games_played.get(r.away_team, 0)) < 8:
            data_fail.append(dict(code="DATA_INSUFFICIENT_GAMES", detail="a team has < 8 games this season"))
        if last_pbp_week < current_week - 1:
            data_fail.append(dict(code="DATA_PBP_NOT_CURRENT", detail=f"pbp through week {last_pbp_week}"))
        if score_mismatch:
            data_fail.append(dict(code="DATA_SCORE_MISMATCH", detail=f"pbp/schedule score mismatch: {score_mismatch[:3]}"))
        for side in ("home", "away"):
            dfl, adv, nts = qb_checks(r[f"{side}_team"], r[f"{side}_qb_id"], r[f"{side}_qb_name"],
                                      bool(r[f"{side}_qb_confirmed"]), bool(r[f"{side}_qb_inexp"]), int(r.week), ectx)
            data_fail += dfl
            adv_game += adv
            notes_game += nts

        cons = {m: consensus(gq[gq.market == m], m, *s) for m, s in
                (("spread", ("home", "away")), ("total", ("over", "under")), ("moneyline", ("home", "away")))}
        cons_alt = {m: {meth: consensus(gq[gq.market == m], m, *s, method=meth) for meth in ("multiplicative", "shin", "additive")}
                    for m, s in (("spread", ("home", "away")), ("total", ("over", "under")), ("moneyline", ("home", "away")))}
        price_game = []
        ml_center = None
        if cons["moneyline"]:
            ml_center = ml_implied_margin(mdist, cons["moneyline"]["fair"])
        if cons["spread"] and ml_center is not None:
            gap = ml_center - cons["spread"]["line"]
            z = (gap - gap_mu) / gap_sd
            if abs(z) > INCONSISTENCY_Z:
                price_game.append(dict(code="PRICE_INTERNALLY_INCONSISTENT",
                                       detail=f"ML implies home margin {ml_center:+.1f} vs spread {cons['spread']['line']:+.1f} (z={z:+.1f})"))

        for market, sides in (("spread", ("home", "away")), ("total", ("over", "under")), ("moneyline", ("home", "away"))):
            cn = cons[market]
            if cn is None:
                continue
            mq = gq[gq.market == market]
            L = cn["line"]
            cm = c_by_market[market]
            if market == "spread":
                delta = r.pred_margin - L
                v_delta = {v: preds[v].loc[i, "pred_margin"] - L for v in preds}
                center = L
            elif market == "total":
                delta = r.pred_total - L
                v_delta = {v: preds[v].loc[i, "pred_total"] - L for v in preds}
                center = L
            else:
                center = ml_center
                delta = r.pred_margin - center
                v_delta = None
            fam_key = "total" if market == "total" else "spread"
            fe, fpts = fam[(fam_key, "epa")][i] - center, fam[(fam_key, "pts")][i] - center
            fam_disagree = bool(np.sign(fe) != np.sign(fpts))

            def post(side, q, dlt, c, p_model_home=None):
                """(p_win, p_push) for a quote under disagreement dlt and info slope c."""
                if market == "spread":
                    s = spread_posterior(mdist, pushes, L, cn["fair"], q.line, dlt, c, sig["spread"])
                    return (s["home_win"] if side == "home" else s["away_win"]), s["p_push"]
                if market == "total":
                    s = total_posterior(tdist, pushes, L, cn["fair"], q.line, dlt, c, sig["total"])
                    return (s["over_win"] if side == "over" else s["under_win"]), s["p_push"]
                s = moneyline_posterior(cn["fair"], p_model_home, c, pushes.ml_tie)
                return (s["home_win"] if side == "home" else s["away_win"]), s["p_push"]

            def ev_of(side, q, dlt, c, pmh=None):
                pw, pp = post(side, q, dlt, c, pmh)
                return mk.ev_per_unit(pw, pp, q.odds), pw, pp

            for k, side in enumerate(sides):
                sq = mq[(mq.side == side)]
                usable = sq[~sq.stale.astype(bool)] if "stale" in sq else sq
                pool = usable if len(usable) else sq           # if only stale quotes exist, evaluate but G1 fails
                if pool.empty:
                    continue
                pmh = r.p_home_win_model
                scored = [(ev_of(side, q, delta, cm["c"], pmh)[0], q) for q in pool.itertuples()]
                ev_hat, best = max(scored, key=lambda t: t[0])
                _, pw, ppush = ev_of(side, best, delta, cm["c"], pmh)
                ev_mkt, pw_mkt, _ = ev_of(side, best, delta, 0.0, pmh)   # market-only view at the bet line
                ev_devig = {"power": float(ev_hat)}   # posterior EV under each de-vig method
                for meth, alt in cons_alt[market].items():
                    if alt is not None and alt["line"] == L:
                        if market == "spread":
                            s_ = spread_posterior(mdist, pushes, L, alt["fair"], best.line, delta, cm["c"], sig["spread"])
                            pa = s_["home_win"] if side == "home" else s_["away_win"]
                        elif market == "total":
                            s_ = total_posterior(tdist, pushes, L, alt["fair"], best.line, delta, cm["c"], sig["total"])
                            pa = s_["over_win"] if side == "over" else s_["under_win"]
                        else:
                            s_ = moneyline_posterior(alt["fair"], pmh, cm["c"], pushes.ml_tie)
                            pa = s_["home_win"] if side == "home" else s_["away_win"]
                        ev_devig[meth] = float(mk.ev_per_unit(pa, ppush, best.odds))
                c_cons = max(cm["lo10"], 0.0)
                ev_cons, pw_cons, _ = ev_of(side, best, delta, c_cons, pmh)
                # ---- uncertainty interval: c over its 90% CI and the hyperparameter variants
                pts = [ev_of(side, best, delta, cm["lo05"], pmh)[1], ev_of(side, best, delta, cm["hi95"], pmh)[1]]
                ev_var = {}
                for v in preds:
                    if market == "moneyline":
                        e, p_, _ = ev_of(side, best, delta, cm["c"], preds[v].loc[i, "p_home_win_model"])
                    else:
                        e, p_, _ = ev_of(side, best, v_delta[v], info_hat[v][market], pmh)
                    ev_var[v] = float(e)
                    pts.append(p_)
                p_lo, p_hi = float(min(pts + [pw])), float(max(pts + [pw]))
                d_dec = float(mk.american_to_decimal(best.odds))
                ev_lo, ev_hi = p_lo * d_dec - (1 - ppush), p_hi * d_dec - (1 - ppush)
                share = float(np.mean([e > 0 for e in ev_var.values()]))
                # ---- prices
                p_implied = float(mk.implied_prob(best.odds))
                p_be = mk.breakeven_win_prob(best.odds, ppush)
                min_g4 = mk.min_american_for_ev(pw, ppush, MIN_EV)
                min_g5 = mk.min_american_for_ev(pw_cons, ppush, 0.0)
                need = [x for x in (min_g4, min_g5) if x is not None]
                min_ok = None
                if len(need) == 2:
                    d_need = max(mk.american_to_decimal(x) for x in need)
                    min_ok = mk.decimal_to_american(d_need)
                price_gap_pp = None if min_ok is None else 100 * (p_implied - float(mk.implied_prob(min_ok)))
                # ---- sensitivities
                eps = 0.02
                dev_dc = (ev_of(side, best, delta, cm["c"] + eps, pmh)[0] - ev_of(side, best, delta, cm["c"] - eps, pmh)[0]) / (2 * eps)
                pp_to_qualify = 100 * max(0.0, MIN_EV - ev_hat) / d_dec
                be = None
                if market != "moneyline":
                    be = breakeven_delta(lambda dd: ev_of(side, best, dd, cm["c"])[0], -40, 40)
                sign = 1 if k == 0 else -1
                # ---- raw model view (diagnostic only)
                if market == "spread":
                    raw_p = r.p_home_cover_model if side == "home" else 1 - r.p_home_cover_model - r.p_spread_push_model
                    raw_push = r.p_spread_push_model
                    raw_rng = [preds[v].loc[i, "p_home_cover_model"] if side == "home" else
                               1 - preds[v].loc[i, "p_home_cover_model"] - preds[v].loc[i, "p_spread_push_model"] for v in preds]
                    selection = f"{r[f'{side}_team']} {(-best.line if side == 'home' else best.line):+g}"
                elif market == "total":
                    raw_p = r.p_over_model if side == "over" else 1 - r.p_over_model - r.p_total_push_model
                    raw_push = r.p_total_push_model
                    raw_rng = [preds[v].loc[i, "p_over_model"] if side == "over" else
                               1 - preds[v].loc[i, "p_over_model"] - preds[v].loc[i, "p_total_push_model"] for v in preds]
                    selection = f"{side.title()} {best.line:g}"
                else:
                    raw_p = r.p_home_win_model if side == "home" else 1 - r.p_home_win_model
                    raw_push = 0.0
                    raw_rng = [preds[v].loc[i, "p_home_win_model"] if side == "home" else 1 - preds[v].loc[i, "p_home_win_model"] for v in preds]
                    selection = f"{r[f'{side}_team']} ML"

                # ---- checks -> reasons
                reasons = list(data_fail)
                adv = list(adv_game)
                price = list(price_game)
                notes = list(notes_game)
                if not bool(best.verified):
                    price.append(dict(code="PRICE_UNVERIFIED", detail=f"best quote from {best.source} is not a live operator quote"))
                if bool(getattr(best, "stale", False)):
                    price.append(dict(code="PRICE_STALE", detail="; ".join(best.quality_flags)))
                if cn["n_verified_operators"] < MIN_INDEPENDENT_OPERATORS:
                    price.append(dict(code="PRICE_INSUFFICIENT_OPERATORS",
                                      detail=f"{cn['n_verified_operators']} independent verified operator group(s): {cn['groups']}"))
                if fam_disagree:
                    reasons.append(dict(code="MODEL_FAMILIES_DISAGREE", detail=f"EPA-only Δ {fe:+.1f} vs points-only Δ {fpts:+.1f}"))
                if abs(delta) > EXTREME_DISAGREE_SD * sd_dis[market]:
                    adv.append(dict(code="EXTREME_DISAGREEMENT", detail=f"|Δ|={abs(delta):.1f} > {EXTREME_DISAGREE_SD}×sd({sd_dis[market]:.1f})"))
                if market in ("spread", "total") and "open_line" in mq:
                    oq = mq[(mq.side == sides[0]) & mq.open_line.notna()]
                    if len(oq):
                        move = float(oq.line.iloc[-1] - oq.open_line.iloc[-1])
                        if abs(move) >= MOVE_AGAINST_PTS and move * sign < 0 and sign * delta > 0:
                            adv.append(dict(code="MARKET_MOVED_AGAINST", detail=f"line moved {move:+.1f} since open, away from this side"))
                        elif abs(move) >= 1.5:
                            notes.append(dict(code="LINE_MOVE", detail=f"line moved {move:+.1f} since open"))
                if cn.get("fair_source") != "sharp":
                    notes.append(dict(code="NO_SHARP_ANCHOR", detail="fair price is a median of retail operators"))
                if market == "total" and r.outdoor == 1:
                    notes.append(dict(code="WEATHER_UNKNOWN", detail="outdoor game; wind/precipitation not modelled"))
                if cn.get("fair_dispersion") is not None and cn["fair_dispersion"] > 0.02:
                    notes.append(dict(code="OPERATORS_DISAGREE", detail=f"sd of operator fair prices {cn['fair_dispersion']:.3f}"))
                if ev_hat < 0:
                    reasons.append(dict(code="NEGATIVE_EV", detail=f"posterior EV {ev_hat:+.2%}"))
                elif ev_hat < MIN_EV:
                    reasons.append(dict(code="EV_BELOW_THRESHOLD", detail=f"posterior EV {ev_hat:+.2%} < {MIN_EV:.0%}"))
                if ev_cons <= 0:
                    reasons.append(dict(code="EDGE_WITHIN_MODEL_UNCERTAINTY", detail=f"EV {ev_cons:+.2%} at conservative c={c_cons:.3f}"))
                if share < VARIANT_PASS_SHARE:
                    reasons.append(dict(code="NOT_ROBUST_TO_PARAMETERS", detail=f"EV>0 in {share:.0%} of variants"))
                reasons += price + adv
                gates = dict(
                    G1_price=not price,
                    G2_data=not data_fail,
                    G3_agreement=not fam_disagree,
                    G4_positive_ev=ev_hat >= MIN_EV,
                    G5a_uncertainty=ev_cons > 0,
                    G5b_robustness=share >= VARIANT_PASS_SHARE,
                    G6_adversarial=not adv,
                )
                gates["G5_robust"] = gates["G5a_uncertainty"] and gates["G5b_robustness"]
                primary, secondary = attribute(reasons)
                status = "RECOMMENDED" if primary is None else (
                    "WATCHLIST" if (gates["G4_positive_ev"] and gates["G2_data"]) else "REJECTED")
                fpi = None if ectx is None or ectx.fpi_home_win is None or pd.isna(ectx.fpi_home_win) else float(ectx.fpi_home_win)
                cands.append(dict(
                    record_type="prediction", model_version=MODEL_VERSION, game_id=r.game_id, season=int(r.season),
                    week=int(r.week), kickoff_utc=r.kick_utc.isoformat(), matchup=f"{r.away_team} @ {r.home_team}",
                    home_qb=r.home_qb_name, away_qb=r.away_qb_name, pred_margin=float(r.pred_margin),
                    pred_total=float(r.pred_total), market=market, side=side, selection=selection,
                    book=f"{best.source}|{best.book}", operator=best.operator, odds=float(best.odds),
                    line=None if best.line is None or pd.isna(best.line) else float(best.line),
                    price_verified=bool(best.verified), quote_fetched_utc=best.fetched_utc,
                    quote_quality_flags=list(getattr(best, "quality_flags", []) or []),
                    consensus_line=None if L is None else float(L), operators=cn["operators"], operator_groups=cn["groups"],
                    n_independent_operators=cn["n_independent_operators"], fair_source=cn["fair_source"],
                    # probabilities
                    p_model_raw=float(raw_p), p_model_raw_range=[float(min(raw_rng)), float(max(raw_rng))],
                    ev_model_raw=float(mk.ev_per_unit(float(np.clip(raw_p, 0, 1 - raw_push)), raw_push, best.odds)),
                    p_market_implied=p_implied,
                    p_novig=float(cn["fair"] if k == 0 else 1 - cn["fair"]),
                    p_novig_win_at_bet_line=float(pw_mkt),
                    consensus_fair=float(cn["fair"] if k == 0 else 1 - cn["fair"]),
                    p_posterior_win=float(pw), p_push=float(ppush), p_posterior_interval=[p_lo, p_hi],
                    p_posterior_conservative=float(pw_cons), p_breakeven=float(p_be),
                    prob_margin_pp=float(100 * (pw - p_be)),
                    # value
                    ev_posterior=float(ev_hat), ev_market_only=float(ev_mkt), ev_model_component=float(ev_hat - ev_mkt),
                    ev_interval=[float(ev_lo), float(ev_hi)], ev_conservative=float(ev_cons),
                    min_odds_for_g4=_am(min_g4), min_odds_for_g5=_am(min_g5), min_acceptable_odds=_am(min_ok),
                    price_gap_pp=None if price_gap_pp is None else float(price_gap_pp),
                    # sensitivities
                    ev_per_pp=d_dec / 100, pp_to_qualify=float(pp_to_qualify), ev_dc=float(dev_dc),
                    ev_by_variant=ev_var, ev_by_devig_method=ev_devig, ev_variant_range=[min(ev_var.values()), max(ev_var.values())],
                    variant_pass_share=share, disagreement=float(sign * delta),
                    breakeven_disagreement=None if be is None else float(sign * be),
                    disagreement_decompressed=(float(sign * (delta - np.polyval(comp_beta, L))) if market == "spread" else None),
                    family_disagreement=dict(epa=float(sign * fe), pts=float(sign * fpts)),
                    c_used=float(cm["c"]), c_conservative=float(c_cons),
                    fpi_home_win_shadow=fpi,
                    # verdict
                    gates=gates, status=status, primary_reason=primary, secondary_reasons=secondary,
                    flags=([dict(code=x["code"], blocking=True, detail=x["detail"]) for x in adv + price]
                           + [dict(code=x["code"], blocking=False, detail=x["detail"]) for x in notes]),
                    data_fingerprint=fp,
                ))
    cdf = pd.DataFrame(cands)
    if hypotheses and len(cdf):
        cdf = add_hypothesis_tags(cdf)
    meta = dict(run_utc=now.isoformat(timespec="seconds"), model_version=MODEL_VERSION, params=dataclasses.asdict(P),
                info_test=info, info_hat_by_variant=info_hat, compression_beta=[float(x) for x in comp_beta], sd_disagreement=sd_dis, current_week=current_week,
                last_pbp_week=last_pbp_week, data_fingerprint=fp, score_mismatch=score_mismatch,
                quote_sources=sorted(quotes.source.unique().tolist()), any_verified_quotes=bool(quotes.verified.any()),
                quote_timestamps=ts_report, dropped_invalid_quotes=quotes.attrs.get("dropped_invalid", 0),
                thresholds=dict(MIN_EV=MIN_EV, VARIANT_PASS_SHARE=VARIANT_PASS_SHARE, MIN_INDEPENDENT_OPERATORS=MIN_INDEPENDENT_OPERATORS,
                                EXTREME_DISAGREE_SD=EXTREME_DISAGREE_SD, INCONSISTENCY_Z=INCONSISTENCY_Z, MOVE_AGAINST_PTS=MOVE_AGAINST_PTS),
                n_candidates=len(cdf), source_status=source_status or [],
                n_model_outputs=len(mo_recs),
                availability_summary=pd.Series([a["status"] for a in avail]).value_counts().to_dict() if avail else {},
                availability=avail)
    if log:
        ledger.append([dict(record_type="scan_meta", **meta)] + cdf.to_dict("records") + mo_recs)
        if avail:
            ledger.append(avail, path=lines.path_for(season))
    return meta, cdf


HYPOTHESES = {
    "H1_2026_unproven_qb": ("In 2026 games with an unproven QB (<250 career dropbacks), the model's spread "
                            "disagreement is informative (c >= 0.5). Found in-sample (31 games, c=2.15±0.59) "
                            "vs 2018-25 c=0.05 (n=558): likely noise; tracked prospectively, never bet on until confirmed."),
    "H2_large_disagreement": ("When |model - market| >= 5 points on the spread, the model side covers > 52.4%. "
                              "2018-26: 55.4% for |Δ|>=6 (n=101, ~1.1σ): tracked prospectively."),
    "H3_early_lean_clv": ("The model's lean against EARLY-week lines (first scan of the week) earns positive CLV to close. "
                          "Measured from first-scan records only."),
    "H4_fpi_shadow": ("ESPN FPI (external, market-free) adds information beyond the market. Logged as a shadow "
                      "opinion on every candidate since v1.1; validated prospectively before any use in gates."),
    "H5_epa_side_when_families_split": ("When the EPA-only and points-only families disagree on the spread side, the EPA side "
                                        "covers > 52.4%. Found 2026-12-17 in walk-forward 2018-26: 53.3% (n=765, se 1.8%), c "
                                        "+0.51 when split vs +0.05 when they agree; joint coefficients EPA +0.21, points -0.14. "
                                        "Exploratory (many slices examined). PRE-REGISTERED 2026-12-17 21:51 UTC as "
                                        "EDGE-PREREG-H5H6-v1 (theta5 = c_D - c_A > 0); evaluated only by edge.prereg on "
                                        "post-freeze games. Tag is informational; no gate uses it."),
    "H6_decompressed_disagreement": ("Removing the part of the spread disagreement explained by the line (the model "
                                     "compresses spreads, slope 0.86) raises the information slope: walk-forward c 0.15 vs "
                                     "0.08 on the same games, both CIs include 0. Tagged when the de-compressed lean >= 1 pt. "
                                     "PRE-REGISTERED as EDGE-PREREG-H5H6-v1 (theta6 with the frozen C2 map); "
                                     "informational only."),
}


def add_hypothesis_tags(cdf: pd.DataFrame) -> pd.DataFrame:
    def tags(r):
        t = []
        codes = {x["code"] for x in ([r["primary_reason"]] if r["primary_reason"] else []) + list(r["secondary_reasons"])}
        if r["market"] == "spread" and r["disagreement"] > 0:
            if "UNPROVEN_QB" in codes:
                t.append("H1_2026_unproven_qb")
            if r["disagreement"] >= 5:
                t.append("H2_large_disagreement")
        if r.get("fpi_home_win_shadow") is not None and r["market"] == "moneyline":
            t.append("H4_fpi_shadow")
        fd = r.get("family_disagreement")
        if r["market"] == "spread" and isinstance(fd, dict) and fd["epa"] > 0 and fd["pts"] < 0:
            t.append("H5_epa_side_when_families_split")
        dd = r.get("disagreement_decompressed")
        if r["market"] == "spread" and dd is not None and not pd.isna(dd) and dd >= 1:
            t.append("H6_decompressed_disagreement")
        return t
    cdf = cdf.copy()
    cdf["hypotheses"] = cdf.apply(tags, axis=1)
    return cdf


def live_quotes(games: pd.DataFrame, season: int, weeks) -> tuple[pd.DataFrame | None, list[dict]]:
    """Pull every reachable operator.  Returns (quotes or None, per-source status)."""
    status = []
    parts = []
    e = odds.from_espn(games, season, weeks)
    status.append(dict(source="espn", ok=len(e) > 0, quotes=len(e), operators=sorted(e.operator.unique().tolist()) if len(e) else []))
    parts.append(e)
    oa, st = odds.from_the_odds_api(games)
    status.append(st)
    parts.append(oa)
    parts = [p for p in parts if len(p)]
    return (pd.concat(parts, ignore_index=True) if parts else None), status


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--log", action="store_true", help="append all evaluated candidates to the ledger")
    ap.add_argument("--live", action="store_true", help="pull live quotes from every reachable operator feed")
    ap.add_argument("--context", action="store_true", help="pull ESPN injuries + FPI shadow projections")
    ap.add_argument("--out", default=str(ROOT / "reports" / "latest_scan.json"))
    a = ap.parse_args()
    q, ctx, hist, src_status = None, None, None, []
    if a.live:
        g, _ = prepare(2026, refresh=a.refresh)
        up = g[g.result.isna() & g.spread_line.notna()]
        weeks = sorted(up.week.unique())
        q, src_status = live_quotes(g, 2026, weeks)
        if q is not None:
            n = lines.record(q, 2026)
            print(f"[scan] recorded {n} quotes to line history")
            hist = lines.load(2026)
        else:
            print("[scan] no live quotes retrieved; falling back to unverified snapshot")
        if a.context:
            ctx = odds.espn_context(2026, weeks)
    meta, df = run(refresh=a.refresh, log=a.log, quotes=q, context=ctx, line_history=hist, source_status=src_status)
    Path(a.out).write_text(json.dumps(dict(meta=meta, candidates=df.to_dict("records")), indent=1, default=str))
    print(json.dumps({k: meta[k] for k in ("run_utc", "current_week", "n_candidates", "quote_sources")}, indent=1))
    print(df.status.value_counts().to_string())
    print(pd.Series([r["category"] for r in df.primary_reason if r]).value_counts().to_string())
