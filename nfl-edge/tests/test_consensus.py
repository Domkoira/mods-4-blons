"""Consensus pricing: operator independence, verification, staleness, never fabricate."""
import pandas as pd
import pytest

from edge import market as mk
from edge.odds import operator_of, OPERATORS
from edge.posterior import consensus
from tests.conftest import quote, two_way


def df(rows):
    return pd.DataFrame(rows)


def test_operator_registry_groups():
    assert operator_of("the-odds-api", "williamhill_us")["op_group"] == operator_of("the-odds-api", "caesars")["op_group"]
    assert operator_of("the-odds-api", "betrivers")["op_group"] == operator_of("the-odds-api", "unibet_us")["op_group"]
    assert operator_of("the-odds-api", "pinnacle")["sharp"] is True
    unk = operator_of("x", "Some New Book")
    assert unk["checked"] is False and unk["op_group"] == unk["operator"]
    snap = operator_of("nflverse/nfldata games.csv", "snapshot(unknown book)")
    assert snap["op_group"] == "unknown_snapshot"
    assert operator_of("espn", "DraftKings")["operator"] == "draftkings"
    for key, (op, grp, sharp, checked) in OPERATORS.items():
        assert isinstance(sharp, bool) and isinstance(checked, bool)


def test_two_feeds_of_same_book_count_once():
    """Audit A4: DraftKings via ESPN + the unverified nflverse snapshot used to count as
    TWO verified books.  Now: snapshot excluded, one operator."""
    rows = two_way("DraftKings", "spread", 3.0, -110, -110, source="espn") + \
        two_way("snapshot(unknown book)", "spread", 3.0, -112, -108, source="nflverse/nfldata games.csv", verified=False)
    c = consensus(df(rows), "spread", "home", "away")
    assert c["n_verified_operators"] == 1
    assert c["operators"] == ["draftkings"]


def test_same_group_operators_are_one_independent_source():
    rows = two_way("betrivers", "spread", 3.0, -110, -110) + two_way("unibet_us", "spread", 3.0, -108, -112)
    c = consensus(df(rows), "spread", "home", "away")
    assert c["n_books"] == 2
    assert c["n_independent_operators"] == 1


def test_independent_operators_counted():
    rows = two_way("draftkings", "spread", 3.0, -110, -110) + two_way("fanduel", "spread", 3.0, -105, -115) + \
        two_way("williamhill_us", "spread", 3.0, -110, -110) + two_way("caesars", "spread", 3.0, -110, -110)
    c = consensus(df(rows), "spread", "home", "away")
    assert c["n_independent_operators"] == 3
    assert set(c["groups"]) == {"draftkings", "flutter", "caesars"}


def test_missing_side_is_never_imputed():
    rows = [quote("draftkings", "spread", "home", 3.0, -110), quote("fanduel", "spread", "home", 3.0, -105)]
    assert consensus(df(rows), "spread", "home", "away") is None
    rows += [quote("fanduel", "spread", "away", 3.0, -115)]
    c = consensus(df(rows), "spread", "home", "away")
    assert c["operators"] == ["fanduel"]   # draftkings has only one side -> contributes nothing


def test_sides_must_come_from_same_snapshot():
    rows = [quote("draftkings", "spread", "home", 3.0, -110, fetched="2026-12-17T20:00:00+00:00"),
            quote("draftkings", "spread", "away", 3.0, -110, fetched="2026-12-17T19:00:00+00:00")]
    assert consensus(df(rows), "spread", "home", "away") is None


def test_latest_snapshot_per_operator():
    rows = two_way("draftkings", "moneyline", None, -150, 130, fetched="2026-12-17T19:00:00+00:00") + \
        two_way("draftkings", "moneyline", None, -200, 170, fetched="2026-12-17T20:00:00+00:00")
    c = consensus(df(rows), "moneyline", "home", "away")
    assert c["fair"] == pytest.approx(mk.devig_power(-200, 170))


