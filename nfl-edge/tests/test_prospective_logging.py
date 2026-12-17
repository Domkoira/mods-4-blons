"""v1.2 prospective logging: model_output records must be readable by the frozen evaluator, and
availability records must describe missing markets without filling them in."""
import numpy as np
import pandas as pd

from edge import prereg, scan


def test_logged_model_version_parses_under_frozen_evaluator():
    v = scan.MODEL_VERSION.lstrip("v")
    assert prereg._ver(v) >= prereg.PROSPECTIVE_MIN_MODEL_VERSION
    # the frozen parser cannot read a leading "v"; model_output records must never carry one
    assert prereg._ver("v1.2.0-2026W15") == (0, 0, 0)


def test_params_sha_from_params_json_matches_frozen():
    import json
    assert prereg.params_sha(json.loads((scan.ROOT / "params.json").read_text())) == prereg.params_sha()


def _q(game, market, op, grp, side, line, odds, stale=False, src="espn"):
    return dict(game_id=game, market=market, operator=op, op_group=grp, side=side, line=line, odds=odds,
                stale=stale, frozen=False, verified=not stale, source=src, fetched_utc="2026-12-17T22:00:00+00:00")


def test_availability_statuses():
    now = pd.Timestamp("2026-12-17T22:00:00+00:00")
    games = pd.DataFrame(dict(game_id=["g1", "g2", "g3", "g4"], kick_utc=[now + pd.Timedelta(hours=3)] * 4))
    q = pd.DataFrame([
        _q("g1", "spread", "draftkings", "draftkings", "home", -3, -110), _q("g1", "spread", "draftkings", "draftkings", "away", 3, -110),
        _q("g1", "spread", "fanduel", "flutter", "home", -3, -108), _q("g1", "spread", "fanduel", "flutter", "away", 3, -112),
        _q("g2", "spread", "draftkings", "draftkings", "home", -3, -110),                                   # one side only
        _q("g3", "spread", "draftkings", "draftkings", "home", -3, -110, stale=True),
        _q("g3", "spread", "draftkings", "draftkings", "away", 3, -110, stale=True),
    ])
    hist = pd.DataFrame([dict(_q("g4", "spread", "draftkings", "draftkings", "home", -1, -110), fetched_utc="2026-12-17T20:00:00+00:00")])
    a = {(r["game_id"], r["market"]): r for r in scan.availability_records(games, q, now, history=hist)}
    assert a[("g1", "spread")]["status"] == "MULTI_OPERATOR"
    assert a[("g2", "spread")]["status"] == "ONE_SIDED"
    assert a[("g3", "spread")]["status"] == "STALE_ONLY"
    assert a[("g4", "spread")]["status"] == "UNAVAILABLE"
    assert a[("g4", "spread")]["missing_now_but_seen_before"] == ["draftkings"]
    assert a[("g1", "total")]["status"] == "UNAVAILABLE"
    # same-group operators never count twice
    q2 = q.copy()
    q2.loc[q2.operator == "fanduel", "op_group"] = "draftkings"
    b = {(r["game_id"], r["market"]): r for r in scan.availability_records(games, q2, now)}
    assert b[("g1", "spread")]["status"] == "SINGLE_OPERATOR_GROUP"


def test_classify_used_in_records_is_the_frozen_one():
    assert prereg.classify([5.0], [1.0], [3.0])[0] == "D"
    assert np.isclose(prereg.C2_INTERCEPT + prereg.C2_SLOPE * -10.0, 1.66669949)
