"""Price math: conversions, de-vigging, EV, break-even, minimum odds, Kelly."""
import math

import numpy as np
import pytest
from scipy.optimize import minimize_scalar

from edge import market as mk

GRID = [-1000, -500, -250, -200, -150, -120, -110, -105, -101, -100, 100, 101, 105, 110, 120, 150, 200, 250, 500, 1000]


# ---------------------------------------------------------------- conversions
@pytest.mark.parametrize("am,dec", [(-110, 1 + 100 / 110), (150, 2.5), (100, 2.0), (-100, 2.0), (-200, 1.5), (300, 4.0)])
def test_american_to_decimal_known(am, dec):
    assert mk.american_to_decimal(am) == pytest.approx(dec, abs=1e-12)


def test_american_to_decimal_scalar_returns_float_and_vectorises():
    assert isinstance(mk.american_to_decimal(-110), float)
    np.testing.assert_allclose(mk.american_to_decimal([-110, 150]), [1 + 100 / 110, 2.5])


@pytest.mark.parametrize("am", GRID)
def test_roundtrip_american_decimal(am):
    back = mk.decimal_to_american(mk.american_to_decimal(am))
    # +100 and -100 are the same price (decimal 2.0); the canonical form is +100
    assert back == pytest.approx(100.0 if abs(am) == 100 else am, abs=1e-9)


@pytest.mark.parametrize("bad", [50, -50, 0, 99.9, -99.9, float("nan"), float("inf"), -float("inf")])
def test_invalid_american_rejected(bad):
    """Audit A1: the old converter returned 1.5 for '+50', 3.0 for '-50', inf for 0 and nan for nan."""
    with pytest.raises(mk.OddsError):
        mk.american_to_decimal(bad)


@pytest.mark.parametrize("bad", [1.0, 0.5, 0.0, float("nan"), float("inf")])
def test_invalid_decimal_rejected(bad):
    with pytest.raises(mk.OddsError):
        mk.decimal_to_american(bad)


def test_implied_prob_and_overround():
    assert mk.implied_prob(-110) == pytest.approx(110 / 210)
    assert mk.implied_prob(150) == pytest.approx(0.4)
    assert mk.overround(-110, -110) == pytest.approx(2 * 110 / 210 - 1)
    assert mk.overround(100, 100) == pytest.approx(0.0)
    assert mk.overround(110, 110) < 0


# ---------------------------------------------------------------- de-vigging
PAIRS = [(-110, -110), (-105, -115), (-200, 170), (-400, 320), (-800, 550), (130, -150), (-120, 100), (-102, -108)]


@pytest.mark.parametrize("method", list(mk.DEVIG))
@pytest.mark.parametrize("a,b", PAIRS)
def test_devig_normalises(method, a, b):
    p, q = mk.devig(a, b, method), mk.devig(b, a, method)
    assert 0 < p < 1
    assert p + q == pytest.approx(1.0, abs=1e-9)


@pytest.mark.parametrize("method", list(mk.DEVIG))
def test_devig_symmetric_price_is_half(method):
    assert mk.devig(-110, -110, method) == pytest.approx(0.5)


def test_devig_multiplicative_known():
    q1, q2 = 200 / 300, 100 / 270
    assert mk.devig_multiplicative(-200, 170) == pytest.approx(q1 / (q1 + q2))


def test_devig_power_solves_its_equation():
    q1, q2 = mk.implied_prob(-400), mk.implied_prob(320)
    p = mk.devig_power(-400, 320)
    k = math.log(p) / math.log(q1)
    assert q1 ** k + q2 ** k == pytest.approx(1.0, abs=1e-9)


@pytest.mark.parametrize("a,b", [(-200, 170), (-400, 320), (-800, 550)])
def test_power_and_shin_shift_vig_toward_longshot(a, b):
    """Favourite-longshot correction: power & Shin give the favourite MORE fair probability
    than proportional (multiplicative) de-vigging."""
    m = mk.devig_multiplicative(a, b)
    assert mk.devig_power(a, b) > m
    assert mk.devig_shin(a, b) > m


@pytest.mark.parametrize("a,b", [(110, 110), (120, 105), (-100, 105)])
def test_devig_negative_or_zero_overround_does_not_crash(a, b):
    """Audit A3: Shin raised ValueError on boosted / arbitrage prices (overround <= 0)."""
    for method in mk.DEVIG:
        p, q = mk.devig(a, b, method), mk.devig(b, a, method)
        assert p + q == pytest.approx(1.0, abs=1e-9)


def test_devig_additive_clips():
    assert 0.0 <= mk.devig_additive(-5000, 2500) <= 1.0


# ---------------------------------------------------------------- EV
def test_ev_known_values():
    assert mk.ev_per_unit(0.5, 0.0, -110) == pytest.approx(0.5 * 100 / 110 - 0.5)
    assert mk.ev_per_unit(0.48, 0.04, -110) == pytest.approx(0.48 * 100 / 110 - 0.48)
    assert mk.ev_per_unit(0.4, 0.0, 150) == pytest.approx(0.0)


