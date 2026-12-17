"""Settlement rules: spreads, totals, moneylines (ties), props (DNP), postponements, P&L."""
import pandas as pd
import pytest

from edge import settlement as st
from tests.conftest import requires_data, data_dir


# nflverse convention: spread_line = handicap on the HOME margin, positive = home favoured.
@pytest.mark.parametrize("h,a,line,home,away", [
    (24, 20, 3, "win", "loss"),      # home -3 wins by 4
    (23, 20, 3, "push", "push"),     # exact landing
    (22, 20, 3, "loss", "win"),
    (17, 20, -3.5, "win", "loss"),   # home +3.5 loses by 3 -> covers
    (16, 20, -3.5, "loss", "win"),
    (20, 20, 0, "push", "push"),     # pick'em tie
    (31, 30, 1.5, "loss", "win"),
])
def test_spread(h, a, line, home, away):
    assert st.settle_spread(h, a, "home", line) == home
    assert st.settle_spread(h, a, "away", line) == away


@pytest.mark.parametrize("h,a,line,over,under", [(24, 21, 45.5, "loss", "win"), (24, 20, 44, "push", "push"), (30, 20, 44, "win", "loss")])
def test_total(h, a, line, over, under):
    assert st.settle_total(h, a, "over", line) == over
    assert st.settle_total(h, a, "under", line) == under


def test_moneyline_and_ties():
    """Audit A6: a tie refunds a two-way moneyline; a three-way rule set grades it a loss."""
    assert st.settle_moneyline(20, 17, "home") == "win"
    assert st.settle_moneyline(20, 17, "away") == "loss"
    assert st.settle_moneyline(20, 20, "home") == "push"
    assert st.settle_moneyline(20, 20, "away") == "push"
    three_way = st.Rules(version="3way", ml_tie="loss")
    assert st.settle_moneyline(20, 20, "home", three_way) == "loss"


def test_player_props():
    assert st.settle_player_prop(None, 249.5, "over", participated=False) == "void"
    assert st.settle_player_prop(250, 249.5, "over", participated=True) == "win"
    assert st.settle_player_prop(250, 249.5, "under", participated=True) == "loss"
    assert st.settle_player_prop(5, 5, "over", participated=True) == "push"
    with pytest.raises(ValueError):
        st.settle_player_prop(None, 5, "over", participated=True)
    lenient = st.Rules(version="action", prop_requires_participation=False)
    assert st.settle_player_prop(0, 0.5, "under", participated=False, rules=lenient) == "win"


def test_game_status_void():
    assert st.settle_game_status(None) == "void"
    assert st.settle_game_status(40) == "void"
    assert st.settle_game_status(0) is None
    assert st.settle_game_status(30) is None


def test_pnl():
    assert st.pnl("win", 150) == pytest.approx(1.5)
    assert st.pnl("win", -110, stake=2) == pytest.approx(2 * 100 / 110)
    assert st.pnl("loss", -110) == -1
    assert st.pnl("push", -110) == 0
    assert st.pnl("void", 500) == 0
    with pytest.raises(ValueError):
        st.pnl("half-win", -110)


def test_settle_record_dispatch():
    assert st.settle_record(dict(market="spread", side="away", line=3), 23, 21) == "win"
    assert st.settle_record(dict(market="total", side="over", line=44), 23, 21) == "push"
    assert st.settle_record(dict(market="moneyline", side="home", line=None), 23, 21) == "win"
    with pytest.raises(ValueError):
        st.settle_record(dict(market="player_pass_yds", side="over", line=250), 23, 21)


@requires_data
def test_settlement_consistent_with_history():
    """Every completed game since 1999: our settlement agrees with nflverse result/total fields,
    and the schedule's result/total agree with its own scores (score integrity)."""
    g = pd.read_csv(data_dir() / "games.csv")
    g = g[g.result.notna() & g.spread_line.notna() & g.total_line.notna()]
    assert ((g.home_score - g.away_score) == g.result).all()
    assert ((g.home_score + g.away_score) == g.total).all()
    exp_home = g.result.gt(g.spread_line).map({True: "win", False: "loss"}).where(g.result != g.spread_line, "push")
    got = [st.settle_spread(r.home_score, r.away_score, "home", r.spread_line) for r in g.itertuples()]
    assert (pd.Series(got, index=g.index) == exp_home).all()
    exp_over = g.total.gt(g.total_line).map({True: "win", False: "loss"}).where(g.total != g.total_line, "push")
    got = [st.settle_total(r.home_score, r.away_score, "over", r.total_line) for r in g.itertuples()]
    assert (pd.Series(got, index=g.index) == exp_over).all()
