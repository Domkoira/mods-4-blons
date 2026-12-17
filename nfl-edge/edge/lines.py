"""Historical line tracking: every fetched quote is appended to a hash-chained JSONL
store (ledger/lines/lines_<season>.jsonl).  Nothing is ever overwritten, so line
movement, closing prices per operator and CLV can be reconstructed from our own
timestamped observations instead of a third-party file of unknown timing.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from . import ledger

LINES_DIR = Path(__file__).resolve().parent.parent / "ledger" / "lines"
KEEP = ["source", "book", "operator", "op_group", "fetched_utc", "book_updated_utc", "game_id", "market",
        "side", "line", "odds", "verified", "open_line", "open_odds"]


def path_for(season: int) -> Path:
    return LINES_DIR / f"lines_{season}.jsonl"


def record(quotes: pd.DataFrame, season: int, path: Path | None = None) -> int:
    """Append raw (pre-quality) quotes exactly as received.  Returns records written."""
    if quotes is None or quotes.empty:
        return 0
    q = quotes[[c for c in KEEP if c in quotes]].copy()
    recs = []
    for r in q.to_dict("records"):
        r = {k: (None if (isinstance(v, float) and pd.isna(v)) else v) for k, v in r.items()}
        r["record_type"] = "quote"
        recs.append(r)
    ledger.append(recs, path=path or path_for(season))
    return len(recs)


def load(season: int, path: Path | None = None) -> pd.DataFrame:
    recs = ledger.read(path or path_for(season))
    df = pd.DataFrame([r for r in recs if r.get("record_type") == "quote"])
    return df


def movement(hist: pd.DataFrame, game_id: str, market: str, side: str) -> pd.DataFrame:
    """Per operator: first-seen, latest, feed-reported open, number of snapshots."""
    h = hist[(hist.game_id == game_id) & (hist.market == market) & (hist.side == side)].sort_values("fetched_utc")
    if h.empty:
        return h
    g = h.groupby("operator")
    return pd.DataFrame(dict(
        first_seen_utc=g.fetched_utc.first(), first_line=g.line.first(), first_odds=g.odds.first(),
        latest_utc=g.fetched_utc.last(), latest_line=g.line.last(), latest_odds=g.odds.last(),
        feed_open_line=g.open_line.first(), feed_open_odds=g.open_odds.first(), n_snapshots=g.size()))


def closing(hist: pd.DataFrame, game_id: str, kickoff_utc) -> pd.DataFrame:
    """Last quote per operator/market/side fetched before kickoff (our closing line)."""
    h = hist[(hist.game_id == game_id)].copy()
    h = h[pd.to_datetime(h.fetched_utc, utc=True) < pd.Timestamp(kickoff_utc)]
    return h.sort_values("fetched_utc").groupby(["operator", "market", "side"]).tail(1)
