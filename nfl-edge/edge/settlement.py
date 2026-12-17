"""Settlement rules.  Rules differ by operator, so they are explicit data, not
assumptions buried in grading code.  EDGE grades with DEFAULT_RULES and records
the rule-set version on every result record.

NFL game markets (standard US sportsbook house rules):
  * Overtime counts for spreads, totals and moneylines.
  * Spread / total: an exact landing on an integer line is a PUSH (stake refunded).
  * Two-way moneyline: a tie is a PUSH (refund).  (A three-way market would grade it a loss.)
  * A game not played within RULES.postpone_hours of scheduled kickoff is VOID.

Player props (not in EDGE's scan universe yet; rules defined so they can be audited and tested):
  * The player must take at least one snap/play, otherwise VOID (DNP).
  * Over/under with exact landing on an integer line is a PUSH.
  * Official stats as of settlement time; later stat corrections do not re-grade.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import market as mk


@dataclass(frozen=True)
class Rules:
    version: str = "edge-default-1"
    ml_tie: str = "push"            # "push" (2-way refund) | "loss" (3-way)
    postpone_hours: float = 36.0
    prop_requires_participation: bool = True


DEFAULT_RULES = Rules()
OUTCOMES = ("win", "loss", "push", "void")


def _sign_outcome(x):
    return "win" if x > 0 else ("loss" if x < 0 else "push")


def settle_spread(home_score, away_score, side, home_line):
    """home_line: nflverse convention = handicap of the home team's margin
    (positive = home favoured).  Home covers if (home - away) > home_line."""
    diff = (home_score - away_score) - home_line
    return _sign_outcome(diff if side == "home" else -diff)


def settle_total(home_score, away_score, side, line):
    diff = (home_score + away_score) - line
    return _sign_outcome(diff if side == "over" else -diff)


def settle_moneyline(home_score, away_score, side, rules: Rules = DEFAULT_RULES):
    m = home_score - away_score
    if m == 0:
        return "push" if rules.ml_tie == "push" else "loss"
    return _sign_outcome(m if side == "home" else -m)


def settle_player_prop(stat_value, line, side, participated: bool, rules: Rules = DEFAULT_RULES):
    if rules.prop_requires_participation and not participated:
        return "void"
    if stat_value is None or (isinstance(stat_value, float) and np.isnan(stat_value)):
        raise ValueError("participated but no official stat value: cannot settle")
    diff = stat_value - line
    return _sign_outcome(diff if side == "over" else -diff)


def settle_game_status(hours_after_kickoff_played: float | None, rules: Rules = DEFAULT_RULES):
    """None = not played at all.  Returns 'void' when the bet must be refunded, else None."""
    if hours_after_kickoff_played is None or hours_after_kickoff_played > rules.postpone_hours:
        return "void"
    return None


def pnl(outcome, american, stake=1.0):
    if outcome not in OUTCOMES:
        raise ValueError(outcome)
    if outcome in ("push", "void"):
        return 0.0
    return stake * (float(mk.american_to_decimal(american)) - 1.0) if outcome == "win" else -stake


def settle_record(rec: dict, home_score, away_score, rules: Rules = DEFAULT_RULES):
    m = rec["market"]
    if m == "spread":
        return settle_spread(home_score, away_score, rec["side"], rec["line"])
    if m == "total":
        return settle_total(home_score, away_score, rec["side"], rec["line"])
    if m == "moneyline":
        return settle_moneyline(home_score, away_score, rec["side"], rules)
    raise ValueError(f"unsupported market for game settlement: {m}")
