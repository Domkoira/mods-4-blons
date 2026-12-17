import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from edge.model import KeyNumberDist  # noqa: E402


@pytest.fixture(scope="session")
def mdist():
    """Synthetic NFL-like margin distribution with key numbers 3 and 7 (no data needed)."""
    rng = np.random.default_rng(0)
    x = np.round(rng.normal(2.0, 13.5, 40000)).astype(int)
    extra = rng.choice([3, -3, 7, -7, 10, -10, 6, -6], size=4000, p=[.3, .3, .12, .12, .05, .05, .03, .03])
    return KeyNumberDist(np.concatenate([x, extra]), -70, 70, bw=3.0, symmetric=True)


@pytest.fixture(scope="session")
def tdist():
    rng = np.random.default_rng(1)
    x = np.clip(np.round(rng.normal(44, 13, 40000)), 0, 120).astype(int)
    extra = rng.choice([37, 41, 44, 47, 51], size=2000)
    return KeyNumberDist(np.concatenate([x, extra]), 0, 120, bw=4.0, symmetric=False)


def quote(op_book, market, side, line, odds, source="the-odds-api", fetched="2026-12-17T20:00:00+00:00",
          updated=None, verified=True, game_id="2026_15_NE_KC", **kw):
    from edge.odds import operator_of
    o = operator_of(source, op_book)
    return dict(source=source, book=op_book, operator=o["operator"], op_group=o["op_group"],
                fetched_utc=fetched, book_updated_utc=updated, game_id=game_id, market=market, side=side,
                line=line, odds=odds, verified=verified, open_line=kw.get("open_line"), open_odds=kw.get("open_odds"))


def two_way(op_book, market, line, a, b, **kw):
    pos, neg = ("over", "under") if market == "total" else ("home", "away")
    return [quote(op_book, market, pos, line, a, **kw), quote(op_book, market, neg, line, b, **kw)]


@pytest.fixture
def qframe():
    def make(rows):
        return pd.DataFrame(rows)
    return make


def data_dir():
    d = os.environ.get("NFL_EDGE_DATA")
    return Path(d) if d and (Path(d) / "games.csv").exists() else None


requires_data = pytest.mark.skipif(data_dir() is None, reason="NFL_EDGE_DATA with games.csv not available")
