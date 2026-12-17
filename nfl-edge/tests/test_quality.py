"""Quote quality: invalid prices, fetch age, cross-operator lag, side skew, outliers, frozen lines."""
import pandas as pd
import pytest

from edge import quality
from tests.conftest import quote, two_way

NOW = pd.Timestamp("2026-12-17T20:05:00Z")


def df(rows):
    return pd.DataFrame(rows)


def test_invalid_odds_dropped_and_counted():
    rows = two_way("draftkings", "spread", 3.0, -110, -110) + [quote("fanduel", "spread", "home", 3.0, 50),
                                                                quote("fanduel", "spread", "away", 3.0, "n/a")]
    q = quality.annotate(df(rows), now=NOW)
    assert len(q) == 2
    assert q.attrs["dropped_invalid"] == 2


def test_fetch_age_makes_stale_and_unverified():
    rows = two_way("draftkings", "spread", 3.0, -110, -110, fetched="2026-12-17T19:00:00+00:00")
    q = quality.annotate(df(rows), now=NOW)
    assert q.stale.all()
    assert not q.verified.any()
    assert any(f.startswith("FETCH_AGE") for f in q.quality_flags.iloc[0])


def test_fresh_quotes_pass():
    q = quality.annotate(df(two_way("draftkings", "spread", 3.0, -110, -110)), now=NOW)
    assert not q.stale.any() and q.verified.all()


def test_lag_behind_freshest_operator():
    rows = two_way("draftkings", "spread", 3.0, -110, -110, updated="2026-12-17T20:00:00Z") + \
        two_way("fanduel", "spread", 3.0, -110, -110, updated="2026-12-17T19:40:00Z")
    q = quality.annotate(df(rows), now=NOW)
    fd = q[q.operator == "fanduel"]
    assert fd.stale.all()
    assert fd.lag_min.iloc[0] == pytest.approx(20)
    assert not q[q.operator == "draftkings"].stale.any()


def test_side_skew_flagged():
    rows = [quote("draftkings", "spread", "home", 3.0, -110, updated="2026-12-17T20:00:00Z"),
            quote("draftkings", "spread", "away", 3.0, -110, updated="2026-12-17T19:55:00Z")]
    q = quality.annotate(df(rows), now=NOW, max_lag_minutes=60)
    assert q.stale.all()
    assert any(f.startswith("SIDE_SKEW") for f in q.quality_flags.iloc[0])


def test_outlier_flagged_but_not_stale():
    rows = (two_way("draftkings", "spread", 3.0, -110, -110) + two_way("fanduel", "spread", 3.0, -108, -112)
            + two_way("betmgm", "spread", 3.0, -112, -108) + two_way("caesars", "spread", 3.0, 150, -180))
    q = quality.annotate(df(rows), now=NOW)
    cz = q[q.operator == "caesars"]
    assert abs(cz.outlier_z.iloc[0]) > quality.OUTLIER_Z
    assert not cz.stale.any()
    assert any(f.startswith("OUTLIER_Z") for f in cz.quality_flags.iloc[0])


def test_frozen_line_detected():
    hist = []
    for t, o in (("19:00", -110), ("19:20", -150), ("19:40", -180)):
        ts = f"2026-12-17T{t}:00+00:00"
        hist += two_way("draftkings", "spread", 3.0, -110, -110, fetched=ts)      # never moves
        hist += two_way("fanduel", "spread", 3.0, o, -o if o < -100 else -110, fetched=ts)
        hist += two_way("betmgm", "spread", 3.0, o, -o if o < -100 else -110, fetched=ts)
    now_rows = two_way("draftkings", "spread", 3.0, -110, -110) + two_way("fanduel", "spread", 3.0, -180, 155)
    q = quality.annotate(df(now_rows), now=NOW, history=df(hist))
    assert q[(q.operator == "draftkings") & (q.side == "home")].frozen.iloc[0]
    assert not q[q.operator == "fanduel"].frozen.any()


def test_timestamp_report():
    rows = two_way("draftkings", "spread", 3.0, -110, -110, updated="2026-12-17T20:00:00Z") + \
        two_way("fanduel", "spread", 3.0, -110, -110, fetched="2026-12-17T20:03:00+00:00")
    rep = quality.snapshot_timestamp_report(quality.annotate(df(rows), now=NOW))
    assert rep["n"] == 4
    assert rep["fetch_span_min"] == pytest.approx(3)
    assert rep["book_updated_available"] == pytest.approx(0.5)
    assert rep["operators"] == ["draftkings", "fanduel"]


def test_empty_input():
    assert quality.annotate(pd.DataFrame(), now=NOW).empty
