"""Walk-forward feature generation and out-of-sample predictions.

Every prediction for week W of season S uses ratings fit on games strictly
before week W, and stage-2 maps fit on seasons strictly before S.
"""
from __future__ import annotations

import pickle
import hashlib

import numpy as np
import pandas as pd

from . import data
from .model import (Params, fit_ratings, rating_features, time_index, add_context, fit_stage2,
                    MARGIN_FEATS, TOTAL_FEATS, INEXPERIENCED_DB)

CACHE = data.DATA_DIR / "cache"


def prepare(current_season: int = 2026, refresh: bool = False):
    games = data.load_games(refresh=refresh)
    pbp = data.load_pbp(range(data.FIRST_SEASON, current_season + 1),
                        refresh_current=current_season if refresh else None)
    return games, pbp


def build_team_games(games: pd.DataFrame, pbp: pd.DataFrame, p: Params) -> pd.DataFrame:
    tg = data.team_games_from_pbp(pbp, garbage_weight=p.garbage_weight)
    exp = data.qb_experience(tg, games)
    tg = tg.merge(exp, on=["game_id", "posteam"], how="left")
    g = games[["game_id", "home_team", "away_team", "home_score", "away_score", "neutral"]]
    tg = tg.drop(columns=["home_team"]).merge(g, on="game_id", how="inner")
    tg["points"] = np.where(tg.posteam == tg.home_team, tg.home_score, tg.away_score)
    tg["home_sign"] = np.where(tg.neutral == 1, 0, np.where(tg.posteam == tg.home_team, 1, -1))
    bad = tg[(tg.posteam != tg.home_team) & (tg.posteam != tg.away_team)]
    if len(bad):
        raise ValueError(f"team codes in play-by-play do not match the schedule for {bad.game_id.nunique()} games "
                         f"(e.g. {bad.game_id.iloc[0]}: {bad.posteam.iloc[0]})")
    tg["inexp"] = (tg.career_db_before.fillna(0) < INEXPERIENCED_DB).astype(int)
    tg["t"] = time_index(tg.season, tg.week, p.offseason_gap)
    return tg[tg.points.notna()].reset_index(drop=True)


def _career_db_asof(tg: pd.DataFrame, qb_id, t_cut):
    if qb_id is None or (isinstance(qb_id, float) and np.isnan(qb_id)):
        return 0.0
    return float(tg.loc[(tg.qb_id == qb_id) & (tg.t < t_cut), "db"].fillna(0).sum())


def walk_forward_features(games: pd.DataFrame, pbp: pd.DataFrame, p: Params,
                          first_season: int = 2017, use_cache: bool = True,
                          data_tag: str = "") -> pd.DataFrame:
    content = (int(pd.util.hash_pandas_object(games[["game_id", "result", "home_qb_id", "away_qb_id", "spread_line"]].astype(str), index=False).sum()),
               len(pbp), str(pbp.game_id.iloc[-1]) if len(pbp) else "")
    key = hashlib.sha1(repr((p.key(), first_season, data_tag, content, data.SCHEMA_VERSION)).encode()).hexdigest()[:16]
    cpath = CACHE / f"wf_{key}.pkl"
    if use_cache and cpath.exists():
        return pickle.loads(cpath.read_bytes())

    tg = build_team_games(games, pbp, p)
    # actual starters for completed games (main dropback QB); projected starters otherwise
    qbmap = tg.set_index(["game_id", "posteam"])["qb_id"].to_dict()
    gsel = games[(games.season >= first_season)].copy()
    out = []
    for (season, week), wk in gsel.groupby(["season", "week"], sort=True):
        t_cut = float(time_index(season, week, p.offseason_gap))
        if (tg.t < t_cut).sum() < 500:
            continue
        r = fit_ratings(tg, t_cut, p)
        for row in wk.itertuples(index=False):
            hq = qbmap.get((row.game_id, row.home_team), row.home_qb_id)
            aq = qbmap.get((row.game_id, row.away_team), row.away_qb_id)
            hx = int(_career_db_asof(tg, hq, t_cut) < INEXPERIENCED_DB)
            ax = int(_career_db_asof(tg, aq, t_cut) < INEXPERIENCED_DB)
            f = rating_features(r, row.home_team, row.away_team, hq, aq, hx, ax, p)
            f.update(game_id=row.game_id, home_qb_used=hq, away_qb_used=aq, home_qb_inexp=hx, away_qb_inexp=ax)
            out.append(f)
    feats = pd.DataFrame(out)
    df = add_context(games.merge(feats, on="game_id", how="inner"))
    CACHE.mkdir(parents=True, exist_ok=True)
    cpath.write_bytes(pickle.dumps(df))
    return df


def stage2_predictions(df: pd.DataFrame, min_train_seasons: int = 1) -> pd.DataFrame:
    """Out-of-sample margin/total predictions: season S uses maps fit on seasons < S."""
    df = df.copy()
    df["pred_margin"] = np.nan
    df["pred_total"] = np.nan
    df["sigma_margin"] = np.nan
    df["sigma_total"] = np.nan
    seasons = sorted(df.season.unique())
    for s in seasons:
        train = df[(df.season < s) & df.result.notna() & (df.game_type == "REG")]
        if train.season.nunique() < min_train_seasons:
            continue
        mm, tm, sm, st = fit_stage2(train)
        idx = df.season == s
        df.loc[idx, "pred_margin"] = mm.predict(df.loc[idx, MARGIN_FEATS])
        df.loc[idx, "pred_total"] = tm.predict(df.loc[idx, TOTAL_FEATS])
        df.loc[idx, "sigma_margin"] = sm
        df.loc[idx, "sigma_total"] = st
    return df


def stage2_coefficients(df: pd.DataFrame, before_season: int):
    train = df[(df.season < before_season) & df.result.notna() & (df.game_type == "REG")]
    mm, tm, sm, st = fit_stage2(train)
    return dict(margin=dict(zip(["intercept"] + MARGIN_FEATS, [mm.intercept_, *mm.coef_])),
                total=dict(zip(["intercept"] + TOTAL_FEATS, [tm.intercept_, *tm.coef_])),
                sigma_margin=sm, sigma_total=st)
