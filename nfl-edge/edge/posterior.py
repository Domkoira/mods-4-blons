"""Market-anchored posterior probabilities.

    p_posterior = p_market_fair + [P_side(center = line + c*Δ) - P_side(center = line)]

The market's de-vigged probability is the anchor; the model only moves it by the
fraction c of its disagreement Δ that has proven predictive out of sample.  The
pmf is used only for the *local slope* (steep across key numbers like 3 and 7),
so the posterior equals the market at c = 0.  Push probabilities come from the
empirical history of games closed at that (signed) line.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.special import logit, expit

from . import market as mk
from .odds import operator_of, SHARP_OPERATORS


class PushTables:
    """Empirical push rates.  Spread pushes are tabulated by SIGNED line (home favourite
    by 7 pushes ~2x as often as home underdog by 7) and shrunk toward the pooled |line|
    rate; totals by line; moneyline ties overall (2012+, current OT rules era)."""

    def __init__(self, games_all: pd.DataFrame, max_season: int, k_signed=60, k_total=30):
        g = games_all[(games_all.season <= max_season) & games_all.result.notna()]
        s = g[g.spread_line.notna() & (g.spread_line == g.spread_line.round())]
        s = s.assign(L=s.spread_line.abs(), push=(s.result == s.spread_line))
        self.spread_abs = s.groupby("L").push.agg(["sum", "size"])
        self.spread_signed = s.groupby("spread_line").push.agg(["sum", "size"])
        self.k_signed = k_signed
        t = g[g.total_line.notna() & (g.total_line == g.total_line.round())]
        t = t.assign(push=(t.total == t.total_line))
        self.total = t.groupby("total_line").push.agg(["sum", "size"])
        self._tot_prior = float(t.push.mean()) if len(t) else 0.03
        self.k_total = k_total
        ot = g[g.season >= 2012]
        self.ml_tie = float((ot.result == 0).mean()) if len(ot) else 0.003

    def spread_push(self, line, prior_fn):
        if line != round(line):
            return 0.0
        L = abs(line)
        prior = prior_fn()
        if L in self.spread_abs.index:
            k, n = self.spread_abs.loc[L]
            prior = float((k + 20 * prior) / (n + 20))
        if line in self.spread_signed.index:
            k, n = self.spread_signed.loc[line]
            return float((k + self.k_signed * prior) / (n + self.k_signed))
        return prior

    def total_push(self, line):
        if line != round(line):
            return 0.0
        if line in self.total.index:
            k, n = self.total.loc[line]
            return float((k + self.k_total * self._tot_prior) / (n + self.k_total))
        return self._tot_prior


def _cover_nopush(dist, center, sigma, line):
    pm = dist.pmf(center, sigma)
    up, dn = pm[dist.ks > line].sum(), pm[dist.ks < line].sum()
    return up / (up + dn)


def spread_posterior(mdist, push_tables, cons_line, fair_home, bet_line, delta, c, sigma):
    """fair_home: consensus P(home covers cons_line | no push).  bet_line may differ
    from cons_line (line shopping); the pmf supplies the value of the line difference."""
    p_push = push_tables.spread_push(bet_line, lambda: float(mdist.pmf(bet_line, sigma)[mdist.ks == bet_line].sum()))
    shift = (_cover_nopush(mdist, cons_line + c * delta, sigma, bet_line)
             - _cover_nopush(mdist, cons_line, sigma, cons_line))
    post_home = float(np.clip(fair_home + shift, 0.01, 0.99))
    return dict(p_push=p_push, fair_home=fair_home, post_home=post_home,
                home_win=(1 - p_push) * post_home, away_win=(1 - p_push) * (1 - post_home))


def total_posterior(tdist, push_tables, cons_line, fair_over, bet_line, delta, c, sigma):
    p_push = push_tables.total_push(bet_line)
    shift = (_cover_nopush(tdist, cons_line + c * delta, sigma, bet_line)
             - _cover_nopush(tdist, cons_line, sigma, cons_line))
    post_over = float(np.clip(fair_over + shift, 0.01, 0.99))
    return dict(p_push=p_push, fair_over=fair_over, post_over=post_over,
                over_win=(1 - p_push) * post_over, under_win=(1 - p_push) * (1 - post_over))


def moneyline_posterior(fair, p_model_home, c, p_tie=0.0):
    """fair: consensus de-vigged P(home win | no tie).  Ties are refunded (push)."""
    lm = logit(np.clip(fair, 0.005, 0.995))
    post = float(expit(lm + c * (logit(np.clip(p_model_home, 0.005, 0.995)) - lm)))
    return dict(fair_home=fair, post_home=post, p_push=p_tie,
                home_win=(1 - p_tie) * post, away_win=(1 - p_tie) * (1 - post))


def _ownership_checked(snap: pd.DataFrame) -> bool:
    if "checked" in snap:
        return bool(snap.checked.iloc[-1])
    from .odds import REGISTRY
    op = snap.operator.iloc[-1]
    return any(v["operator"] == op and v["checked"] for v in REGISTRY.values())


def consensus(quotes: pd.DataFrame, market: str, pos_side: str, neg_side: str, method: str = "power"):
    """Consensus line and de-vigged probability for one game-market.

    * Only verified, non-stale quotes count when any exist (never mixes in snapshots).
    * One vote per OPERATOR (latest snapshot): two feeds of the same book are not
      independent evidence.
    * Modal line among operators; median power-devig across operators quoting BOTH
      sides at that line in the same snapshot.  Missing sides are never imputed.
    * Market-making operators, if present, anchor the fair price."""
    if quotes.empty:
        return None
    q = quotes.copy()
    if "operator" not in q or "op_group" not in q:
        info = [operator_of(s, b) for s, b in zip(q.source, q.book)]
        q["operator"] = [i["operator"] for i in info]
        q["op_group"] = [i["op_group"] for i in info]
    if "stale" in q:
        q = q[~q.stale.fillna(False).astype(bool)]
    any_verified = bool(q.verified.astype(bool).any())
    if any_verified:
        q = q[q.verified.astype(bool)]
    if q.empty:
        return None
    q = q.sort_values("fetched_utc")
    if market == "moneyline":
        line = None
    else:
        lines = q[q.side == pos_side].groupby("operator").line.last()
        if lines.empty:
            return None
        line = float(lines.mode().iloc[0])
        q = q[q.line == line]
    fair, sharp, ops, groups, checked_groups = [], [], [], [], []
    for op, b in q.groupby("operator"):
        snap = b[b.fetched_utc == b.fetched_utc.max()]
        pos, neg = snap[snap.side == pos_side], snap[snap.side == neg_side]
        if len(pos) and len(neg):
            f = mk.devig(pos.odds.iloc[-1], neg.odds.iloc[-1], method)
            fair.append(f)
            ops.append(op)
            groups.append(snap.op_group.iloc[-1])
            if _ownership_checked(snap):
                checked_groups.append(snap.op_group.iloc[-1])
            if op in SHARP_OPERATORS:
                sharp.append(f)
    if not fair:
        return None
    return dict(line=line, fair=float(np.median(sharp if sharp else fair)), devig_method=method,
                fair_source="sharp" if sharp else "median_operators", n_books=len(fair),
                # only books whose ownership AND pricing source are confirmed count as independent
                n_independent_operators=len(set(checked_groups)),
                n_verified_operators=len(set(checked_groups)) if any_verified else 0,
                n_groups_incl_unchecked=len(set(groups)),
                unchecked_operators=sorted({o for o, g in zip(ops, groups) if g not in set(checked_groups)}),
                operators=sorted(set(ops)), groups=sorted(set(groups)), fair_dispersion=float(np.std(fair)) if len(fair) > 1 else None)
