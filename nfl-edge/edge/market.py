"""Price math: American/decimal odds, de-vigging, expected value, Kelly, sensitivities.

Conventions
  * American odds must be finite with |odds| >= 100 (+100 and -100 are both even money).
  * Probabilities passed to EV functions are *unconditional*: p_win + p_push + p_lose = 1.
  * A de-vigged two-way price gives P(side | no push): books price two-way markets
    as if pushes are refunded, so the push mass is excluded from the normalisation.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.optimize import brentq

EPS = 1e-12


class OddsError(ValueError):
    pass


def validate_american(a):
    arr = np.asarray(a, dtype=float)
    if not np.all(np.isfinite(arr)):
        raise OddsError(f"non-finite American odds: {a!r}")
    if np.any(np.abs(arr) < 100):
        raise OddsError(f"American odds must satisfy |odds| >= 100: {a!r}")
    return arr


def american_to_decimal(a):
    a = validate_american(a)
    out = np.where(a > 0, 1 + a / 100.0, 1 + 100.0 / np.abs(a))
    return out if out.ndim else float(out)


def decimal_to_american(d):
    d = float(d)
    if not math.isfinite(d) or d <= 1.0:
        raise OddsError(f"decimal odds must be > 1: {d!r}")
    return (d - 1) * 100.0 if d >= 2.0 else -100.0 / (d - 1)


def implied_prob(a):
    """Vig-inclusive implied probability of a single price."""
    d = american_to_decimal(a)
    return 1.0 / d


def overround(a1, a2):
    return float(implied_prob(a1) + implied_prob(a2) - 1.0)


# ------------------------------------------------------------------ de-vigging (two-way)
def devig_multiplicative(a1, a2):
    q1, q2 = float(implied_prob(a1)), float(implied_prob(a2))
    return q1 / (q1 + q2)


def devig_additive(a1, a2):
    q1, q2 = float(implied_prob(a1)), float(implied_prob(a2))
    return float(np.clip(q1 - (q1 + q2 - 1.0) / 2.0, 0.0, 1.0))


def devig_power(a1, a2):
    """Find k with q1^k + q2^k = 1.  Corrects favourite-longshot bias better than
    multiplicative.  Works for negative overround too (k < 1)."""
    q1, q2 = float(implied_prob(a1)), float(implied_prob(a2))
    if abs(q1 + q2 - 1.0) < EPS:
        return q1
    f = lambda k: q1 ** k + q2 ** k - 1.0
    return q1 ** brentq(f, 0.05, 20.0)


def devig_shin(a1, a2):
    """Shin (1993) insider-trading model.  Defined only for positive overround;
    for zero/negative overround (arbitrage or boosted prices) the multiplicative
    result is returned, because Shin's z would be negative."""
    q = np.array([float(implied_prob(a1)), float(implied_prob(a2))])
    s = q.sum()
    if s <= 1.0 + EPS:
        return float(q[0] / s)

    def p_of(z):
        return (np.sqrt(z ** 2 + 4 * (1 - z) * q ** 2 / s) - z) / (2 * (1 - z))

    z = brentq(lambda z: p_of(z).sum() - 1.0, 0.0, 0.99)
    return float(p_of(z)[0])


def devig_odds_ratio(a1, a2):
    """Cheung (2015) odds-ratio method: q_i/(1-q_i) = c * p_i/(1-p_i) with one c for both sides."""
    q1, q2 = float(implied_prob(a1)), float(implied_prob(a2))
    if abs(q1 + q2 - 1.0) < EPS:
        return q1
    p = lambda q, c: q / (c * (1.0 - q) + q)
    c = brentq(lambda c: p(q1, c) + p(q2, c) - 1.0, 1e-3, 1e3)
    return float(p(q1, c))


DEVIG = dict(multiplicative=devig_multiplicative, additive=devig_additive, power=devig_power, shin=devig_shin,
             odds_ratio=devig_odds_ratio)


def devig(a1, a2, method="power"):
    return DEVIG[method](a1, a2)


# ------------------------------------------------------------------ EV and friends
def _check_probs(p_win, p_push):
    if not (-EPS <= p_win <= 1 + EPS and -EPS <= p_push <= 1 + EPS and p_win + p_push <= 1 + 1e-9):
        raise ValueError(f"invalid probabilities p_win={p_win}, p_push={p_push}")


def ev_per_unit(p_win, p_push, american):
    """Expected profit per 1 unit staked; pushes refunded."""
    _check_probs(p_win, p_push)
    d = float(american_to_decimal(american))
    return p_win * (d - 1.0) - (1.0 - p_win - p_push)


def breakeven_win_prob(american, p_push=0.0):
    """Unconditional win probability at which EV = 0."""
    return (1.0 - p_push) / float(american_to_decimal(american))


def min_decimal_for_ev(p_win, p_push, ev_target=0.0):
    """Smallest decimal odds with EV >= ev_target.  None if p_win == 0."""
    _check_probs(p_win, p_push)
    if p_win <= EPS:
        return None
    return 1.0 + (ev_target + 1.0 - p_win - p_push) / p_win


def min_american_for_ev(p_win, p_push, ev_target=0.0):
    d = min_decimal_for_ev(p_win, p_push, ev_target)
    if d is None or d <= 1.0 + EPS:
        return None
    return decimal_to_american(d)


def ev_sensitivity(american):
    """dEV / d(p_win) holding p_push fixed = decimal odds (EV change per +1.0 of probability)."""
    return float(american_to_decimal(american))


def kelly_fraction(p_win, p_push, american):
    """Log-optimal stake fraction with refunded pushes:
       maximise p*log(1+b f) + q*log(1-f)  =>  f* = (b p - q) / (b (p + q))."""
    _check_probs(p_win, p_push)
    b = float(american_to_decimal(american)) - 1.0
    q = 1.0 - p_win - p_push
    if p_win + q <= EPS:
        return 0.0
    return max(0.0, (b * p_win - q) / (b * (p_win + q)))
