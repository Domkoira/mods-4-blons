"""Market-anchored posterior probabilities.

    p_posterior = p_market_fair + [P_side(center = line + c*Δ) - P_side(center = line)]

The market's de-vigged probability is the anchor; the model only moves it by the
fraction c of its disagreement Δ that has proven predictive out of sample.  The
pmf is used only for the *local slope* (which is steep across key numbers like
3 and 7), so the posterior is consistent with market pricing at c = 0.
Push probabilities come from the empirical history of games closed at that line.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.special import logit, expit

from . import market as mk


class PushTables:
    def __init__(self, games_all: pd.DataFrame, max_season: int):
        g = games_all[(games_all.season <= max_season) & games_all.result.notna()]
        s = g[g.spread_line.notna() & (g.spread_line == g.spread_line.round())]
        s = s.assign(L=s.spread_line.abs(), push=(s.result == s.spread_line))
        self.spread = s.groupby("L").push.agg(["sum", "size"])
        t = g[g.total_line.notna() & (g.total_line == g.total_line.round())]
        t = t.assign(push=(t.total == t.total_line))
        self.total = t.groupby("total_line").push.agg(["sum", "size"])
        self._tot_prior = float(t.push.mean()) if len(t) else 0.03

    def spread_push(self, line, prior_fn):
        if line != round(line):
            return 0.0
        L = abs(line)
        prior = prior_fn()
        if L in self.spread.index:
            k, n = self.spread.loc[L]
            return float((k + 20 * prior) / (n + 20))  # shrink small samples toward pmf estimate
        return prior

    def total_push(self, line):
        if line != round(line):
            return 0.0
        if line in self.total.index:
            k, n = self.total.loc[line]
            return float((k + 30 * self._tot_prior) / (n + 30))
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


SHARP_BOOKS = {"pinnacle", "circasports", "bookmaker", "lowvig", "betcris"}


def consensus(quotes: pd.DataFrame, market: str, pos_side: str, neg_side: str):
    """Consensus line and de-vigged probability for one game-market from all books.
    Uses the modal line and the median power-devig across books quoting both sides at it.
    If market-making ("sharp") books quote it, their de-vigged price is the anchor: an
    outlier at a sharp book is the market *leading*, not a stale price to exploit."""
    if quotes.empty:
        return None
    if market == "moneyline":
        line = None
        q = quotes
    else:
        line = quotes[quotes.side == pos_side].line.mode().iloc[0]
        q = quotes[quotes.line == line]
    fair, sharp = [], []
    for (src, book), b in q.groupby(["source", "book"]):
        pos, neg = b[b.side == pos_side], b[b.side == neg_side]
        if len(pos) and len(neg):
            f = mk.devig_power(pos.odds.iloc[0], neg.odds.iloc[0])
            fair.append(f)
            if str(book).lower() in SHARP_BOOKS:
                sharp.append(f)
    if not fair:
        return None
    return dict(line=line, fair=float(np.median(sharp if sharp else fair)),
                fair_source="sharp" if sharp else "median_all", n_books=len(fair),
                n_verified_books=int(q[q.verified.astype(bool)].groupby(["source", "book"]).ngroups))


def moneyline_posterior(fair, p_model_home, c):
    """fair: consensus de-vigged P(home win)."""
    lm = logit(np.clip(fair, 0.005, 0.995))
    post = float(expit(lm + c * (logit(np.clip(p_model_home, 0.005, 0.995)) - lm)))
    return dict(fair_home=fair, post_home=post)
