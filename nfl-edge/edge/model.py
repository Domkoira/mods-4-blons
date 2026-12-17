"""Independent team-strength model.

Stage 1 (ratings, refit every week from data strictly before that week):
  * EPA ridge: off_epa_pp(team, game) = mu + h*home_sign + O[team] - D[opp] + Q[qb] + k*inexperienced_qb
  * Points ridge: points(team, game) = mu + h*home_sign + Op[team] - Dp[opp]
  Observations are exponentially down-weighted by age (in game-weeks, with the
  off-season counted as extra weeks of decay).

Stage 2 (maps ratings -> points, fit only on earlier seasons' out-of-sample features):
  * margin = a + b1*epa_net + b2*pts_margin + b3*home + b4*rest_diff
  * total  = a + c1*pts_total + c2*epa_sum + c3*outdoor_late + c4*dome

Probabilities come from a discretised normal on integer outcomes re-weighted by
empirically estimated key-number frequencies (3, 7, 10, 6, 4, 14, ...).

No market prices are used anywhere in this file.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict

import numpy as np
import pandas as pd
from scipy import sparse
from scipy.stats import norm
from sklearn.linear_model import Ridge, LinearRegression

INEXPERIENCED_DB = 250  # career dropbacks below which a QB is treated as "unproven"


@dataclass(frozen=True)
class Params:
    half_life: float = 10.0       # game-weeks
    offseason_gap: float = 12.0   # extra weeks of decay between seasons
    alpha_team: float = 6.0       # ridge penalty for team off/def (EPA model)
    alpha_qb: float = 12.0        # ridge penalty for QB effects
    alpha_pts: float = 6.0        # ridge penalty for points model
    use_qb: bool = True
    garbage_weight: float = 0.25

    def key(self):
        return tuple(sorted(asdict(self).items()))


def time_index(season, week, gap):
    return np.asarray(season) * (22.0 + gap) + np.asarray(week)


# ---------------------------------------------------------------- stage 1
@dataclass
class Ratings:
    epa_mu: float
    epa_home: float
    off: dict
    deff: dict
    qb: dict
    qb_inexp: float
    pts_mu: float
    pts_home: float
    poff: dict
    pdef: dict
    teams: list = field(default_factory=list)


def _onehot(values, index):
    rows = np.arange(len(values))
    cols = np.array([index[v] for v in values])
    return sparse.csr_matrix((np.ones(len(values)), (rows, cols)), shape=(len(values), len(index)))


def fit_ratings(tg: pd.DataFrame, cutoff_t: float, p: Params) -> Ratings:
    """tg: team-game rows with columns posteam, defteam, home_sign, epa_pp, wsum,
    points, qb_id, inexp, t (time index). Uses rows with t < cutoff_t only."""
    d = tg[tg.t < cutoff_t]
    age = cutoff_t - d.t.values
    decay = 0.5 ** (age / p.half_life)
    keep = decay > 1e-3
    d, decay = d[keep], decay[keep]

    teams = sorted(set(d.posteam) | set(d.defteam))
    ti = {t: i for i, t in enumerate(teams)}
    Xo, Xd = _onehot(d.posteam.values, ti), _onehot(d.defteam.values, ti)
    big = 30.0  # scale for (effectively) unpenalised covariates
    hs = sparse.csr_matrix(d.home_sign.values.reshape(-1, 1) * big)

    # --- EPA model
    blocks = [hs, Xo, -Xd]
    qbs = []
    if p.use_qb:
        qb_vals = d.qb_id.fillna("NONE").values
        qbs = sorted(set(qb_vals))
        qi = {q: i for i, q in enumerate(qbs)}
        Xq = _onehot(qb_vals, qi) * np.sqrt(p.alpha_team / p.alpha_qb)
        inexp = sparse.csr_matrix(d.inexp.values.reshape(-1, 1).astype(float) * big)
        blocks += [Xq, inexp]
    X = sparse.hstack(blocks).tocsr()
    w = decay * d.wsum.values / 60.0
    m = Ridge(alpha=p.alpha_team, fit_intercept=True, solver="auto").fit(X, d.epa_pp.values, sample_weight=w)
    c = m.coef_
    n = len(teams)
    off = dict(zip(teams, c[1:1 + n]))
    deff = dict(zip(teams, c[1 + n:1 + 2 * n]))
    qb, qb_inexp = {}, 0.0
    if p.use_qb:
        qcoef = c[1 + 2 * n:1 + 2 * n + len(qbs)] * np.sqrt(p.alpha_team / p.alpha_qb)
        qb = dict(zip(qbs, qcoef))
        qb_inexp = c[-1] * big
    epa_home = c[0] * big

    # --- points model
    Xp = sparse.hstack([hs, Xo, -Xd]).tocsr()
    mp = Ridge(alpha=p.alpha_pts, fit_intercept=True).fit(Xp, d.points.values, sample_weight=decay)
    cp = mp.coef_
    return Ratings(
        epa_mu=float(m.intercept_), epa_home=float(epa_home), off=off, deff=deff, qb=qb,
        qb_inexp=float(qb_inexp), pts_mu=float(mp.intercept_), pts_home=float(cp[0] * big),
        poff=dict(zip(teams, cp[1:1 + n])), pdef=dict(zip(teams, cp[1 + n:1 + 2 * n])), teams=teams,
    )


def rating_features(r: Ratings, home, away, home_qb, away_qb, home_inexp, away_inexp, p: Params):
    """Neutral-site rating features for one game (home perspective)."""
    def off_epa(team, opp, qb, inexp):
        v = r.epa_mu + r.off.get(team, 0.0) - r.deff.get(opp, 0.0)
        if p.use_qb:
            v += r.qb.get(qb, 0.0) + r.qb_inexp * inexp
        return v

    eh = off_epa(home, away, home_qb, home_inexp)
    ea = off_epa(away, home, away_qb, away_inexp)
    ph = r.pts_mu + r.poff.get(home, 0.0) - r.pdef.get(away, 0.0)
    pa = r.pts_mu + r.poff.get(away, 0.0) - r.pdef.get(home, 0.0)
    return dict(epa_net=eh - ea, epa_sum=eh + ea, pts_margin=ph - pa, pts_total=ph + pa,
                home_qb_eff=r.qb.get(home_qb, 0.0) + r.qb_inexp * home_inexp,
                away_qb_eff=r.qb.get(away_qb, 0.0) + r.qb_inexp * away_inexp)


MARGIN_FEATS = ["epa_net", "pts_margin", "home", "rest_diff"]
TOTAL_FEATS = ["pts_total", "epa_sum", "outdoor_late", "dome"]


def add_context(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["home"] = 1 - df["neutral"]
    df["rest_diff"] = (df["home_rest"] - df["away_rest"]).clip(-7, 7)
    df["outdoor_late"] = df["outdoor"] * df["late_season"]
    df["dome"] = df["roof"].isin(["dome", "closed"]).astype(int)
    return df


def fit_stage2(train: pd.DataFrame):
    mm = LinearRegression().fit(train[MARGIN_FEATS], train["result"])
    tm = LinearRegression().fit(train[TOTAL_FEATS], train["total"])
    rm = train["result"] - mm.predict(train[MARGIN_FEATS])
    rt = train["total"] - tm.predict(train[TOTAL_FEATS])
    return mm, tm, float(rm.std()), float(rt.std())


# ---------------------------------------------------------------- probabilities
class KeyNumberDist:
    """pmf(k | mu, sigma) ∝ N(k; mu, sigma) * w_k, where w_k = empirical / smoothed frequency."""

    def __init__(self, outcomes: np.ndarray, lo: int, hi: int, bw: float, symmetric: bool):
        self.ks = np.arange(lo, hi + 1)
        counts = np.array([(outcomes == k).sum() for k in self.ks], dtype=float)
        kern = norm.pdf(self.ks[:, None] - self.ks[None, :], scale=bw)
        smooth = kern @ counts / kern.sum(axis=1)
        w = (counts + 0.5) / (smooth + 0.5)
        if symmetric:
            w = 0.5 * (w + w[::-1])
        self.w = w

    def pmf(self, mu: float, sigma: float) -> np.ndarray:
        base = norm.pdf(self.ks, loc=mu, scale=sigma) * self.w
        return base / base.sum()

    def prob_over(self, mu, sigma, line):
        """P(outcome > line), P(outcome == line)."""
        pm = self.pmf(mu, sigma)
        return float(pm[self.ks > line].sum()), float(pm[self.ks == line].sum())


def build_dists(games: pd.DataFrame):
    done = games[games.result.notna() & (games.season < 2026)]
    margin = KeyNumberDist(done.result.values.astype(int), -70, 70, bw=3.0, symmetric=True)
    total = KeyNumberDist(done.total.values.astype(int), 0, 120, bw=4.0, symmetric=False)
    return margin, total
