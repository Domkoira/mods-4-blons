"""De-vig diagnostics: exclusions, calibration slope, and the pre-specified decision rule."""
import numpy as np
import pandas as pd

from edge import devig_diag as dd


def _games():
    return pd.DataFrame(dict(
        game_id=["a", "b", "c", "d"], season=[2010, 2010, 2019, 2019], week=[1, 1, 2, 2],
        result=[3.0, 0.0, -7.0, 3.0], total=[44.0, 40.0, 47.0, 41.0],
        spread_line=[3.0, -2.5, -3.0, 1.0], total_line=[44.0, 41.5, 45.5, 41.0],
        home_moneyline=[-150, -120, 130, -105], away_moneyline=[130, 100, -150, -115],
        home_spread_odds=[-110, -110, -105, -112], away_spread_odds=[-110, -110, -115, -108],
        over_odds=[-110, -110, -110, -110], under_odds=[-110, -110, -110, -110]))


def test_build_excludes_ties_and_pushes():
    d = dd.build(_games())
    ml = d[d.market == "moneyline"]
    assert "b" not in set(ml.game_id)                         # tie on the moneyline
    assert "a" not in set(d[d.market == "spread"].game_id)     # 3 - 3 push
    assert "a" not in set(d[d.market == "total"].game_id) and "d" not in set(d[d.market == "total"].game_id)
    assert set(d.window) == {"A_2006_2017", "B_2018_2025"}


def test_calibration_slope_is_one_for_calibrated_probabilities():
    rng = np.random.default_rng(0)
    p = rng.uniform(0.2, 0.8, 20000)
    y = (rng.uniform(size=p.size) < p).astype(float)
    assert abs(dd.calib_slope(p, y) - 1) < 0.1


def test_decision_rule_requires_both_windows_and_ci():
    def r(a, b_mean, b_hi):
        pv = {m: dict(mean=0.0, lo95=-.1, hi95=.1, share_games_better=.5) for m in dd.METHODS if m != "power"}
        pa = {k: dict(v) for k, v in pv.items()}
        pb = {k: dict(v) for k, v in pv.items()}
        pa["shin"]["mean"] = a
        pb["shin"].update(mean=b_mean, hi95=b_hi)
        return dict(windows={"A_2006_2017": dict(paired_vs_power=pa), "B_2018_2025": dict(paired_vs_power=pb)})
    res = dict(by_market={"moneyline": r(-1e-3, -1e-3, -1e-4), "spread": r(-1e-3, -1e-3, 1e-4), "total": r(1e-3, -1e-3, -1e-4)})
    dec = dd.decide(res)
    assert dec["moneyline"]["methods_meeting_rule"] == ["shin"]
    assert dec["spread"]["default"] == "power" and dec["total"]["default"] == "power"
