"""Market-anchored posterior, key-number distribution and push tables."""
import numpy as np
import pandas as pd
import pytest

from edge.posterior import PushTables, spread_posterior, total_posterior, moneyline_posterior


def synthetic_games(n_per=400, seed=0):
    """Games at signed lines +3 / -3 with different push rates, plus totals and ties."""
    rng = np.random.default_rng(seed)
    rows = []
    for line, push_rate in ((3.0, 0.10), (-3.0, 0.05), (7.0, 0.08), (-7.0, 0.04)):
        for _ in range(n_per):
            push = rng.random() < push_rate
            res = line if push else line + rng.choice([-10, -4, -1, 1, 4, 10])
            rows.append(dict(season=2015 + rng.integers(0, 10), result=res, spread_line=line,
                             total=float(rng.choice([37, 41, 44, 47, 51])), total_line=44.0 + rng.choice([0, 0.5])))
    for _ in range(20):
        rows.append(dict(season=2020, result=0.0, spread_line=1.5, total=40.0, total_line=41.5))
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- KeyNumberDist
def test_pmf_normalised_and_key_numbers(mdist):
    pm = mdist.pmf(0.0, 13.0)
    assert pm.sum() == pytest.approx(1.0)
    k = dict(zip(mdist.ks, pm))
    assert k[3] > k[4] and k[3] > k[2]
    assert k[7] > k[8] and k[7] > k[6]
    assert k[3] == pytest.approx(k[-3], rel=1e-9)  # symmetric


def test_prob_over_consistent(mdist):
    over, push = mdist.prob_over(2.0, 13.0, 3)
    pm = mdist.pmf(2.0, 13.0)
    assert over == pytest.approx(pm[mdist.ks > 3].sum())
    assert push == pytest.approx(pm[mdist.ks == 3].sum())


# ---------------------------------------------------------------- spread / total posterior
class _Push:
    def __init__(self, p=0.0, tie=0.0035):
        self.p, self.ml_tie = p, tie

    def spread_push(self, line, prior_fn):
        return self.p if line == round(line) else 0.0

    def total_push(self, line):
        return self.p if line == round(line) else 0.0


@pytest.mark.parametrize("line", [3.0, -3.0, 6.5, -2.5, 0.0])
def test_spread_posterior_equals_market_at_c0(mdist, line):
    s = spread_posterior(mdist, _Push(0.07), line, 0.53, line, delta=5.0, c=0.0, sigma=12.7)
    assert s["post_home"] == pytest.approx(0.53)
    assert s["home_win"] + s["away_win"] + s["p_push"] == pytest.approx(1.0)


def test_spread_posterior_moves_with_c_delta(mdist):
    base = spread_posterior(mdist, _Push(), 3.0, 0.5, 3.0, 4.0, 0.0, 12.7)["post_home"]
    up = spread_posterior(mdist, _Push(), 3.0, 0.5, 3.0, 4.0, 0.1, 12.7)["post_home"]
    dn = spread_posterior(mdist, _Push(), 3.0, 0.5, 3.0, -4.0, 0.1, 12.7)["post_home"]
    assert dn < base < up


def test_spread_line_shopping_value(mdist):
    """nflverse convention: home covers if margin > line, so a LOWER line is better for home."""
    at3 = spread_posterior(mdist, _Push(), 3.0, 0.5, 3.0, 0.0, 0.0, 12.7)
    at25 = spread_posterior(mdist, _Push(), 3.0, 0.5, 2.5, 0.0, 0.0, 12.7)
    assert at25["home_win"] > at3["home_win"]
    # exact value of the half point: P(m >= 3) - P(m > 3 | m != 3) under the market-centred pmf
    pm = mdist.pmf(3.0, 12.7)
    up, at, dn = pm[mdist.ks > 3].sum(), pm[mdist.ks == 3].sum(), pm[mdist.ks < 3].sum()
    assert at25["home_win"] - at3["home_win"] == pytest.approx((up + at) - up / (up + dn), abs=1e-9)
    assert at > pm[mdist.ks == 4].sum()   # the gain comes from the key number


def test_total_posterior(tdist):
    t = total_posterior(tdist, _Push(0.03), 44.0, 0.5, 44.0, 0.0, 0.0, 13.2)
    assert t["post_over"] == pytest.approx(0.5)
    assert t["over_win"] + t["under_win"] + t["p_push"] == pytest.approx(1.0)
    up = total_posterior(tdist, _Push(0.03), 44.0, 0.5, 44.0, 6.0, 0.1, 13.2)
    assert up["post_over"] > 0.5


# ---------------------------------------------------------------- moneyline
def test_moneyline_posterior_limits_and_ties():
    s0 = moneyline_posterior(0.62, 0.80, 0.0, p_tie=0.0035)
    assert s0["post_home"] == pytest.approx(0.62)
    assert s0["home_win"] + s0["away_win"] + s0["p_push"] == pytest.approx(1.0)
    s1 = moneyline_posterior(0.62, 0.80, 1.0)
    assert s1["post_home"] == pytest.approx(0.80)
    assert 0.62 < moneyline_posterior(0.62, 0.80, 0.3)["post_home"] < 0.80


# ---------------------------------------------------------------- push tables
def test_push_tables_signed_and_shrunk():
    """Audit A8: home -3 (line +3) and home +3 (line -3) push at different rates."""
    g = synthetic_games()
    pt = PushTables(g, max_season=2030)
    prior = lambda: 0.06
    p_pos, p_neg = pt.spread_push(3.0, prior), pt.spread_push(-3.0, prior)
    assert p_pos > p_neg
    raw_pos = ((g.spread_line == 3) & (g.result == 3)).sum() / (g.spread_line == 3).sum()
    pooled = ((g.spread_line.abs() == 3) & (g.result == g.spread_line)).sum() / (g.spread_line.abs() == 3).sum()
    assert min(raw_pos, pooled) - 1e-9 <= p_pos <= max(raw_pos, pooled) + 1e-9   # shrunk toward pooled
    assert pt.spread_push(2.5, prior) == 0.0
    assert pt.total_push(44.5) == 0.0
    assert 0 < pt.total_push(44.0) < 1


def test_push_tables_ml_tie_rate():
    g = synthetic_games()
    pt = PushTables(g, max_season=2030)
    since = g[g.season >= 2012]
    assert pt.ml_tie == pytest.approx((since.result == 0).mean())


def test_push_tables_respect_max_season():
    g = synthetic_games()
    pt = PushTables(g, max_season=2017)
    n = int(pt.spread_signed["size"].sum())
    assert n == int(((g.season <= 2017) & (g.spread_line == g.spread_line.round())).sum())