def test_modal_line_and_off_line_quotes_excluded():
    rows = two_way("draftkings", "spread", 3.0, -110, -110) + two_way("fanduel", "spread", 3.0, -115, -105) + \
        two_way("betmgm", "spread", 3.5, -105, -115)
    c = consensus(df(rows), "spread", "home", "away")
    assert c["line"] == 3.0
    assert "betmgm" not in c["operators"]


def test_stale_quotes_excluded():
    q = df(two_way("draftkings", "spread", 3.0, -110, -110) + two_way("fanduel", "spread", 3.0, -130, 110))
    q["stale"] = [False, False, True, True]
    c = consensus(q, "spread", "home", "away")
    assert c["operators"] == ["draftkings"]


def test_sharp_anchor_used_when_present():
    rows = two_way("draftkings", "spread", 3.0, -120, 100) + two_way("fanduel", "spread", 3.0, -120, 100) + \
        two_way("pinnacle", "spread", 3.0, -104, -106)
    c = consensus(df(rows), "spread", "home", "away")
    assert c["fair_source"] == "sharp"
    assert c["fair"] == pytest.approx(mk.devig_power(-104, -106))


def test_median_across_operators_without_sharp():
    rows = two_way("draftkings", "total", 44.5, -110, -110) + two_way("fanduel", "total", 44.5, -120, 100) + \
        two_way("betmgm", "total", 44.5, -105, -115)
    c = consensus(df(rows), "total", "over", "under")
    assert c["fair"] == pytest.approx(0.5)
    assert c["fair_dispersion"] > 0


def test_unverified_only_still_returns_but_zero_verified():
    rows = two_way("snapshot(unknown book)", "spread", 3.0, -110, -110, source="nflverse/nfldata games.csv", verified=False)
    c = consensus(df(rows), "spread", "home", "away")
    assert c is not None and c["n_verified_operators"] == 0


@pytest.mark.parametrize("method", ["power", "multiplicative", "shin", "additive"])
def test_devig_method_selectable(method):
    rows = two_way("draftkings", "moneyline", None, -400, 320)
    c = consensus(df(rows), "moneyline", "home", "away", method=method)
    assert c["fair"] == pytest.approx(mk.devig(-400, 320, method))


# ---------------------------------------------------------------- v1.2 ownership / pricing independence
def test_registry_conservative_groups():
    g = lambda k: operator_of("the-odds-api", k)["op_group"]
    assert g("hardrockbet") == g("betrivers") == g("betparx") == g("ballybet") == "kambi"   # Kambi-priced
    assert g("fanduel") == g("betfair_ex_eu") == "flutter"                                    # same owner
    assert g("lowvig") == g("betonlineag") == g("sportsbetting_ag")
    assert g("williamhill_us") == g("caesars")
    assert operator_of("the-odds-api", "espnbet")["checked"] is False                         # brand ambiguous since 2025-12


def test_unchecked_operator_never_counts_as_independent():
    rows = two_way("DraftKings", "spread", 3.0, -110, -110, source="espn") + two_way("fliff", "spread", 3.0, -105, -115)
    c = consensus(df(rows), "spread", "home", "away")
    assert c["n_books"] == 2 and c["n_independent_operators"] == 1
    assert c["unchecked_operators"] == ["fliff"] and c["n_groups_incl_unchecked"] == 2


def test_two_checked_groups_count_twice():
    rows = two_way("DraftKings", "spread", 3.0, -110, -110, source="espn") + two_way("fanduel", "spread", 3.0, -108, -112)
    c = consensus(df(rows), "spread", "home", "away")
    assert c["n_independent_operators"] == 2 and c["unchecked_operators"] == []


def test_registry_fields_complete():
    from edge.odds import REGISTRY
    for k, v in REGISTRY.items():
        assert {"operator", "owner", "pricing", "group", "sharp", "checked", "active", "region", "note"} <= set(v), k
