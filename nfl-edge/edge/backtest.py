"""Out-of-sample evaluation of the model *against the market*.

The central test (the "market information test"):
    (outcome - market_line) = a + c * (model_prediction - market_line) + e
c is the fraction of the model's disagreement with the market that turns out
to be real.  c ~ 0 means the model's disagreements are noise; c ~ 1 would mean
the market ignores everything the model knows.  The posterior used for betting is
    posterior = market_line + c_conservative * (model - market_line)
so an apparent edge only survives to the extent the model has *demonstrated*
information beyond the market, out of sample.

Lines in nflverse are closing lines, so c is measured against the sharpest
available price.  Information beyond an earlier (softer) line is at least this
large, so using c_close for mid-week prices is conservative.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.special import logit, expit

from . import market as mk


def _cluster_bootstrap_slope(x, y, clusters, n_boot=2000, seed=7, offset=None, logistic=False):
    rng = np.random.default_rng(seed)
    uniq = np.unique(clusters)
    idx_by = {c: np.where(clusters == c)[0] for c in uniq}
    slopes = []
    for _ in range(n_boot):
        pick = rng.choice(uniq, size=len(uniq), replace=True)
        ii = np.concatenate([idx_by[c] for c in pick])
        if logistic:
            slopes.append(_logit_offset_slope(x[ii], y[ii], offset[ii]))
        else:
            xb, yb = x[ii], y[ii]
            X = np.column_stack([np.ones_like(xb), xb])
            slopes.append(np.linalg.lstsq(X, yb, rcond=None)[0][1])
    return np.array(slopes)


def _logit_offset_slope(x, y, off, iters=25):
    """Logistic regression y ~ offset + a + c*x (Newton)."""
    beta = np.zeros(2)
    X = np.column_stack([np.ones_like(x), x])
    for _ in range(iters):
        p = expit(off + X @ beta)
        W = p * (1 - p)
        H = X.T @ (X * W[:, None]) + 1e-9 * np.eye(2)
        g = X.T @ (y - p)
        beta += np.linalg.solve(H, g)
    return beta[1]


def info_test(df: pd.DataFrame, n_boot=2000):
    """Returns slope estimates and bootstrap CIs for spread, total, moneyline."""
    out = {}
    d = df[df.result.notna() & df.pred_margin.notna() & df.spread_line.notna()].copy()
    cl = (d.season.astype(str) + "-" + d.week.astype(str)).values

    x = (d.pred_margin - d.spread_line).values
    y = (d.result - d.spread_line).values
    X = np.column_stack([np.ones_like(x), x])
    c = np.linalg.lstsq(X, y, rcond=None)[0][1]
    bs = _cluster_bootstrap_slope(x, y, cl, n_boot)
    out["spread"] = dict(c=float(c), lo05=float(np.quantile(bs, .05)), lo10=float(np.quantile(bs, .10)),
                         hi95=float(np.quantile(bs, .95)), n=int(len(d)), sd_disagree=float(x.std()),
                         resid_sd=float(np.std(y)))

    dt = d[d.total_line.notna()]
    clt = (dt.season.astype(str) + "-" + dt.week.astype(str)).values
    x = (dt.pred_total - dt.total_line).values
    y = (dt.total - dt.total_line).values
    X = np.column_stack([np.ones_like(x), x])
    c = np.linalg.lstsq(X, y, rcond=None)[0][1]
    bs = _cluster_bootstrap_slope(x, y, clt, n_boot)
    out["total"] = dict(c=float(c), lo05=float(np.quantile(bs, .05)), lo10=float(np.quantile(bs, .10)),
                        hi95=float(np.quantile(bs, .95)), n=int(len(dt)), sd_disagree=float(x.std()),
                        resid_sd=float(np.std(y)))

    dm = d[d.home_moneyline.notna() & d.away_moneyline.notna() & (d.result != 0)].copy()
    pm = np.array([mk.devig_power(h, a) for h, a in zip(dm.home_moneyline, dm.away_moneyline)])
    pmod = np.clip(dm.p_home_win_model.values, 0.01, 0.99)
    off = logit(np.clip(pm, 0.01, 0.99))
    x = logit(pmod) - off
    y = (dm.result > 0).astype(float).values
    clm = (dm.season.astype(str) + "-" + dm.week.astype(str)).values
    c = _logit_offset_slope(x, y, off)
    bs = _cluster_bootstrap_slope(x, y, clm, n_boot // 2, offset=off, logistic=True)
    out["moneyline"] = dict(c=float(c), lo05=float(np.quantile(bs, .05)), lo10=float(np.quantile(bs, .10)),
                            hi95=float(np.quantile(bs, .95)), n=int(len(dm)), sd_disagree=float(x.std()))
    return out


def add_model_probs(df: pd.DataFrame, mdist, tdist) -> pd.DataFrame:
    """Raw (un-shrunk) model probabilities for every side at the listed line."""
    df = df.copy()
    rows = []
    for r in df.itertuples(index=False):
        if np.isnan(r.pred_margin):
            rows.append((np.nan,) * 5)
            continue
        pm = mdist.pmf(r.pred_margin, r.sigma_margin)
        ks = mdist.ks
        p_home_win = pm[ks > 0].sum() / max(1e-9, 1 - pm[ks == 0].sum())
        if not np.isnan(r.spread_line):
            ph_cov = pm[ks > r.spread_line].sum(); ppush = pm[ks == r.spread_line].sum()
        else:
            ph_cov = ppush = np.nan
        if not np.isnan(r.total_line):
            pt = tdist.pmf(r.pred_total, r.sigma_total); kt = tdist.ks
            pover = pt[kt > r.total_line].sum(); ptpush = pt[kt == r.total_line].sum()
        else:
            pover = ptpush = np.nan
        rows.append((p_home_win, ph_cov, ppush, pover, ptpush))
    df[["p_home_win_model", "p_home_cover_model", "p_spread_push_model", "p_over_model", "p_total_push_model"]] = rows
    return df


def calibration_table(p, y, bins=10):
    p, y = np.asarray(p), np.asarray(y)
    q = np.clip((p * bins).astype(int), 0, bins - 1)
    t = pd.DataFrame(dict(bin=q, p=p, y=y)).groupby("bin").agg(n=("y", "size"), mean_p=("p", "mean"), freq=("y", "mean"))
    return t


def brier(p, y):
    return float(np.mean((np.asarray(p) - np.asarray(y)) ** 2))


def roi_sim(df: pd.DataFrame, thresholds=(0.0, 0.02, 0.04, 0.06)):
    """Bet the side the RAW model prefers when its EV at the closing price exceeds a threshold.
    This is deliberately naive: it shows what happens if you trust the model at face value."""
    recs = []
    d = df[df.result.notna() & df.pred_margin.notna()]
    for r in d.itertuples(index=False):
        # spread
        if not np.isnan(r.spread_line) and not np.isnan(r.home_spread_odds):
            for side, pw, odds, won, push in [
                ("home", r.p_home_cover_model, r.home_spread_odds, r.result > r.spread_line, r.result == r.spread_line),
                ("away", 1 - r.p_home_cover_model - r.p_spread_push_model, r.away_spread_odds, r.result < r.spread_line, r.result == r.spread_line)]:
                ev = mk.ev_per_unit(pw, r.p_spread_push_model, odds)
                pnl = 0.0 if push else (mk.american_to_decimal(odds) - 1 if won else -1.0)
                recs.append(dict(market="spread", season=r.season, ev=ev, pnl=float(pnl), odds=odds, side=side))
        if not np.isnan(r.total_line) and not np.isnan(r.over_odds):
            for side, pw, odds, won, push in [
                ("over", r.p_over_model, r.over_odds, r.total > r.total_line, r.total == r.total_line),
                ("under", 1 - r.p_over_model - r.p_total_push_model, r.under_odds, r.total < r.total_line, r.total == r.total_line)]:
                ev = mk.ev_per_unit(pw, r.p_total_push_model, odds)
                pnl = 0.0 if push else (mk.american_to_decimal(odds) - 1 if won else -1.0)
                recs.append(dict(market="total", season=r.season, ev=ev, pnl=float(pnl), odds=odds, side=side))
        if not np.isnan(r.home_moneyline) and r.result != 0:
            for side, pw, odds, won in [("home", r.p_home_win_model, r.home_moneyline, r.result > 0),
                                        ("away", 1 - r.p_home_win_model, r.away_moneyline, r.result < 0)]:
                ev = mk.ev_per_unit(pw, 0.0, odds)
                pnl = mk.american_to_decimal(odds) - 1 if won else -1.0
                recs.append(dict(market="moneyline", season=r.season, ev=ev, pnl=float(pnl), odds=odds, side=side))
    bets = pd.DataFrame(recs)
    rows = []
    for m, g in bets.groupby("market"):
        for th in thresholds:
            b = g[g.ev > th]
            if len(b) == 0:
                continue
            roi = b.pnl.mean(); se = b.pnl.std(ddof=1) / np.sqrt(len(b))
            rows.append(dict(market=m, ev_threshold=th, n_bets=len(b), roi=roi, roi_se=se,
                             mean_model_ev=b.ev.mean()))
    return pd.DataFrame(rows), bets