def test_ev_push_is_refunded_not_lost():
    a = mk.ev_per_unit(0.47, 0.06, -110)
    b = mk.ev_per_unit(0.47, 0.0, -110)
    assert a - b == pytest.approx(0.06)


def test_ev_matches_settlement_simulation():
    """EV formula and settlement P&L agree (cross-module)."""
    from edge import settlement as st
    rng = np.random.default_rng(3)
    p_win, p_push, odds = 0.47, 0.06, -105
    u = rng.random(400000)
    outcomes = np.where(u < p_win, "win", np.where(u < p_win + p_push, "push", "loss"))
    sim = np.mean([st.pnl(o, odds) for o in outcomes[:200000]])
    assert sim == pytest.approx(mk.ev_per_unit(p_win, p_push, odds), abs=0.006)


@pytest.mark.parametrize("pw,pp", [(1.1, 0.0), (-0.1, 0.0), (0.7, 0.4), (0.5, -0.2)])
def test_ev_rejects_invalid_probabilities(pw, pp):
    with pytest.raises(ValueError):
        mk.ev_per_unit(pw, pp, -110)


@pytest.mark.parametrize("am", GRID)
@pytest.mark.parametrize("push", [0.0, 0.03, 0.1])
def test_breakeven_gives_zero_ev(am, push):
    p = mk.breakeven_win_prob(am, push)
    if p + push <= 1:
        assert mk.ev_per_unit(p, push, am) == pytest.approx(0.0, abs=1e-12)


@pytest.mark.parametrize("pw,pp,target", [(0.52, 0.0, 0.0), (0.52, 0.0, 0.01), (0.47, 0.06, 0.01), (0.2, 0.0, 0.0), (0.85, 0.0, 0.01)])
def test_min_odds_hits_target(pw, pp, target):
    d = mk.min_decimal_for_ev(pw, pp, target)
    a = mk.min_american_for_ev(pw, pp, target)
    assert mk.ev_per_unit(pw, pp, a) == pytest.approx(target, abs=1e-9)
    assert mk.american_to_decimal(a) == pytest.approx(d)


def test_min_odds_none_when_impossible():
    assert mk.min_american_for_ev(0.0, 0.0, 0.0) is None
    assert mk.min_decimal_for_ev(0.0, 0.0) is None


def test_ev_sensitivity_is_decimal_odds():
    h = 1e-6
    d = (mk.ev_per_unit(0.5 + h, 0.02, 120) - mk.ev_per_unit(0.5 - h, 0.02, 120)) / (2 * h)
    assert d == pytest.approx(mk.ev_sensitivity(120), rel=1e-6)


# ---------------------------------------------------------------- Kelly
@pytest.mark.parametrize("pw,pp,am", [(0.45, 0.10, 110), (0.55, 0.0, -110), (0.30, 0.0, 300), (0.52, 0.05, -105)])
def test_kelly_is_log_optimal_with_pushes(pw, pp, am):
    """Audit A2: old code gave 0.0409 for (0.45, push 0.10, +110); exact optimum is 0.0455."""
    b = mk.american_to_decimal(am) - 1
    q = 1 - pw - pp
    res = minimize_scalar(lambda f: -(pw * np.log1p(b * f) + q * np.log1p(-f)), bounds=(0, 0.99), method="bounded",
                          options=dict(xatol=1e-10))
    assert mk.kelly_fraction(pw, pp, am) == pytest.approx(max(res.x, 0.0), abs=1e-6)


def test_kelly_regression_value_and_classic_case():
    assert mk.kelly_fraction(0.45, 0.10, 110) == pytest.approx(0.04545, abs=1e-4)
    b = 100 / 110
    assert mk.kelly_fraction(0.55, 0.0, -110) == pytest.approx((b * 0.55 - 0.45) / b)


def test_kelly_zero_for_negative_edge():
    assert mk.kelly_fraction(0.5, 0.0, -110) == 0.0


# ---------------------------------------------------------------- odds-ratio de-vig (v1.2)
@pytest.mark.parametrize("a1,a2", [(-110, -110), (-150, 130), (-400, 320), (-105, -115), (250, -300), (-110, 105)])
def test_odds_ratio_devig_properties(a1, a2):
    p1 = mk.devig_odds_ratio(a1, a2)
    p2 = mk.devig_odds_ratio(a2, a1)
    assert 0 < p1 < 1 and p1 + p2 == pytest.approx(1, abs=1e-9)
    q1, q2 = mk.implied_prob(a1), mk.implied_prob(a2)
    # same ordering as the raw implied probabilities, and between multiplicative and the raw price for the favourite
    assert (p1 - 0.5) * (q1 - q2) >= -1e-12
    c = (q1 / (1 - q1)) / (p1 / (1 - p1))
    c2 = (q2 / (1 - q2)) / (p2 / (1 - p2))
    assert c == pytest.approx(c2, rel=1e-6)          # one odds ratio for both sides


def test_odds_ratio_in_devig_registry():
    assert "odds_ratio" in mk.DEVIG and mk.devig(-150, 130, "odds_ratio") == mk.devig_odds_ratio(-150, 130)
