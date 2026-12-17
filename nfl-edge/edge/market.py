"""Price math: American odds, de-vigging, expected value."""
from __future__ import annotations

import numpy as np
from scipy.optimize import brentq


def american_to_decimal(a):
    a = np.asarray(a, dtype=float)
    return np.where(a > 0, 1 + a / 100.0, 1 + 100.0 / np.abs(a))


def implied_prob(a):
    return 1.0 / american_to_decimal(a)


def overround(a1, a2):
    return implied_prob(a1) + implied_prob(a2) - 1.0


def devig_multiplicative(a1, a2):
    q1, q2 = implied_prob(a1), implied_prob(a2)
    return q1 / (q1 + q2)


def devig_power(a1, a2):
    """Power method: find k with q1^k + q2^k = 1. Handles favourite-longshot bias better."""
    q1, q2 = float(implied_prob(a1)), float(implied_prob(a2))
    f = lambda k: q1 ** k + q2 ** k - 1.0
    k = brentq(f, 0.5, 3.0)
    return q1 ** k


def devig_shin(a1, a2):
    q = np.array([float(implied_prob(a1)), float(implied_prob(a2))])
    s = q.sum()

    def p_of(z):
        return (np.sqrt(z ** 2 + 4 * (1 - z) * q ** 2 / s) - z) / (2 * (1 - z))

    z = brentq(lambda z: p_of(z).sum() - 1.0, 0.0, 0.4)
    return float(p_of(z)[0])


def ev_per_unit(p_win, p_push, american):
    """Expected profit per 1 unit staked, pushes refunded."""
    d = float(american_to_decimal(american))
    p_lose = 1.0 - p_win - p_push
    return p_win * (d - 1.0) - p_lose


def breakeven_win_prob(american, p_push=0.0):
    """Win probability needed for EV = 0 given push probability."""
    d = float(american_to_decimal(american))
    return (1.0 - p_push) / d


def kelly_fraction(p_win, p_push, american):
    d = float(american_to_decimal(american))
    b = d - 1.0
    p_lose = 1.0 - p_win - p_push
    f = (b * p_win - p_lose) / b
    return max(0.0, f)
