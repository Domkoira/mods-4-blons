"""Model validation report: family independence, calibration, Brier / log loss, out-of-sample
accuracy, disagreement patterns, performance by market and price range, push-table calibration
and drift.  Everything is walk-forward: every prediction, stage-2 map, family model, information
slope c and push table used for season S is fit on data before S.

    python -m edge.model_validation      ->  reports/model_validation.md, reports/diagnostics/model_validation.json
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
from scipy.special import logit, expit
from sklearn.linear_model import LinearRegression

from . import backtest as bt, market as mk, settlement as st
from .model import KeyNumberDist, build_dists
from .pipeline import prepare, walk_forward_features, stage2_predictions
from .posterior import PushTables, _cover_nopush
from .scan import FAMILIES, load_params, data_fingerprint

ROOT = Path(__file__).resolve().parent.parent
FIRST_TEST = 2018
EPS = 1e-6


# ---------------------------------------------------------------- helpers
def metrics(p, y):
    p, y = np.clip(np.asarray(p, float), EPS, 1 - EPS), np.asarray(y, float)
    q = pd.qcut(p, 10, labels=False, duplicates="drop")
    ece = float(sum((q == b).mean() * abs(p[q == b].mean() - y[q == b].mean()) for b in np.unique(q)))
    a, b = calib_logistic(p, y)
    return dict(n=int(len(y)), brier=float(np.mean((p - y) ** 2)),
                logloss=float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))),
                ece=ece, calib_intercept=a, calib_slope=b, accuracy=float(np.mean((p > 0.5) == (y == 1))),
                mean_p=float(p.mean()), base_rate=float(y.mean()))


def calib_logistic(p, y, iters=30):
    """y ~ Bernoulli(expit(a + b*logit(p))): slope 1 / intercept 0 = calibrated; slope < 1 = overconfident."""
    x = logit(np.clip(p, EPS, 1 - EPS))
    X = np.column_stack([np.ones_like(x), x])
    beta = np.array([0.0, 1.0])
    for _ in range(iters):
        mu = expit(X @ beta)
        W = mu * (1 - mu) + 1e-9
        beta = beta + np.linalg.solve(X.T @ (X * W[:, None]), X.T @ (y - mu))
    return float(beta[0]), float(beta[1])


def cluster_boot(fn, d: pd.DataFrame, n_boot=1000, seed=11):
    """Week-clustered bootstrap of a statistic fn(sub_df) -> float."""
    rng = np.random.default_rng(seed)
    cl = (d.season.astype(str) + "-" + d.week.astype(str)).values
    groups = pd.Series(np.arange(len(d))).groupby(cl).apply(list).tolist()
    est = fn(d)
    bs = []
    for _ in range(n_boot):
        idx = np.concatenate([groups[i] for i in rng.integers(0, len(groups), len(groups))])
        bs.append(fn(d.iloc[idx]))
    bs = np.array(bs)
    return dict(est=float(est), lo05=float(np.quantile(bs, .05)), hi95=float(np.quantile(bs, .95)), se=float(bs.std()))


def slope(d, x, y):
    return float(np.polyfit(d[x], d[y], 1)[0]) if len(d) > 2 else np.nan


def family_walkforward(df: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame(index=df.index)
    for market, fams in FAMILIES.items():
        ycol = "result" if market == "spread" else "total"
        for fam, feats in fams.items():
            col = f"{market}_{fam}"
            out[col] = np.nan
            ok = df[feats].notna().all(axis=1)
            for S in sorted(df.season.unique()):
                tr = df[(df.season < S) & df[ycol].notna() & (df.game_type == "REG") & ok]
                te = df[(df.season == S) & ok]
                if len(tr) < 200 or te.empty:
                    continue
                out.loc[te.index, col] = LinearRegression().fit(tr[feats], tr[ycol]).predict(te[feats])
    return out


def expanding_c(d: pd.DataFrame, x: str, y: str) -> pd.Series:
    """c for season S estimated on test seasons FIRST_TEST..S-1 (NaN for the first)."""
    out = pd.Series(np.nan, index=d.index)
    for S in sorted(d.season.unique()):
        prior = d[(d.season < S) & (d.season >= FIRST_TEST)]
        if len(prior) > 100:
            out[d.season == S] = slope(prior, x, y)
    return out


def expanding_c_ml(d: pd.DataFrame) -> pd.Series:
    out = pd.Series(np.nan, index=d.index)
    for S in sorted(d.season.unique()):
        prior = d[(d.season < S) & (d.season >= FIRST_TEST)]
        if len(prior) > 100:
            off = logit(np.clip(prior.p_mkt_ml.to_numpy(float), .01, .99))
            x = logit(np.clip(prior.p_model_ml.to_numpy(float), .01, .99)) - off
            out[d.season == S] = bt._logit_offset_slope(x, prior.y_ml.to_numpy(float), off)
    return out


def pnl_side(win, push, odds):
    return np.where(push, 0.0, np.where(win, mk.american_to_decimal(odds) - 1.0, -1.0))


# ---------------------------------------------------------------- main build
def build():
    P = load_params()
    fp = data_fingerprint()
    games, pbp = prepare()
    games_all = pd.read_csv(Path(__import__("edge.data", fromlist=["DATA_DIR"]).DATA_DIR) / "games.csv")
    mdist, tdist = build_dists(games)
    df = stage2_predictions(walk_forward_features(games, pbp, P, data_tag=fp["games_csv_sha"] + fp["pbp_2026_sha"]))
    df = bt.add_model_probs(df, mdist, tdist)
    fam = family_walkforward(df)
    df = df.join(fam)
    d = df[df.result.notna() & df.pred_margin.notna() & (df.season >= FIRST_TEST)
           & df.spread_line.notna() & df.home_spread_odds.notna() & df.total_line.notna()].copy()
    d = d[d[list(fam.columns)].notna().all(axis=1)]
    R = dict(meta=dict(n_games=int(len(d)), seasons=[int(d.season.min()), int(d.season.max())], params=json.loads((ROOT / "params.json").read_text()),
                       data_fingerprint=fp, note="walk-forward; closing lines from nflverse games.csv"))

    # ------------------------------------------------ deviations from the market
    d["dev_comb_s"] = d.pred_margin - d.spread_line
    d["dev_epa_s"] = d.spread_epa - d.spread_line
    d["dev_pts_s"] = d.spread_pts - d.spread_line
    d["y_s"] = d.result - d.spread_line
    d["dev_comb_t"] = d.pred_total - d.total_line
    d["dev_epa_t"] = d.total_epa - d.total_line
    d["dev_pts_t"] = d.total_pts - d.total_line
    d["y_t"] = d.total - d.total_line

    # ------------------------------------------------ 1. independence of the two families
    ind = {}
    for m, sfx, ycol in (("spread", "s", "result"), ("total", "t", "total")):
        e, p, c = d[f"dev_epa_{sfx}"], d[f"dev_pts_{sfx}"], d[f"dev_comb_{sfx}"]
        rho = float(np.corrcoef(e, p)[0, 1])
        agree = np.sign(e) == np.sign(p)
        X = np.column_stack([np.ones(len(d)), e, p])
        b = np.linalg.lstsq(X, d[f"y_{sfx}"], rcond=None)[0]
        joint = {k: cluster_boot(lambda s, j=j: float(np.linalg.lstsq(np.column_stack([np.ones(len(s)), s[f"dev_epa_{sfx}"], s[f"dev_pts_{sfx}"]]),
                                                                       s[f"y_{sfx}"], rcond=None)[0][j]), d, 500)
                 for k, j in (("b_epa", 1), ("b_pts", 2))}
        ind[m] = dict(
            corr_predictions=float(np.corrcoef(d[f"{m}_epa"], d[f"{m}_pts"])[0, 1]),
            corr_deviation_from_market=rho,
            corr_errors=float(np.corrcoef(d[ycol] - d[f"{m}_epa"], d[ycol] - d[f"{m}_pts"])[0, 1]),
            corr_combined_with_epa=float(np.corrcoef(c, e)[0, 1]), corr_combined_with_pts=float(np.corrcoef(c, p)[0, 1]),
            agreement_rate=float(agree.mean()),
            agreement_if_independent=0.5,
            agreement_implied_by_corr=float(0.5 + np.arcsin(rho) / np.pi),
            c_epa_only=cluster_boot(lambda s: slope(s, f"dev_epa_{sfx}", f"y_{sfx}"), d, 500),
            c_pts_only=cluster_boot(lambda s: slope(s, f"dev_pts_{sfx}", f"y_{sfx}"), d, 500),
            c_combined=cluster_boot(lambda s: slope(s, f"dev_comb_{sfx}", f"y_{sfx}"), d, 500),
            c_combined_when_agree=cluster_boot(lambda s: slope(s, f"dev_comb_{sfx}", f"y_{sfx}"), d[agree.values], 500),
            c_combined_when_disagree=cluster_boot(lambda s: slope(s, f"dev_comb_{sfx}", f"y_{sfx}"), d[~agree.values], 500),
            n_agree=int(agree.sum()), n_disagree=int((~agree).sum()), joint_regression=joint,
        )
    R["independence"] = ind

    # ------------------------------------------------ 2. probabilities: calibration, Brier, log loss
    sig = d.sigma_margin.fillna(d.y_s.std())
    sigt = d.sigma_total.fillna(d.y_t.std())
    d["c_wf_s"] = expanding_c(d, "dev_comb_s", "y_s")
    d["c_wf_t"] = expanding_c(d, "dev_comb_t", "y_t")
    # spread: P(home covers | no push)
    d["p_mkt_s"] = [mk.devig_power(h, a) for h, a in zip(d.home_spread_odds, d.away_spread_odds)]
    d["p_model_s"] = d.p_home_cover_model / (1 - d.p_spread_push_model)
    cov = lambda dist, mu, s, L: _cover_nopush(dist, mu, s, L)
    d["p_epa_s"] = [cov(mdist, mu, s, L) for mu, s, L in zip(d.spread_epa, sig, d.spread_line)]
    d["p_pts_s"] = [cov(mdist, mu, s, L) for mu, s, L in zip(d.spread_pts, sig, d.spread_line)]
    d["p_post_s"] = [np.clip(f + cov(mdist, L + c * dv, s, L) - cov(mdist, L, s, L), .01, .99) if pd.notna(c) else np.nan
                     for f, L, c, dv, s in zip(d.p_mkt_s, d.spread_line, d.c_wf_s, d.dev_comb_s, sig)]
    # totals: P(over | no push)
    d["p_mkt_t"] = [mk.devig_power(o, u) for o, u in zip(d.over_odds, d.under_odds)]
    d["p_model_t"] = d.p_over_model / (1 - d.p_total_push_model)
    d["p_epa_t"] = [cov(tdist, mu, s, L) for mu, s, L in zip(d.total_epa, sigt, d.total_line)]
    d["p_pts_t"] = [cov(tdist, mu, s, L) for mu, s, L in zip(d.total_pts, sigt, d.total_line)]
    d["p_post_t"] = [np.clip(f + cov(tdist, L + c * dv, s, L) - cov(tdist, L, s, L), .01, .99) if pd.notna(c) else np.nan
                     for f, L, c, dv, s in zip(d.p_mkt_t, d.total_line, d.c_wf_t, d.dev_comb_t, sigt)]
    # moneyline: P(home wins | no tie)
    d["p_mkt_ml"] = [mk.devig_power(h, a) for h, a in zip(d.home_moneyline, d.away_moneyline)]
    d["p_model_ml"] = d.p_home_win_model
    d["p_epa_ml"] = [cov(mdist, mu, s, 0.0) for mu, s in zip(d.spread_epa, sig)]
    d["p_pts_ml"] = [cov(mdist, mu, s, 0.0) for mu, s in zip(d.spread_pts, sig)]
    d["y_ml"] = (d.result > 0).astype(int)
    d["c_wf_ml"] = expanding_c_ml(d[d.result != 0]).reindex(d.index)
    lm = logit(np.clip(d.p_mkt_ml, .005, .995))
    d["p_post_ml"] = np.where(d.c_wf_ml.notna(), expit(lm + d.c_wf_ml * (logit(np.clip(d.p_model_ml, .005, .995)) - lm)), np.nan)

    probs = {}
    for m, y, keep in (("spread", (d.result > d.spread_line).astype(int), d.result != d.spread_line),
                       ("total", (d.total > d.total_line).astype(int), d.total != d.total_line),
                       ("moneyline", d.y_ml, d.result != 0)):
        k = {"spread": "s", "total": "t", "moneyline": "ml"}[m]
        sub = keep & d[f"p_post_{k}"].notna()          # same games for every predictor (posterior needs prior c)
        probs[m] = {name: metrics(d.loc[sub, f"p_{name}_{k}"], y[sub]) for name in ("mkt", "model", "epa", "pts", "post")}
        for name in ("model", "epa", "pts", "post"):
            probs[m][name]["brier_skill_vs_market"] = 1 - probs[m][name]["brier"] / probs[m]["mkt"]["brier"]
            probs[m][name]["logloss_diff_vs_market"] = probs[m][name]["logloss"] - probs[m]["mkt"]["logloss"]
        probs[m]["_seasons"] = [int(d.loc[sub, "season"].min()), int(d.loc[sub, "season"].max())]
    R["probabilities"] = probs

    # calibration tables (deciles) for the record
    cal = {}
    for m, k, y, keep in (("spread", "s", (d.result > d.spread_line).astype(int), d.result != d.spread_line),
                          ("moneyline", "ml", d.y_ml, d.result != 0)):
        sub = keep & d[f"p_post_{k}"].notna()
        cal[m] = {name: bt.calibration_table(d.loc[sub, f"p_{name}_{k}"], y[sub]).reset_index().to_dict("records")
                  for name in ("mkt", "model", "post")}
    R["calibration_tables"] = json.loads(json.dumps(cal, default=str))

    # ------------------------------------------------ 3. point accuracy and straight-up / ATS
    acc = {}
    for m, ycol, line, preds in (("spread", "result", "spread_line", ("pred_margin", "spread_epa", "spread_pts")),
                                 ("total", "total", "total_line", ("pred_total", "total_epa", "total_pts"))):
        a = {"market": dict(rmse=float(np.sqrt(((d[ycol] - d[line]) ** 2).mean())), mae=float((d[ycol] - d[line]).abs().mean()))}
        for pcol in preds:
            a[pcol] = dict(rmse=float(np.sqrt(((d[ycol] - d[pcol]) ** 2).mean())), mae=float((d[ycol] - d[pcol]).abs().mean()))
            np_ = d[ycol] != d[line]
            side = np.sign(d[pcol] - d[line])
            a[pcol]["ats_hit_rate"] = float((np.sign(d.loc[np_, ycol] - d.loc[np_, line]) == side[np_]).mean())
        acc[m] = a
    nt = d.result != 0
    acc["straight_up"] = dict(market=float(((d.spread_line > 0) == (d.result > 0))[nt & (d.spread_line != 0)].mean()),
                              model=float(((d.pred_margin > 0) == (d.result > 0))[nt].mean()))
    both = (np.sign(d.dev_epa_s) == np.sign(d.dev_pts_s)) & (d.result != d.spread_line)
    acc["spread"]["ats_hit_rate_families_agree"] = float((np.sign(d.y_s) == np.sign(d.dev_comb_s))[both].mean())
    acc["spread"]["n_families_agree"] = int(both.sum())
    R["accuracy"] = acc

    # ------------------------------------------------ 4. raw-model side by market and price/line band
    bands = {}
    s = d[d.result != d.spread_line].copy()
    s["home_side"] = s.dev_comb_s > 0
    s["win"] = (s.y_s > 0) == s.home_side
    s["odds"] = np.where(s.home_side, s.home_spread_odds, s.away_spread_odds)
    s["pnl"] = pnl_side(s.win, False, s.odds)
    s["absdev"] = pd.cut(s.dev_comb_s.abs(), [0, 1, 2, 3, 5, 100], right=False)
    s["lineband"] = pd.cut(s.spread_line.abs(), [-0.1, 3, 7, 10, 60], labels=["0-3", "3.5-7", "7.5-10", "10.5+"])
    s["fav_side"] = np.where(s.spread_line == 0, "pick", np.where(np.sign(s.spread_line) == np.sign(s.dev_comb_s), "favourite", "underdog"))
    agg = lambda g: pd.Series(dict(n=len(g), hit=g.win.mean(), roi=g.pnl.mean(), roi_se=g.pnl.std() / np.sqrt(max(len(g), 1)),
                                   c=slope(g, "dev_comb_s", "y_s")))
    bands["spread_by_abs_disagreement"] = s.groupby("absdev", observed=True).apply(agg).reset_index().astype({"absdev": str}).to_dict("records")
    bands["spread_by_line_band"] = s.groupby("lineband", observed=True).apply(agg).reset_index().astype({"lineband": str}).to_dict("records")
    bands["spread_by_fav_dog"] = s.groupby("fav_side").apply(agg).reset_index().to_dict("records")
    t = d[d.total != d.total_line].copy()
    t["over_side"] = t.dev_comb_t > 0
    t["win"] = (t.y_t > 0) == t.over_side
    t["pnl"] = pnl_side(t.win, False, np.where(t.over_side, t.over_odds, t.under_odds))
    t["absdev"] = pd.cut(t.dev_comb_t.abs(), [0, 1, 2, 3, 5, 100], right=False)
    t["side"] = np.where(t.over_side, "over", "under")
    aggt = lambda g: pd.Series(dict(n=len(g), hit=g.win.mean(), roi=g.pnl.mean(), roi_se=g.pnl.std() / np.sqrt(max(len(g), 1)),
                                    c=slope(g, "dev_comb_t", "y_t")))
    bands["total_by_abs_disagreement"] = t.groupby("absdev", observed=True).apply(aggt).reset_index().astype({"absdev": str}).to_dict("records")
    bands["total_by_side"] = t.groupby("side").apply(aggt).reset_index().to_dict("records")
    ml = d[d.result != 0].copy()
    ml["home_side"] = ml.p_model_ml > ml.p_mkt_ml
    ml["win"] = (ml.result > 0) == ml.home_side
    ml["odds"] = np.where(ml.home_side, ml.home_moneyline, ml.away_moneyline)
    ml["pnl"] = pnl_side(ml.win, False, ml.odds)
    ml["p_mkt_side"] = np.where(ml.home_side, ml.p_mkt_ml, 1 - ml.p_mkt_ml)
    ml["p_model_side"] = np.where(ml.home_side, ml.p_model_ml, 1 - ml.p_model_ml)
    ml["band"] = pd.cut(ml.odds, [-100000, -300, -150, 0, 150, 300, 100000], labels=["<=-300", "-300..-151", "-150..-100", "+100..+150", "+151..+300", ">+300"])
    aggm = lambda g: pd.Series(dict(n=len(g), win_rate=g.win.mean(), mean_p_market=g.p_mkt_side.mean(), mean_p_model=g.p_model_side.mean(),
                                    roi=g.pnl.mean(), roi_se=g.pnl.std() / np.sqrt(max(len(g), 1))))
    bands["moneyline_model_side_by_price_band"] = ml.groupby("band", observed=True).apply(aggm).reset_index().astype({"band": str}).to_dict("records")
    R["by_market_and_band"] = bands

    # ------------------------------------------------ 5. disagreement patterns
    pat = {}
    s2 = d.copy()
    s2["wk"] = pd.cut(s2.week, [0, 4, 9, 14, 30], labels=["1-4", "5-9", "10-14", "15+"])
    s2["qb_inexp"] = (s2.home_qb_inexp.fillna(0) + s2.away_qb_inexp.fillna(0)) > 0
    s2["model_likes"] = np.where(s2.dev_comb_s > 0, "home", "away")
    for name, key in (("week_bucket", "wk"), ("qb_inexperienced_in_game", "qb_inexp"), ("model_likes", "model_likes")):
        g = s2.groupby(key, observed=True)
        pat[name] = [dict(group=str(k), n=len(v), mean_dev=float(v.dev_comb_s.mean()), sd_dev=float(v.dev_comb_s.std()),
                          c=slope(v, "dev_comb_s", "y_s"), c_se=float(stats.linregress(v.dev_comb_s, v.y_s).stderr)) for k, v in g]
    comp = stats.linregress(d.spread_line, d.pred_margin)
    pat["compression"] = dict(slope_pred_on_line=float(comp.slope), se=float(comp.stderr),
                              corr_dev_with_line=float(np.corrcoef(d.dev_comb_s, d.spread_line)[0, 1]),
                              slope_outcome_on_line=float(stats.linregress(d.spread_line, d.result).slope))
    pat["home_bias"] = dict(mean_dev=float(d.dev_comb_s.mean()), mean_y=float(d.y_s.mean()),
                            share_model_likes_home=float((d.dev_comb_s > 0).mean()))
    R["disagreement_patterns"] = pat

    # ------------------------------------------------ 6. push tables out of sample
    pr = []
    ga = games_all[games_all.result.notna()]
    for S in range(FIRST_TEST, int(d.season.max()) + 1):
        hist = ga[ga.season < S]
        kd = KeyNumberDist(hist.result.values.astype(int), -70, 70, bw=3.0, symmetric=True)
        pt = PushTables(ga, max_season=S - 1)
        te = ga[(ga.season == S) & ga.spread_line.notna() & (ga.spread_line == ga.spread_line.round())]
        for r in te.itertuples():
            L = float(r.spread_line)
            pmf_p = float(kd.pmf(L, 12.7)[kd.ks == L].sum())
            signed = pt.spread_push(L, lambda: pmf_p)
            if abs(L) in pt.spread_abs.index:
                k_, n_ = pt.spread_abs.loc[abs(L)]
                pooled = float((k_ + 20 * pmf_p) / (n_ + 20))
            else:
                pooled = pmf_p
            pr.append(dict(season=S, line=L, push=int(r.result == L), signed=signed, pooled=pooled, pmf=pmf_p))
    pr = pd.DataFrame(pr)
    ll = lambda p, y: float(-np.mean(y * np.log(np.clip(p, EPS, 1)) + (1 - y) * np.log(np.clip(1 - p, EPS, 1))))
    push = dict(n=int(len(pr)), observed_rate=float(pr.push.mean()),
                **{f"{k}_logloss": ll(pr[k], pr.push) for k in ("signed", "pooled", "pmf")},
                **{f"{k}_brier": float(np.mean((pr[k] - pr.push) ** 2)) for k in ("signed", "pooled", "pmf")},
                **{f"{k}_mean": float(pr[k].mean()) for k in ("signed", "pooled", "pmf")})
    by = []
    for L in (3.0, -3.0, 7.0, -7.0, 6.0, -6.0, 10.0, -10.0, 4.0, -4.0, 1.0, -1.0):
        x = pr[pr.line == L]
        if len(x):
            by.append(dict(line=L, n=int(len(x)), observed=float(x.push.mean()), signed=float(x.signed.mean()),
                           pooled=float(x.pooled.mean()), pmf=float(x.pmf.mean())))
    push["by_line"] = by
    R["push_tables_oos"] = push

    # ------------------------------------------------ 7. c by period and drift
    per = {}
    for name, sub in (("2018-21", d[d.season <= 2021]), ("2022-26", d[d.season >= 2022]), ("2018-26", d)):
        it = bt.info_test(sub, n_boot=1000)
        per[name] = {m: {k: it[m][k] for k in ("c", "lo05", "lo10", "hi95", "n")} for m in it}
    R["c_by_period"] = per
    drift = []
    for S, g in d.groupby("season"):
        nt = g.result != g.spread_line
        drift.append(dict(season=int(S), n=len(g), rmse_model=float(np.sqrt(((g.result - g.pred_margin) ** 2).mean())),
                          rmse_market=float(np.sqrt(((g.result - g.spread_line) ** 2).mean())),
                          c_spread=slope(g, "dev_comb_s", "y_s"), c_total=slope(g, "dev_comb_t", "y_t"),
                          ats_model=float((np.sign(g.y_s) == np.sign(g.dev_comb_s))[nt].mean()),
                          corr_families=float(np.corrcoef(g.dev_epa_s, g.dev_pts_s)[0, 1])))
    R["drift_by_season"] = drift
    return R, d


# ---------------------------------------------------------------- report
def fmt_ci(x):
    return f"{x['est']:+.3f} [{x['lo05']:+.3f}, {x['hi95']:+.3f}]"


def render(R) -> str:
    L = ["# EDGE model validation report\n",
         f"Walk-forward, {R['meta']['n_games']} games, seasons {R['meta']['seasons'][0]}–{R['meta']['seasons'][1]}, against nflverse closing lines. "
         "Every prediction, stage-2 map, single-family model, information slope c and push table for season S is fit on data before S. "
         "Posterior probabilities use an expanding-window c, so they start one season later.\n"]
    I = R["independence"]
    L.append("## 1. Are the two model families independent?\n")
    L.append("G3 requires an **EPA-only** family and a **points-only** family to sit on the same side of the market. "
             "That check only adds information if the families are not near-copies of each other.\n")
    L.append("| | Spread | Total |\n|---|---|---|")
    rows = [("Correlation of predictions", "corr_predictions", "{:.3f}"), ("Correlation of deviations from the market", "corr_deviation_from_market", "{:.3f}"),
            ("Correlation of forecast errors", "corr_errors", "{:.3f}"), ("Same-side agreement rate", "agreement_rate", "{:.1%}"),
            ("Agreement implied by that correlation (bivariate normal)", "agreement_implied_by_corr", "{:.1%}"),
            ("Combined model's correlation with EPA family (deviation)", "corr_combined_with_epa", "{:.3f}"),
            ("Combined model's correlation with points family (deviation)", "corr_combined_with_pts", "{:.3f}")]
    for lab, k, f in rows:
        L.append(f"| {lab} | {f.format(I['spread'][k])} | {f.format(I['total'][k])} |")
    for lab, k in (("c, EPA-only family", "c_epa_only"), ("c, points-only family", "c_pts_only"), ("c, combined model", "c_combined"),
                   ("c, combined, families AGREE", "c_combined_when_agree"), ("c, combined, families DISAGREE", "c_combined_when_disagree")):
        L.append(f"| {lab} [90% CI] | {fmt_ci(I['spread'][k])} | {fmt_ci(I['total'][k])} |")
    L.append(f"| Joint regression: EPA coefficient | {fmt_ci(I['spread']['joint_regression']['b_epa'])} | {fmt_ci(I['total']['joint_regression']['b_epa'])} |")
    L.append(f"| Joint regression: points coefficient | {fmt_ci(I['spread']['joint_regression']['b_pts'])} | {fmt_ci(I['total']['joint_regression']['b_pts'])} |")
    L.append(f"| n agree / disagree | {I['spread']['n_agree']} / {I['spread']['n_disagree']} | {I['total']['n_agree']} / {I['total']['n_disagree']} |\n")

    Pr = R["probabilities"]
    L.append("## 2. Probability quality: calibration, Brier, log loss\n")
    L.append("Binary events conditional on no push / no tie, evaluated on the same games for every predictor. "
             "`mkt` = power de-vigged closing price; `model` = raw combined model; `epa`/`pts` = single families; "
             "`post` = the market-anchored posterior EDGE actually uses. Calibration slope < 1 means over-confident.\n")
    for m in ("spread", "total", "moneyline"):
        L.append(f"**{m}** (seasons {Pr[m]['_seasons'][0]}–{Pr[m]['_seasons'][1]})\n")
        L.append("| Predictor | n | Brier | Brier skill vs market | Log loss | Δ log loss vs market | ECE | Calib. slope | Calib. intercept | Accuracy |\n|---|---|---|---|---|---|---|---|---|---|")
        for name in ("mkt", "model", "epa", "pts", "post"):
            x = Pr[m][name]
            L.append(f"| {name} | {x['n']} | {x['brier']:.4f} | {x.get('brier_skill_vs_market', 0):+.2%} | {x['logloss']:.4f} | "
                     f"{x.get('logloss_diff_vs_market', 0):+.4f} | {x['ece']:.3f} | {x['calib_slope']:.2f} | {x['calib_intercept']:+.3f} | {x['accuracy']:.1%} |")
        L.append("")

    A = R["accuracy"]
    L.append("## 3. Out-of-sample accuracy\n")
    L.append("| Predictor | Margin RMSE | Margin MAE | ATS hit rate (vs close) | Total RMSE | Total MAE | O/U hit rate |\n|---|---|---|---|---|---|---|")
    L.append(f"| Market (closing line) | {A['spread']['market']['rmse']:.2f} | {A['spread']['market']['mae']:.2f} | — | {A['total']['market']['rmse']:.2f} | {A['total']['market']['mae']:.2f} | — |")
    for a, b, lab in (("pred_margin", "pred_total", "Combined model"), ("spread_epa", "total_epa", "EPA-only family"), ("spread_pts", "total_pts", "Points-only family")):
        L.append(f"| {lab} | {A['spread'][a]['rmse']:.2f} | {A['spread'][a]['mae']:.2f} | {A['spread'][a]['ats_hit_rate']:.1%} | "
                 f"{A['total'][b]['rmse']:.2f} | {A['total'][b]['mae']:.2f} | {A['total'][b]['ats_hit_rate']:.1%} |")
    L.append(f"\nStraight-up winner: market {A['straight_up']['market']:.1%}, model {A['straight_up']['model']:.1%}. "
             f"ATS hit rate when both families agree: {A['spread']['ats_hit_rate_families_agree']:.1%} (n={A['spread']['n_families_agree']}). "
             "Break-even at −110 is 52.4%.\n")

    B = R["by_market_and_band"]
    L.append("## 4. Performance by market and price / line range (raw model side, flat stakes, closing prices)\n")

    def tab(rows, key, cols):
        out = ["| " + key + " | " + " | ".join(c[0] for c in cols) + " |", "|" + "---|" * (len(cols) + 1)]
        for r in rows:
            out.append(f"| {r[key]} | " + " | ".join(c[1].format(r[c[2]]) for c in cols) + " |")
        return out
    sc = [("n", "{:.0f}", "n"), ("hit", "{:.1%}", "hit"), ("ROI", "{:+.1%}", "roi"), ("ROI se", "{:.1%}", "roi_se"), ("c", "{:+.3f}", "c")]
    L.append("**Spread by |model − line|**\n"); L += tab(B["spread_by_abs_disagreement"], "absdev", sc); L.append("")
    L.append("**Spread by line band**\n"); L += tab(B["spread_by_line_band"], "lineband", sc); L.append("")
    L.append("**Spread: model on favourite vs underdog**\n"); L += tab(B["spread_by_fav_dog"], "fav_side", sc); L.append("")
    L.append("**Totals by |model − line|**\n"); L += tab(B["total_by_abs_disagreement"], "absdev", sc); L.append("")
    L.append("**Totals: model on over vs under**\n"); L += tab(B["total_by_side"], "side", sc); L.append("")
    L.append("**Moneyline: model-preferred side by price band**\n")
    L += tab(B["moneyline_model_side_by_price_band"], "band", [("n", "{:.0f}", "n"), ("win rate", "{:.1%}", "win_rate"),
             ("mean market p", "{:.1%}", "mean_p_market"), ("mean model p", "{:.1%}", "mean_p_model"), ("ROI", "{:+.1%}", "roi"), ("ROI se", "{:.1%}", "roi_se")])
    L.append("")

    D = R["disagreement_patterns"]
    L.append("## 5. Disagreement patterns (spread; Δ = model − closing line, home perspective)\n")
    for k in ("week_bucket", "qb_inexperienced_in_game", "model_likes"):
        L.append(f"**{k}**\n\n| Group | n | mean Δ | sd Δ | c | se(c) |\n|---|---|---|---|---|---|")
        L += [f"| {r['group']} | {r['n']} | {r['mean_dev']:+.2f} | {r['sd_dev']:.2f} | {r['c']:+.3f} | {r['c_se']:.3f} |" for r in D[k]]
        L.append("")
    c = D["compression"]
    L.append(f"Compression: regressing the model's margin on the closing line gives slope {c['slope_pred_on_line']:.3f} (se {c['se']:.3f}); "
             f"outcomes on the line give {c['slope_outcome_on_line']:.3f}. Correlation of Δ with the line: {c['corr_dev_with_line']:+.3f}. "
             f"Home bias: mean Δ {D['home_bias']['mean_dev']:+.2f} pts vs mean (result − line) {D['home_bias']['mean_y']:+.2f}; "
             f"model favours home in {D['home_bias']['share_model_likes_home']:.1%} of games.\n")

    Pu = R["push_tables_oos"]
    L.append("## 6. Push probabilities out of sample (integer closing spreads)\n")
    L.append(f"n = {Pu['n']}, observed push rate {Pu['observed_rate']:.2%}.\n")
    L.append("| Estimator | mean predicted | Brier | log loss |\n|---|---|---|---|")
    for k, lab in (("signed", "Signed-line table, shrunk (v1.1)"), ("pooled", "|line| table, shrunk (v1.0)"), ("pmf", "Key-number pmf only")):
        L.append(f"| {lab} | {Pu[k + '_mean']:.2%} | {Pu[k + '_brier']:.5f} | {Pu[k + '_logloss']:.5f} |")
    L.append("\n| Line (home margin) | n | observed | signed | pooled | pmf |\n|---|---|---|---|---|---|")
    L += [f"| {r['line']:+g} | {r['n']} | {r['observed']:.1%} | {r['signed']:.1%} | {r['pooled']:.1%} | {r['pmf']:.1%} |" for r in Pu["by_line"]]
    L.append("")

    L.append("## 7. Information slope by period and drift\n")
    L.append("| Period | c spread [90% CI] | c total [90% CI] | c ML [90% CI] |\n|---|---|---|---|")
    for p, v in R["c_by_period"].items():
        f = lambda m: f"{v[m]['c']:+.3f} [{v[m]['lo05']:+.3f}, {v[m]['hi95']:+.3f}]"
        L.append(f"| {p} | {f('spread')} | {f('total')} | {f('moneyline')} |")
    L.append("\n| Season | n | RMSE model | RMSE market | c spread | c total | ATS model | corr(families) |\n|---|---|---|---|---|---|---|---|")
    L += [f"| {r['season']} | {r['n']} | {r['rmse_model']:.2f} | {r['rmse_market']:.2f} | {r['c_spread']:+.3f} | {r['c_total']:+.3f} | {r['ats_model']:.1%} | {r['corr_families']:.2f} |"
          for r in R["drift_by_season"]]
    L.append("")
    return "\n".join(L)


def main():
    R, d = build()
    out = ROOT / "reports" / "diagnostics"
    out.mkdir(parents=True, exist_ok=True)
    (out / "model_validation.json").write_text(json.dumps(R, indent=1, default=float))
    md = render(R)
    (ROOT / "reports" / "model_validation.md").write_text(md + "\n")
    print(md)


if __name__ == "__main__":
    main()
