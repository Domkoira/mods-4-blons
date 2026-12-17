"""Price snapshot: fetch every reachable operator, append the raw quotes to the line history and
one availability record per game x market.  No model run, no predictions.

Run it shortly before each kickoff window so EDGE has its OWN timestamped closing prices
(grading uses the last quote before kickoff per operator; nothing is ever back-filled).

    python -m edge.snap                    # games kicking off in the next 36 hours
    python -m edge.snap --hours 12
"""
from __future__ import annotations

import argparse
import json

import pandas as pd

from . import lines, ledger, quality
from .pipeline import prepare
from .scan import availability_records, kickoff_utc, live_quotes


def snap(hours: float = 36.0, season: int = 2026, now=None) -> dict:
    now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    g, _ = prepare(season)
    g = g[(g.season == season) & g.result.isna()].copy()
    g["kick_utc"] = kickoff_utc(g)
    win = g[(g.kick_utc > now) & (g.kick_utc <= now + pd.Timedelta(hours=hours))]
    if win.empty:
        return dict(observed_utc=now.isoformat(), games=0, note="no kickoffs in window")
    q, status = live_quotes(g, season, sorted(win.week.unique()))
    hist = lines.load(season)
    n = lines.record(q, season) if q is not None else 0
    qa = quality.annotate(q[q.game_id.isin(win.game_id)], now=now, history=hist) if q is not None else None
    avail = availability_records(win, qa, now, history=hist)
    ledger.append([dict(record_type="source_status", observed_utc=now.isoformat(timespec="seconds"), sources=status)]
                  + avail, path=lines.path_for(season))
    return dict(observed_utc=now.isoformat(timespec="seconds"), games=int(len(win)), quotes_recorded=n,
                sources=status, availability=pd.Series([a["status"] for a in avail]).value_counts().to_dict())


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="record a price snapshot (no predictions)")
    ap.add_argument("--hours", type=float, default=36.0)
    a = ap.parse_args()
    print(json.dumps(snap(a.hours), indent=1, default=str))
