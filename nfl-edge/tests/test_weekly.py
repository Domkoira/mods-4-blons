"""Weekly research report helpers."""
import numpy as np

from edge import weekly


def test_mean_ci():
    r = weekly._mean_ci([1.0, 2.0, 3.0, np.nan])
    assert r["n"] == 3 and r["mean"] == 2.0 and r["lo95"] < 2.0 < r["hi95"]
    assert weekly._mean_ci([5.0])["lo95"] is None


def test_any_category_counts_each_candidate_once():
    p = dict(code="NEGATIVE_EV", category="NEGATIVE_EV")
    sec = [dict(code="SINGLE_OPERATOR", category="PRICE"), dict(code="STALE", category="PRICE")]
    scan = dict(cands=[dict(primary_reason=p, secondary_reasons=sec, status="REJECTED", ev_market_only=-.05,
                            ev_model_component=0.0, ev_conservative=-.06, ev_posterior=-.05, matchup="A @ B",
                            market="spread", side="home", odds=-110)])
    f = weekly.funnel_section(scan)
    assert f["any_category"] == {"NEGATIVE_EV": 1, "PRICE": 1}
    assert f["n_recommended"] == 0
