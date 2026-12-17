"""Tests for the frozen H5/H6 evaluation (edge/prereg.py).  Synthetic data only: no test may
touch the holdout seasons or prospective outcomes."""
import numpy as np
import pandas as pd
import pytest

from edge import prereg as pr


def test_frozen_constants_unchanged():
    assert pr.PROTOCOL_ID == "EDGE-PREREG-H5H6-v1"
    assert (pr.C1_INTERCEPT, pr.C1_SLOPE) == (-0.00233791, 0.98969928)
    assert (pr.C2_INTERCEPT, pr.C2_SLOPE) == (0.21833229, -0.14483672)
    assert (pr.N_BOOT, pr.SEED, pr.ALPHA, pr.N_LOOKS, pr.MIN_N_PER_GROUP) == (2000, 20261217, 0.05, 3, 150)
    assert pr.LOOK_SEASONS == {1: 2027, 2: 2028, 3: 2029}
    assert pr.HOLDOUT_BURNIN == (1999, 2001) and pr.HOLDOUT_EVAL == (2002, 2015)
    assert pr.PROSPECTIVE_MIN_MODEL_VERSION == (1, 2, 0)
    assert pr.ALPHA_PER_LOOK == pytest.approx(0.05 / 3)


def test_frozen_params_match_params_json():
    import json
    assert json.loads((pr.ROOT / "params.json").read_text()) == pr.FROZEN_PARAMS


def test_classify():
    E = [3, -3, 3, 0, 1, np.nan]
    P = [2, 2, -1, 1, 0, 1]
    L = [0, 0, 0, 0, 0, 0]
    assert list(pr.classify(E, P, L)) == ["A", "D", "D", "X", "X", "X"]
    # relative to the line, not to zero
    assert list(pr.classify([-2.0], [-4.0], [-3.0])) == ["D"]


def test_ols_slope_matches_polyfit_and_handles_degenerate():
    rng = np.random.default_rng(0)
    x = rng.normal(size=200)
    y = 0.3 * x + rng.normal(size=200)
    assert pr.ols_slope(x, y) == pytest.approx(np.polyfit(x, y, 1)[0], rel=1e-9)
    assert np.isnan(pr.ols_slope([1, 1, 1, 1], [1, 2, 3, 4]))
    assert np.isnan(pr.ols_slope([1, 2], [1, 2]))


