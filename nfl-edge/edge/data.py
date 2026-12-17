"""Data ingestion: nflverse schedules/closing lines and play-by-play.

Raw files are cached outside the repo (NFL_EDGE_DATA, default ~/.cache/nfl-edge)
because they are large and reproducible from nflverse.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

DATA_DIR = Path(os.environ.get("NFL_EDGE_DATA", Path.home() / ".cache" / "nfl-edge"))
GAMES_URL = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
PBP_URL = "https://github.com/nflverse/nflverse-data/releases/download/pbp/play_by_play_{y}.parquet"
INJ_URL = "https://github.com/nflverse/nflverse-data/releases/download/injuries/injuries_{y}.parquet"
DEPTH_URL = "https://github.com/nflverse/nflverse-data/releases/download/depth_charts/depth_charts_{y}.parquet"

FIRST_SEASON = 2016
# nflverse play-by-play labels every season with the CURRENT franchise code (LA, LAC, LV), while
# the schedule file uses the code of that season (STL to 2015, SD to 2016, OAK to 2019).  Ratings
# are keyed by the play-by-play offense, so the schedule is normalised to franchise codes; a
# relocated franchise keeps its history.  Before v1.2.1 this join silently failed for SD 2016 and
# OAK 2016-19 (league-average ratings, opponent's points on home games).
FRANCHISE_CODES = {"STL": "LA", "SD": "LAC", "OAK": "LV"}
SCHEMA_VERSION = 2   # part of the walk-forward cache key; bump whenever a loader changes its output

PBP_COLS = [
    "game_id", "season", "week", "season_type", "posteam", "defteam", "home_team",
    "away_team", "play_type", "epa", "success", "wp", "qb_dropback",
    "passer_player_id", "passer_player_name", "rusher_player_id", "rusher_player_name",
    "qb_kneel", "qb_spike",
]


def _fetch(url: str, dest: Path, refresh: bool = False) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if refresh or not dest.exists():
        subprocess.run(["curl", "-sSL", "--fail", "--max-time", "300", "-o", str(dest), url], check=True)
    return dest


def load_games(refresh: bool = False) -> pd.DataFrame:
    g = pd.read_csv(_fetch(GAMES_URL, DATA_DIR / "games.csv", refresh))
    g = g[g.season >= FIRST_SEASON].copy()
    for c in ("home_team", "away_team"):
        g[c] = g[c].replace(FRANCHISE_CODES)
    g["gameday"] = pd.to_datetime(g["gameday"])
    g["neutral"] = (g["location"] == "Neutral").astype(int)
    g["outdoor"] = g["roof"].isin(["outdoors", "open"]).astype(int)
    g["late_season"] = (g["gameday"].dt.month.isin([12, 1, 2])).astype(int)
    return g.sort_values(["gameday", "gametime", "game_id"]).reset_index(drop=True)


def load_pbp(seasons, refresh_current: int | None = None) -> pd.DataFrame:
    frames = []
    for y in seasons:
        p = _fetch(PBP_URL.format(y=y), DATA_DIR / f"pbp_{y}.parquet", refresh=(y == refresh_current))
        frames.append(pd.read_parquet(p, columns=PBP_COLS))
    return pd.concat(frames, ignore_index=True)


def load_injuries(season: int, refresh: bool = False) -> pd.DataFrame:
    return pd.read_parquet(_fetch(INJ_URL.format(y=season), DATA_DIR / f"injuries_{season}.parquet", refresh))


def team_games_from_pbp(pbp: pd.DataFrame, garbage_weight: float = 0.25) -> pd.DataFrame:
    """One row per (game, offense): weighted EPA/play, success, plays, main QB.

    Plays in garbage time (win prob < 5% or > 95%) get reduced weight: those
    snaps say little about how the teams play a competitive game.
    """
    p = pbp[pbp.play_type.isin(["pass", "run"]) & pbp.epa.notna() & pbp.posteam.notna()].copy()
    p = p[(p.qb_kneel.fillna(0) == 0) & (p.qb_spike.fillna(0) == 0)]
    wp = p.wp.fillna(0.5)
    p["w"] = np.where((wp < 0.05) | (wp > 0.95), garbage_weight, 1.0)
    p["wepa"] = p.w * p.epa
    p["wsucc"] = p.w * p.success.fillna(0)
    p["qb_id"] = np.where(p.qb_dropback == 1, p.passer_player_id.fillna(p.rusher_player_id), None)
    p["qb_name"] = np.where(p.qb_dropback == 1, p.passer_player_name.fillna(p.rusher_player_name), None)

    agg = p.groupby(["game_id", "season", "week", "season_type", "posteam", "defteam", "home_team"], as_index=False).agg(
        plays=("epa", "size"), wsum=("w", "sum"), wepa=("wepa", "sum"), wsucc=("wsucc", "sum"),
        dropbacks=("qb_dropback", "sum"),
    )
    agg["epa_pp"] = agg.wepa / agg.wsum
    agg["succ"] = agg.wsucc / agg.wsum

    qb = (p[p.qb_dropback == 1].groupby(["game_id", "posteam", "qb_id", "qb_name"]).size()
          .rename("db").reset_index().sort_values("db", ascending=False)
          .drop_duplicates(["game_id", "posteam"]))
    agg = agg.merge(qb[["game_id", "posteam", "qb_id", "qb_name", "db"]], on=["game_id", "posteam"], how="left")
    agg["qb_share"] = agg.db / agg.dropbacks.replace(0, np.nan)
    agg["is_home"] = (agg.posteam == agg.home_team).astype(int)
    return agg


def qb_experience(team_games: pd.DataFrame, games: pd.DataFrame) -> pd.DataFrame:
    """Career dropbacks (since FIRST_SEASON) for each QB *before* each game date."""
    tg = team_games.merge(games[["game_id", "gameday"]], on="game_id")
    tg = tg.sort_values("gameday")
    tg["db"] = tg["db"].fillna(0)
    tg["career_db_before"] = tg.groupby("qb_id")["db"].cumsum() - tg["db"]
    return tg[["game_id", "posteam", "career_db_before"]]
