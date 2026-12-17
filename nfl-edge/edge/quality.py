"""Quote quality: validity, freshness, staleness, skew, outliers, frozen lines.

annotate() never changes a price.  It drops only impossible quotes (|odds| < 100,
non-numeric) and adds diagnostic columns:

  age_min            minutes since we fetched it
  book_age_min       minutes since the operator last updated it (if the feed says)
  lag_min            minutes behind the freshest operator on the same game-market
  side_skew_min      timestamp gap between the two sides of one operator's market
  outlier_z          robust z of this operator's no-vig prob vs other operators (logit space)
  frozen             unchanged over >= K snapshots while other operators moved
  stale              any staleness reason applies -> excluded from consensus & best price
  quality_flags      list of reasons
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.special import logit

from . import market as mk

MAX_AGE_MIN = 30
MAX_LAG_MIN = 10
MAX_SIDE_SKEW_MIN = 2
OUTLIER_Z = 3.5
FROZEN_SNAPSHOTS = 3
FROZEN_CONSENSUS_MOVE = 0.02


def _valid_odds(x):
    try:
        mk.validate_american(x)
        return True
    except (mk.OddsError, TypeError, ValueError):
        return False


def annotate(q: pd.DataFrame, now=None, max_age_minutes=MAX_AGE_MIN, max_lag_minutes=MAX_LAG_MIN,
             history: pd.DataFrame | None = None) -> pd.DataFrame:
    if q is None or q.empty:
        return q
    now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    q = q.copy()
    q["odds"] = pd.to_numeric(q.odds, errors="coerce")
    ok = q.odds.apply(_valid_odds)
    q.attrs["dropped_invalid"] = int((~ok).sum())
    q = q[ok].copy()
    flags = [[] for _ in range(len(q))]
    q = q.reset_index(drop=True)

    fetched = pd.to_datetime(q.fetched_utc, utc=True, errors="coerce")
    upd = pd.to_datetime(q.book_updated_utc, utc=True, errors="coerce")
    q["age_min"] = (now - fetched).dt.total_seconds() / 60
    q["book_age_min"] = (now - upd).dt.total_seconds() / 60
    fresh = upd.groupby([q.game_id, q.market]).transform("max")
    q["lag_min"] = (fresh - upd).dt.total_seconds() / 60
    keys = ["game_id", "market", "operator", "fetched_utc"]
    q["side_skew_min"] = (upd.groupby([q[k] for k in keys]).transform("max")
                          - upd.groupby([q[k] for k in keys]).transform("min")).dt.total_seconds() / 60

    # robust outlier z of each operator's no-vig probability vs the others
    q["fair_pos"] = np.nan
    q["outlier_z"] = np.nan
    pos_side = {"spread": "home", "total": "over", "moneyline": "home"}
    neg_side = {"spread": "away", "total": "under", "moneyline": "away"}
    for (gid, m), b in q.groupby(["game_id", "market"]):
        fair = {}
        for (op, line), ob in b.groupby(["operator", b.line.fillna(-999.0)]):
            p, n = ob[ob.side == pos_side[m]], ob[ob.side == neg_side[m]]
            if len(p) and len(n):
                fair[(op, line)] = mk.devig_power(p.odds.iloc[-1], n.odds.iloc[-1])
        if len(fair) >= 3:
            for (op, line), f in fair.items():
                same_line = [v for (o, l), v in fair.items() if l == line and o != op]
                if len(same_line) >= 2:
                    others = logit(np.clip(same_line, 1e-4, 1 - 1e-4))
                    mad = np.median(np.abs(others - np.median(others))) * 1.4826 + 0.02
                    z = (logit(np.clip(f, 1e-4, 1 - 1e-4)) - np.median(others)) / mad
                    idx = b.index[(b.operator == op) & (b.line.fillna(-999.0) == line)]
                    q.loc[idx, "outlier_z"] = z
                    q.loc[idx, "fair_pos"] = f

    q["frozen"] = False
    if history is not None and len(history):
        q["frozen"] = _frozen(q, history)

    stale = np.zeros(len(q), dtype=bool)
    for i, r in enumerate(q.itertuples()):
        if r.age_min > max_age_minutes:
            flags[i].append(f"FETCH_AGE>{max_age_minutes}m")
        if pd.notna(r.lag_min) and r.lag_min > max_lag_minutes:
            flags[i].append(f"LAGS_FRESHEST_BY_{r.lag_min:.0f}m")
        if pd.notna(r.side_skew_min) and r.side_skew_min > MAX_SIDE_SKEW_MIN:
            flags[i].append(f"SIDE_SKEW_{r.side_skew_min:.0f}m")
        if r.frozen:
            flags[i].append("FROZEN_WHILE_MARKET_MOVED")
        stale[i] = bool(flags[i])
        if pd.notna(r.outlier_z) and abs(r.outlier_z) > OUTLIER_Z:
            flags[i].append(f"OUTLIER_Z={r.outlier_z:+.1f}")   # informative, not stale by itself
    q["stale"] = stale
    q["quality_flags"] = flags
    # a stale quote can never count as verified-current
    q.loc[q.stale, "verified"] = False
    return q


def _frozen(q: pd.DataFrame, history: pd.DataFrame) -> pd.Series:
    """True if an operator's quote has been identical for >= FROZEN_SNAPSHOTS snapshots while
    the median of other operators' no-vig probability moved >= FROZEN_CONSENSUS_MOVE."""
    out = pd.Series(False, index=q.index)
    h = history.copy()
    h["key"] = list(zip(h.game_id, h.market, h.side, h.operator))
    for i, r in q.iterrows():
        mine = h[h.key == (r.game_id, r.market, r.side, r.operator)].sort_values("fetched_utc").tail(FROZEN_SNAPSHOTS)
        if len(mine) < FROZEN_SNAPSHOTS:
            continue
        if mine.odds.nunique() == 1 and mine.line.fillna(-999).nunique() == 1:
            others = h[(h.game_id == r.game_id) & (h.market == r.market) & (h.side == r.side)
                       & (h.operator != r.operator) & (h.fetched_utc >= mine.fetched_utc.min())]
            if len(others) >= 2:
                ip = others.groupby("fetched_utc").odds.median().apply(lambda o: float(mk.implied_prob(o)))
                if ip.max() - ip.min() >= FROZEN_CONSENSUS_MOVE:
                    out[i] = True
    return out


def snapshot_timestamp_report(q: pd.DataFrame) -> dict:
    """Summary used in the audit: are all quotes in a scan from a consistent time window?"""
    if q is None or q.empty:
        return {}
    f = pd.to_datetime(q.fetched_utc, utc=True)
    u = pd.to_datetime(q.book_updated_utc, utc=True, errors="coerce")
    return dict(n=len(q), fetch_span_min=float((f.max() - f.min()).total_seconds() / 60),
                book_updated_available=float(u.notna().mean()),
                book_updated_span_min=float((u.max() - u.min()).total_seconds() / 60) if u.notna().any() else None,
                operators=sorted(q.operator.unique().tolist()), stale=int(q.get("stale", pd.Series(dtype=bool)).sum()))
