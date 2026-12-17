"""One-shot untouched historical holdout for H5/H6 (protocol section 5a).  FROZEN.

Model predictions for 1999-2015 have never been computed by this project, so these seasons
have never been looked at for H5 or H6.  This module computes them exactly once, with the
frozen parameters and code, in its own process, and appends the result to the ledger.

Isolation from production:
  * data.FIRST_SEASON is changed for this process only (production stays at 2016);
  * the walk-forward cache goes to a separate directory;
  * games and play-by-play are restricted to seasons <= 2015, so nothing later can leak in.

    python -m edge.holdout                       # refuses to run twice
    python -m edge.holdout --rerun-reason "..."  # logged as a deviation; both results are kept
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

from . import data, ledger, pipeline, prereg
from .model import Params

HOLDOUT_CACHE = data.DATA_DIR / "cache_holdout"
FROZEN_FILES = {"prereg_code_sha256": prereg.ROOT / "edge" / "prereg.py",
                "holdout_code_sha256": prereg.ROOT / "edge" / "holdout.py",
                "test_code_sha256": prereg.ROOT / "tests" / "test_prereg.py",
                "protocol_sha256": prereg.PROTOCOL_PATH,
                "amendment_sha256": prereg.OUT_DIR / "H5_H6_amendment_v1.1.md"}


def build_frame() -> pd.DataFrame:
    first, last = prereg.HOLDOUT_BURNIN[0], prereg.HOLDOUT_EVAL[1]
    data.FIRST_SEASON = first                     # this process only
    pipeline.CACHE = HOLDOUT_CACHE
    games = data.load_games()
    games = games[(games.season >= first) & (games.season <= last)].reset_index(drop=True)
    pbp = data.load_pbp(range(first, last + 1))
    P = Params(**prereg.FROZEN_PARAMS)
    df = pipeline.walk_forward_features(games, pbp, P, first_season=first, data_tag="holdout-1999-2015")
    df = pipeline.stage2_predictions(df)
    from .model_validation import family_walkforward
    df = df.join(family_walkforward(df))
    f = pd.DataFrame(dict(game_id=df.game_id, season=df.season, week=df.week, game_type=df.game_type,
                          result=df.result, L=df.spread_line, pred=df.pred_margin, E=df.spread_epa, P=df.spread_pts))
    f = f[(f.season >= prereg.HOLDOUT_EVAL[0]) & (f.season <= prereg.HOLDOUT_EVAL[1])].reset_index(drop=True)
    return f


def check_frozen(recs: list[dict]) -> dict:
    fr = prereg.freeze_record(recs)
    if fr is None:
        raise SystemExit("no preregistration record in the ledger: the holdout may not be run before the freeze")
    want = prereg.frozen_hashes(recs)          # latest amendment wins (protocol section 12)
    bad = {k: (want.get(k), prereg.file_sha(p)) for k, p in FROZEN_FILES.items()
           if k in want and want.get(k) != prereg.file_sha(p)}
    if prereg.model_code_sha() not in prereg.accepted_model_shas(recs):
        bad["model_code_sha"] = (prereg.FROZEN_MODEL_CODE_SHA, prereg.model_code_sha())
    if bad:
        raise SystemExit(f"frozen files changed since the preregistration record: {bad}")
    return fr


def main(argv=None):
    ap = argparse.ArgumentParser(description="one-shot H5/H6 holdout")
    ap.add_argument("--rerun-reason", default=None)
    ap.add_argument("--n-boot", type=int, default=prereg.N_BOOT)
    a = ap.parse_args(argv)
    recs = ledger.read()
    fr = check_frozen(recs)
    prior = [r for r in recs if r.get("record_type") == "holdout_result" and r.get("protocol_id") == prereg.PROTOCOL_ID]
    if prior and not a.rerun_reason:
        raise SystemExit(f"holdout already run (ledger seq {prior[0]['seq']}); a rerun needs --rerun-reason and is reported as a deviation")
    f = build_frame()
    res = prereg.evaluate(f, "holdout", n_boot=a.n_boot)
    res["frame_sha256"] = hashlib.sha256(pd.util.hash_pandas_object(f, index=False).values.tobytes()).hexdigest()
    res["games_csv_sha256"] = prereg.file_sha(data.DATA_DIR / "games.csv")
    res["run_index"] = len(prior) + 1
    res["rerun_reason"] = a.rerun_reason
    out = prereg.OUT_DIR / "holdout_result"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".json").write_text(json.dumps(res, indent=1, default=str))
    md = prereg.render(res, "H5/H6 untouched historical holdout (2002-2015)")
    out.with_suffix(".md").write_text(md)
    prereg.tracking_table(f).to_csv(prereg.OUT_DIR / "holdout_tracking.csv", index=False)
    ledger.append([dict(record_type="holdout_result", protocol_id=prereg.PROTOCOL_ID, ref_hash=fr["hash"],
                        ref_seq=fr["seq"], counts=res["counts"], decisions=res["decisions"],
                        estimates={k: dict(est=v["est"], se=v["se"], q=v["q"]) for k, v in res.get("boot", {}).items()},
                        frame_sha256=res["frame_sha256"], games_csv_sha256=res["games_csv_sha256"],
                        run_index=res["run_index"], rerun_reason=a.rerun_reason)])
    print(md)
    return res


if __name__ == "__main__":
    main()