def synth(n_weeks=120, per_week=14, cD=0.6, cA=0.0, seed=1):
    rng = np.random.default_rng(seed)
    n = n_weeks * per_week
    L = rng.normal(0, 6, n)
    E = L + rng.normal(0, 3, n)
    P = L + rng.normal(0, 3, n)
    pred = L + 0.6 * (E - L) + 0.4 * (P - L)
    grp = pr.classify(E, P, L)
    c = np.where(grp == "D", cD, cA)
    result = np.round(L + c * (pred - L) + rng.normal(0, 13, n))
    season = 2030 + np.arange(n) // (per_week * 20)
    week = (np.arange(n) // per_week) % 20 + 1
    return pd.DataFrame(dict(game_id=[f"g{i}" for i in range(n)], season=season, week=week,
                             result=result, L=L, pred=pred, E=E, P=P))


def test_add_columns_h6_transforms():
    d = pr.add_columns(pd.DataFrame(dict(result=[7.0], L=[3.0], pred=[5.0], E=[6.0], P=[1.0], season=[2030], week=[1])))
    r = d.iloc[0]
    assert r.y == 4 and r.x == 2 and r.group == "D"
    assert r.pred_cal == pytest.approx(-0.00233791 + 0.98969928 * 5)
    assert r.K == pytest.approx(0.21833229 - 0.14483672 * 3)
    assert r.x_dc == pytest.approx(2 - r.K)
    assert r.epa_side_outcome == 1      # EPA said home vs 3, home won by 7


def test_epa_side_excludes_pushes():
    d = pr.add_columns(pd.DataFrame(dict(result=[3.0, 4.0, 1.0], L=[3.0, 3.0, 3.0], pred=[3.5] * 3, E=[5.0] * 3,
                                         P=[1.0] * 3, season=[2030] * 3, week=[1, 2, 3])))
    assert pr.STATS["epa_side_win_rate_D"](d) == pytest.approx(0.5)


def test_bootstrap_reproducible():
    d = pr.add_columns(synth(n_weeks=30))
    a = pr.bootstrap(d, {"theta5": pr.STATS["theta5"]}, n_boot=50, seed=3)
    b = pr.bootstrap(d, {"theta5": pr.STATS["theta5"]}, n_boot=50, seed=3)
    assert a == b


def test_detects_planted_signal_and_respects_looks():
    f = synth(cD=0.9, cA=0.0, n_weeks=200, per_week=16, seed=2)
    f["season"] = 2027
    res = pr.evaluate(f, "prospective", look=1, n_boot=300)
    assert res["boot"]["theta5"]["est"] > 0.4
    assert res["decisions"]["H5"] == "LOOK 1 - SUPPORTED (prospective)"
    interim = pr.evaluate(f, "prospective", look=None, n_boot=50)
    assert interim["decisions"]["H5"] == "INTERIM - NO DECISION"
    assert pr.evaluate(f, "discovery", n_boot=50)["decisions"]["H5"].startswith("IN-SAMPLE")


def test_null_is_not_supported_and_last_look_closes():
    f = synth(cD=0.0, cA=0.0, n_weeks=60, seed=4)
    f["season"] = 2029
    res = pr.evaluate(f, "prospective", look=3, n_boot=200)
    assert res["decisions"]["H5"] == "LOOK 3 - NOT CONFIRMED"


def test_small_groups_never_decide():
    f = synth(cD=3.0, n_weeks=6, per_week=10, seed=5)
    f["season"] = 2027
    res = pr.evaluate(f, "prospective", look=1, n_boot=100)
    assert res["counts"]["n_D"] < pr.MIN_N_PER_GROUP
    assert res["decisions"]["H5"] == "LOOK 1 - INSUFFICIENT SAMPLE"


def test_look_restricts_seasons():
    f = synth(n_weeks=40, seed=6)
    f["season"] = np.where(np.arange(len(f)) < len(f) // 2, 2027, 2028)
    res = pr.evaluate(f, "prospective", look=1, n_boot=20)
    assert res["counts"]["seasons"] == [2027, 2027]


def test_holdout_decision_uses_95_lower_bound():
    boot = {"theta5": dict(est=0.3, se=0.1, q={f"{q:.4f}": v for q, v in zip(pr.QUANTILES, [-.01, .05, .1, .3, .5, .55, .6])}),
            "theta6": dict(est=0.0, se=0.1, q={f"{q:.4f}": v for q, v in zip(pr.QUANTILES, [-.3, -.2, -.15, 0, .15, .2, .3])})}
    dec = pr.decide(boot, dict(n_D=500, n_A=900), "holdout")
    assert dec["H5"].startswith("HOLDOUT - REPLICATED") and dec["H6"] == "HOLDOUT - NOT REPLICATED"
    # the same bootstrap at a prospective look needs the 1.67% bound, which is below zero here
    assert pr.decide(boot, dict(n_D=500, n_A=900), "prospective", look=2)["H5"] == "LOOK 2 - NOT YET SUPPORTED"


def _mo(game, logged, kick, **kw):
    r = dict(record_type="model_output", game_id=game, season=2026, week=16, kickoff_utc=kick, logged_utc=logged,
             model_version="1.2.0-2026W16", params_sha=pr.params_sha(), model_code_sha=pr.FROZEN_MODEL_CODE_SHA,
             pred_margin=3.0, spread_epa=4.0, spread_pts=1.0, line_at_prediction=2.5)
    r.update(kw)
    return r


def test_prospective_frame_eligibility():
    t0 = "2026-12-17T23:00:00+00:00"
    recs = [
        _mo("g1", "2026-12-17T22:00:00+00:00", "2026-12-18T01:15:00+00:00"),                 # before freeze
        _mo("g1", "2026-12-17T23:30:00+00:00", "2026-12-18T01:15:00+00:00", pred_margin=2.0),
        _mo("g1", "2026-12-18T00:30:00+00:00", "2026-12-18T01:15:00+00:00", pred_margin=1.0),  # last pre-kickoff: used
        _mo("g1", "2026-12-18T01:20:00+00:00", "2026-12-18T01:15:00+00:00", pred_margin=9.0),  # after kickoff
        _mo("g2", "2026-12-18T00:00:00+00:00", "2026-12-21T18:00:00+00:00", params_sha="x"),    # wrong params
        _mo("g3", "2026-12-18T00:00:00+00:00", "2026-12-21T18:00:00+00:00", model_code_sha="y"),
        _mo("g4", "2026-12-18T00:00:00+00:00", "2026-12-21T18:00:00+00:00", model_version="1.1.0-2026W15"),
        _mo("g5", "2026-12-18T00:00:00+00:00", "2026-12-21T18:00:00+00:00"),                  # awaiting result
    ]
    games = pd.DataFrame(dict(game_id=["g1", "g2", "g3", "g4", "g5"], result=[7, 3, 3, 3, np.nan],
                              spread_line=[3.0] * 5, game_type=["REG"] * 5))
    f, ex = pr.prospective_frame(recs, games, t0=t0)
    assert list(f.game_id) == ["g1", "g5"]
    assert f.set_index("game_id").loc["g1", "pred"] == 1.0
    assert ex["logged_before_freeze"] == 1 and ex["logged_at_or_after_kickoff"] == 1
    assert ex["params_not_frozen"] == 1 and ex["model_code_not_frozen"] == 1 and ex["model_version_below_1.2.0"] == 1
    assert ex["awaiting_result"] == 1


def test_equivalence_record_admits_new_code_sha():
    recs = [dict(record_type="model_equivalence", protocol_id=pr.PROTOCOL_ID, new_model_code_sha="abc",
                 max_abs_diff=0.0, n_games_compared=2435),
            dict(record_type="model_equivalence", protocol_id=pr.PROTOCOL_ID, new_model_code_sha="bad",
                 max_abs_diff=0.01, n_games_compared=2435)]
    s = pr.accepted_model_shas(recs)
    assert "abc" in s and "bad" not in s and pr.FROZEN_MODEL_CODE_SHA in s


def test_clv_statistics_present_when_line_at_prediction_known():
    f = synth(n_weeks=30, seed=7)
    f["L_pred"] = f.L + np.random.default_rng(8).normal(0, 1, len(f))
    res = pr.evaluate(f, "prospective", n_boot=30)
    assert "theta5_clv" in res["boot"] and res["decisions"]["H5_CLV"] == "INTERIM - NO DECISION"


def test_model_code_sha_is_frozen_value():
    assert pr.model_code_sha() == pr.FROZEN_MODEL_CODE_SHA


def test_frozen_hashes_follow_latest_amendment():
    recs = [dict(record_type="preregistration", protocol_id=pr.PROTOCOL_ID, prereg_code_sha256="a", model_code_sha="m1"),
            dict(record_type="preregistration_amendment", protocol_id=pr.PROTOCOL_ID, prereg_code_sha256="b",
                 amendment_sha256="z", model_code_sha="m2")]
    assert pr.frozen_hashes(recs[:1]) == {"prereg_code_sha256": "a", "model_code_sha": "m1"}
    assert pr.frozen_hashes(recs)["prereg_code_sha256"] == "b" and pr.frozen_hashes(recs)["model_code_sha"] == "m2"


def test_superseded_model_code_not_accepted():
    for sha in pr.SUPERSEDED_MODEL_CODE_SHAS:
        assert sha not in pr.accepted_model_shas([])


def test_schedule_uses_franchise_codes():
    from edge import data
    assert data.FRANCHISE_CODES == {"STL": "LA", "SD": "LAC", "OAK": "LV"}
