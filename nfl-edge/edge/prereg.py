"""Pre-registered evaluation of hypotheses H5 and H6.  FROZEN.

Protocol: reports/prereg/H5_H6_protocol_v1.md (protocol id EDGE-PREREG-H5H6-v1).

The sha256 of this file, of the protocol, of edge/holdout.py and of tests/test_prereg.py are
recorded in the ledger record of record_type "preregistration".  Editing any of them after
that record breaks the recorded hash.  Changes go in a new protocol version with a ledger
record of record_type "preregistration_amendment", never in place.

    python -m edge.prereg --sample prospective            # interim (no decision)
    python -m edge.prereg --sample prospective --look 1   # planned look (after the 2027 season)
    python -m edge.prereg --sample discovery --frame F    # in-sample reference only, never evidence
    python -m edge.holdout                                # one-shot untouched 1999-2015 holdout

Units: one observation per NFL game, spread market, home-margin convention:
    result = home_score - away_score
    L      = nflverse closing spread_line (home expected margin; + = home favoured)
    pred   = combined two-stage model margin (pred_margin)
    E, P   = single-family margins (EPA-only, scoreboard-only; scan.FAMILIES["spread"])
"""
from __future__ import annotations

import argparse
import hashlib
import inspect
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
PROTOCOL_ID = "EDGE-PREREG-H5H6-v1"
PROTOCOL_PATH = ROOT / "reports" / "prereg" / "H5_H6_protocol_v1.md"
OUT_DIR = ROOT / "reports" / "prereg"

# ------------------------------------------------------------------ frozen constants
# H6 maps, estimated on the discovery sample (2018-2026 wk14, n=2435) and frozen here.
C1_INTERCEPT, C1_SLOPE = -0.00233791, 0.98969928     # calibrated margin = a + b * pred
C2_INTERCEPT, C2_SLOPE = 0.21833229, -0.14483672     # compression component K = g + h * L
N_BOOT = 2000
SEED = 20261217
ALPHA = 0.05                       # one-sided, per hypothesis
N_LOOKS = 3                        # planned prospective looks (Bonferroni across looks)
ALPHA_PER_LOOK = ALPHA / N_LOOKS
LOOK_SEASONS = {1: 2027, 2: 2028, 3: 2029}  # look k uses games through that season's Super Bowl
MIN_N_PER_GROUP = 150              # no decision on H5 unless both groups have at least this many games
HOLDOUT_BURNIN = (1999, 2001)
HOLDOUT_EVAL = (2002, 2015)
DISCOVERY_SEASONS = (2018, 2026)
BREAKEVEN_MINUS110 = 110 / 210
PROSPECTIVE_MIN_MODEL_VERSION = (1, 2, 0)
FROZEN_PARAMS = {"half_life": 20, "offseason_gap": 12.0, "alpha_team": 16, "alpha_qb": 4,
                 "alpha_pts": 10, "use_qb": True, "garbage_weight": 1.0}
# Amendment 1 (protocol v1.1, reports/prereg/H5_H6_amendment_v1.1.md): franchise-code join fix in
# edge/data.py and edge/pipeline.py.  The v1 model code (1aa15b7b...) is no longer accepted.
PROTOCOL_VERSION = "1.1"
FROZEN_MODEL_CODE_SHA = "6da13be08c1fd6db86eb245c36ee70948b01b95fad55320b2501272978ab527c"
SUPERSEDED_MODEL_CODE_SHAS = ("1aa15b7bd882d8157b69f3af40c8ed6b4b43a35d97308b61aa897cc1f5bf9b7e",)
EQUIVALENCE_TOL = 1e-9

# In-sample discovery values (2018-2026 wk14).  Reference only: they are what the hypotheses
# were generated from and are never counted as evidence for them.
DISCOVERY_REFERENCE = dict(
    n=2435, n_D=783, n_A=1652, share_D=0.322,
    theta5=0.4518, theta5_se=0.2959, c_D=0.5063, c_A=0.0544, c_all=0.0972,
    b_E=0.21, b_P=-0.14, epa_side_win_rate_D=0.5333, n_epa_side_D=765,
    theta6=0.0398, theta6_se=0.0302, compression_slope=0.855,
)

QUANTILES = (ALPHA_PER_LOOK, 0.025, ALPHA, 0.5, 1 - ALPHA, 0.975, 1 - ALPHA_PER_LOOK)


# ------------------------------------------------------------------ identity of the frozen model
def params_sha(params: dict | None = None) -> str:
    params = FROZEN_PARAMS if params is None else params
    return hashlib.sha256(json.dumps(params, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def model_code_sha() -> str:
    """Hash of every piece of code that turns data into pred, E and P."""
    from . import data, model, pipeline, scan, model_validation
    parts = [Path(data.__file__).read_text(), Path(model.__file__).read_text(), Path(pipeline.__file__).read_text(),
             inspect.getsource(scan.family_predictions), json.dumps(scan.FAMILIES, sort_keys=True),
             inspect.getsource(model_validation.family_walkforward)]
    return hashlib.sha256("\n\x00".join(parts).encode()).hexdigest()


def file_sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ------------------------------------------------------------------ definitions
def classify(E, P, L) -> np.ndarray:
    """'A' if both families sit on the same side of L, 'D' if on opposite sides, 'X' if either
    is exactly on L or missing (excluded from group analyses)."""
    E, P, L = (np.asarray(v, dtype=float) for v in (E, P, L))
    e, p = np.sign(E - L), np.sign(P - L)
    bad = (e == 0) | (p == 0) | np.isnan(e) | np.isnan(p)
    return np.where(bad, "X", np.where(e == p, "A", "D"))


def ols_slope(x, y) -> float:
    """OLS slope of y on x with an intercept; NaN when undefined."""
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    ok = ~(np.isnan(x) | np.isnan(y))
    x, y = x[ok], y[ok]
    if len(x) < 3:
        return float("nan")
    vx = x.var()
    if vx <= 0:
        return float("nan")
    return float(((x - x.mean()) * (y - y.mean())).mean() / vx)


def joint_coefs(xE, xP, y) -> tuple[float, float]:
    xE, xP, y = (np.asarray(v, dtype=float) for v in (xE, xP, y))
    if len(y) < 4:
        return float("nan"), float("nan")
    X = np.column_stack([np.ones(len(y)), xE, xP])
    if np.linalg.matrix_rank(X) < 3:
        return float("nan"), float("nan")
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    return float(b[1]), float(b[2])


def add_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Derived quantities.  Requires result, L, pred, E, P, season, week; L_pred optional."""
    d = df.copy()
    d["y"] = d.result - d.L
    d["x"] = d.pred - d.L
    d["xE"] = d.E - d.L
    d["xP"] = d.P - d.L
    d["group"] = classify(d.E, d.P, d.L)
    d["pred_cal"] = C1_INTERCEPT + C1_SLOPE * d.pred
    d["K"] = C2_INTERCEPT + C2_SLOPE * d.L
    d["x_dc"] = d.x - d.K
    d["epa_side_outcome"] = np.sign(d.y) * np.sign(d.xE)      # +1 EPA side covers, -1 loses, 0 push
    if "L_pred" in d:
        d["move"] = d.L - d.L_pred                              # closing line minus line at prediction
        d["x_pred"] = d.pred - d.L_pred
        d["xE_pred"] = d.E - d.L_pred
        d["group_pred"] = classify(d.E, d.P, d.L_pred)
    return d


def _c(d, grp=None, x="x", y="y", gcol="group"):
    s = d if grp is None else d[d[gcol] == grp]
    return ols_slope(s[x], s[y])


def _win_rate(o):
    o = np.asarray(o, dtype=float)
    o = o[~np.isnan(o) & (o != 0)]
    return float((o > 0).mean()) if len(o) else float("nan")


def _rmse(a):
    a = np.asarray(a, dtype=float)
    return float(np.sqrt(np.nanmean(a ** 2))) if len(a) else float("nan")


STATS = {
    # H5 primary
    "theta5": lambda d: _c(d, "D") - _c(d, "A"),
    # H5 components and secondaries
    "c_D": lambda d: _c(d, "D"),
    "c_A": lambda d: _c(d, "A"),
    "c_all": lambda d: _c(d),
    "b_E": lambda d: joint_coefs(d.xE, d.xP, d.y)[0],
    "b_P": lambda d: joint_coefs(d.xE, d.xP, d.y)[1],
    "epa_side_win_rate_D": lambda d: _win_rate(d.loc[d.group == "D", "epa_side_outcome"]),
    # H6 primary and tracking
    "theta6": lambda d: _c(d, x="x_dc") - _c(d),
    "c_dc": lambda d: _c(d, x="x_dc"),
    "compression_slope": lambda d: ols_slope(d.L, d.pred),
    "calibration_slope": lambda d: ols_slope(d.pred_cal, d.result),
    "mean_residual_cal": lambda d: float(np.nanmean(d.result - d.pred_cal)),
    "rmse_raw": lambda d: _rmse(d.result - d.pred),
    "rmse_cal": lambda d: _rmse(d.result - d.pred_cal),
    "rmse_line": lambda d: _rmse(d.result - d.L),
}
CLV_STATS = {
    # prospective only: line movement from the scan of record to the close
    "theta5_clv": lambda d: _c(d, "D", x="x_pred", y="move", gcol="group_pred") - _c(d, "A", x="x_pred", y="move", gcol="group_pred"),
    "c_clv_all": lambda d: _c(d, x="x_pred", y="move"),
    "epa_side_move_D": lambda d: float(np.nanmean((np.sign(d.xE_pred) * d.move)[d.group_pred == "D"]))
    if (d.group_pred == "D").any() else float("nan"),
}


def week_clusters(d: pd.DataFrame) -> list[np.ndarray]:
    key = d.season.astype(int).astype(str) + "-" + d.week.astype(int).astype(str)
    return [np.asarray(v) for v in pd.Series(np.arange(len(d))).groupby(key.values).apply(list).tolist()]


def bootstrap(d: pd.DataFrame, stats: dict, n_boot: int = N_BOOT, seed: int = SEED) -> dict:
    """Week-clustered percentile bootstrap.  Every statistic is computed on the same resamples."""
    groups = week_clusters(d)
    rng = np.random.default_rng(seed)
    draws = {k: np.empty(n_boot) for k in stats}
    for b in range(n_boot):
        idx = np.concatenate([groups[i] for i in rng.integers(0, len(groups), len(groups))])
        s = d.iloc[idx]
        for k, fn in stats.items():
            with np.errstate(all="ignore"):
                draws[k][b] = fn(s)
    out = {}
    for k, fn in stats.items():
        bs = draws[k]
        ok = bs[~np.isnan(bs)]
        out[k] = dict(est=float(fn(d)), se=float(ok.std(ddof=1)) if len(ok) > 1 else float("nan"),
                      n_boot_valid=int(len(ok)),
                      q={f"{q:.4f}": (float(np.quantile(ok, q)) if len(ok) else float("nan")) for q in QUANTILES})
    return out


def lower_bound(stat: dict, alpha: float) -> float:
    return stat["q"][f"{alpha:.4f}"]


# ------------------------------------------------------------------ decisions
def decide(boot: dict, counts: dict, sample: str, look: int | None = None) -> dict:
    """Decision labels fixed by the protocol (section 7)."""
    def one(name, n_groups=None, supported="SUPPORTED (prospective)"):
        st = boot.get(name)
        if st is None or np.isnan(st["est"]):
            return "NOT ESTIMABLE"
        enough = n_groups is None or min(n_groups) >= MIN_N_PER_GROUP
        if sample == "discovery":
            return "IN-SAMPLE REFERENCE - NOT EVIDENCE"
        if sample == "holdout":
            if not enough:
                return "HOLDOUT - INSUFFICIENT SAMPLE"
            return ("HOLDOUT - REPLICATED (replication evidence only; cannot promote)" if lower_bound(st, ALPHA) > 0
                    else "HOLDOUT - NOT REPLICATED")
        if sample != "prospective":
            raise ValueError(sample)
        if look is None:
            return "INTERIM - NO DECISION"
        if enough and lower_bound(st, ALPHA_PER_LOOK) > 0:
            return f"LOOK {look} - {supported}"
        why = "INSUFFICIENT SAMPLE" if not enough else "NOT YET SUPPORTED"
        return f"LOOK {look} - " + ("NOT CONFIRMED" if look == N_LOOKS else why)

    out = {"H5": one("theta5", (counts.get("n_D", 0), counts.get("n_A", 0))), "H6": one("theta6")}
    if "theta5_clv" in boot:
        out["H5_CLV"] = one("theta5_clv", (counts.get("n_D_pred", 0), counts.get("n_A_pred", 0)),
                            supported="SUPPORTED (line movement only; not outcome evidence)")
    return out


def evaluate(frame: pd.DataFrame, sample: str, look: int | None = None, n_boot: int = N_BOOT,
             seed: int = SEED) -> dict:
    need = ["result", "L", "pred", "E", "P", "season", "week"]
    f = frame.dropna(subset=need).copy()
    if sample == "prospective" and look is not None:
        f = f[f.season <= LOOK_SEASONS[look]]
    d = add_columns(f)
    counts = dict(n=int(len(d)), n_D=int((d.group == "D").sum()), n_A=int((d.group == "A").sum()),
                  n_X=int((d.group == "X").sum()), n_weeks=int(d.groupby(["season", "week"]).ngroups) if len(d) else 0,
                  seasons=[int(d.season.min()), int(d.season.max())] if len(d) else None,
                  n_epa_side_D=int(((d.group == "D") & (d.epa_side_outcome != 0)).sum()))
    stats = dict(STATS)
    if "L_pred" in d and d.L_pred.notna().any():
        dc = d.dropna(subset=["L_pred"])
        counts.update(n_clv=int(len(dc)), n_D_pred=int((dc.group_pred == "D").sum()),
                      n_A_pred=int((dc.group_pred == "A").sum()))
    res = dict(protocol_id=PROTOCOL_ID, sample=sample, look=look, computed_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
               n_boot=n_boot, seed=seed, counts=counts)
    if len(d) < 10 or d.groupby(["season", "week"]).ngroups < 3:
        res.update(boot={}, decisions={"H5": "NOT ESTIMABLE", "H6": "NOT ESTIMABLE"},
                   note="fewer than 10 games or 3 weeks: nothing estimable yet")
        return res
    boot = bootstrap(d, stats, n_boot, seed)
    if counts.get("n_clv", 0) >= 10:
        dc = d.dropna(subset=["L_pred"])
        if dc.groupby(["season", "week"]).ngroups >= 3:
            boot.update(bootstrap(dc, CLV_STATS, n_boot, seed))
    res["boot"] = boot
    res["decisions"] = decide(boot, counts, sample, look)
    if "epa_side_win_rate_D" in boot and counts["n_epa_side_D"]:
        from scipy.stats import binomtest
        k = int(round(boot["epa_side_win_rate_D"]["est"] * counts["n_epa_side_D"]))
        res["epa_side_binomial_p"] = dict(vs_half=float(binomtest(k, counts["n_epa_side_D"], 0.5, "greater").pvalue),
                                          vs_breakeven_110=float(binomtest(k, counts["n_epa_side_D"], BREAKEVEN_MINUS110, "greater").pvalue),
                                          note="naive binomial (ignores week clustering); secondary only")
    return res


def tracking_table(frame: pd.DataFrame) -> pd.DataFrame:
    """Per-game H6 tracking columns required by the protocol."""
    d = add_columns(frame.dropna(subset=["result", "L", "pred", "E", "P"]))
    cols = ["game_id", "season", "week", "pred", "pred_cal", "L", "result", "x", "K", "x_dc", "group"]
    cols += [c for c in ("L_pred", "move", "group_pred") if c in d]
    t = d[cols].rename(columns={"pred": "raw_margin", "pred_cal": "calibrated_margin", "L": "closing_spread",
                                "result": "actual_margin", "x": "raw_deviation", "x_dc": "decompressed_deviation"})
    t["residual_raw"] = t.actual_margin - t.raw_margin
    t["residual_cal"] = t.actual_margin - t.calibrated_margin
    return t


# ------------------------------------------------------------------ prospective sample from the ledger
def _ver(v) -> tuple:
    try:
        return tuple(int(x) for x in str(v).split("-")[0].split(".")[:3])
    except ValueError:
        return (0, 0, 0)


def freeze_record(recs: list[dict]) -> dict | None:
    fr = [r for r in recs if r.get("record_type") == "preregistration" and r.get("protocol_id") == PROTOCOL_ID]
    return fr[0] if fr else None


def frozen_hashes(recs: list[dict]) -> dict:
    """File hashes in force: those of the latest amendment record, else of the preregistration record."""
    keys = ("protocol_sha256", "amendment_sha256", "prereg_code_sha256", "holdout_code_sha256", "test_code_sha256",
            "model_code_sha")
    fr = freeze_record(recs)
    if fr is None:
        return {}
    am = [r for r in recs if r.get("record_type") == "preregistration_amendment" and r.get("protocol_id") == PROTOCOL_ID]
    src = am[-1] if am else fr
    return {k: src.get(k) for k in keys if src.get(k) is not None}


def accepted_model_shas(recs: list[dict]) -> set[str]:
    ok = {FROZEN_MODEL_CODE_SHA}
    for r in recs:
        if (r.get("record_type") == "model_equivalence" and r.get("protocol_id") == PROTOCOL_ID
                and r.get("max_abs_diff", 1.0) <= EQUIVALENCE_TOL and r.get("n_games_compared", 0) >= 2000):
            ok.add(r["new_model_code_sha"])
    return ok


def prospective_frame(recs: list[dict], games: pd.DataFrame, t0: str | None = None) -> tuple[pd.DataFrame, dict]:
    """Last eligible pre-kickoff model_output per game, joined to nflverse closing line and result."""
    if t0 is None:
        fr = freeze_record(recs)
        if fr is None:
            raise RuntimeError("no preregistration record in the ledger")
        t0 = fr["logged_utc"]
    t0 = pd.Timestamp(t0)
    t0 = t0.tz_localize("UTC") if t0.tzinfo is None else t0.tz_convert("UTC")
    mo = pd.DataFrame([r for r in recs if r.get("record_type") == "model_output"])
    excl = {}
    if mo.empty:
        return pd.DataFrame(columns=["game_id", "season", "week", "result", "L", "pred", "E", "P", "L_pred"]), dict(n_records=0)
    mo["logged"] = pd.to_datetime(mo.logged_utc, utc=True)
    mo["kick"] = pd.to_datetime(mo.kickoff_utc, utc=True)
    shas = accepted_model_shas(recs)
    rules = {
        "kickoff_before_freeze": mo.kick <= t0,
        "logged_before_freeze": mo.logged < t0,
        "logged_at_or_after_kickoff": mo.logged >= mo.kick,
        "model_version_below_1.2.0": mo.model_version.map(_ver) < PROSPECTIVE_MIN_MODEL_VERSION,
        "params_not_frozen": mo.params_sha != params_sha(),
        "model_code_not_frozen": ~mo.model_code_sha.isin(shas),
    }
    bad = pd.Series(False, index=mo.index)
    for k, m in rules.items():
        excl[k] = int((m & ~bad).sum())
        bad |= m
    ok = mo[~bad].sort_values("logged").groupby("game_id").tail(1).sort_values(["kick", "game_id"])
    g = games[["game_id", "result", "spread_line", "game_type"]].rename(columns={"spread_line": "L"})
    f = ok.merge(g, on="game_id", how="left").reset_index(drop=True)
    excl["records"] = int(len(mo))
    excl["games_with_eligible_prediction"] = int(len(f))
    excl["awaiting_result"] = int(f.result.isna().sum())
    excl["missing_closing_spread"] = int((f.result.notna() & f.L.isna()).sum())
    f = f.rename(columns={"pred_margin": "pred", "spread_epa": "E", "spread_pts": "P", "line_at_prediction": "L_pred"})
    keep = ["game_id", "season", "week", "game_type", "kickoff_utc", "logged_utc", "result", "L", "pred", "E", "P", "L_pred"]
    return f[[c for c in keep if c in f]], excl


# ------------------------------------------------------------------ rendering
def _fmt(st, k="est"):
    v = st.get(k) if isinstance(st, dict) else st
    return "n/a" if v is None or (isinstance(v, float) and np.isnan(v)) else f"{v:+.3f}"


def render(res: dict, title: str) -> str:
    L = [f"# {title}", "", f"Protocol `{PROTOCOL_ID}` - sample **{res['sample']}**"
         + (f", look {res['look']}" if res.get("look") else "") + f" - computed {res['computed_utc']}", ""]
    c = res["counts"]
    L += [f"Games n={c['n']} (agree {c['n_A']}, disagree {c['n_D']}, excluded-on-line {c['n_X']}), "
          f"week clusters {c['n_weeks']}, seasons {c['seasons']}." , ""]
    if res.get("note"):
        L += [f"**{res['note']}**", ""]
    L += ["## Decisions", ""] + [f"- **{k}**: {v}" for k, v in res["decisions"].items()] + [""]
    if not res.get("boot"):
        return "\n".join(L)
    a = f"{ALPHA_PER_LOOK:.4f}"
    L += ["## Estimates (week-clustered bootstrap, B=%d, seed %d)" % (res["n_boot"], res["seed"]), "",
          f"| statistic | estimate | se | one-sided 95% LB | one-sided {1 - ALPHA_PER_LOOK:.2%} LB | 90% CI | discovery (in-sample) |",
          "|---|---|---|---|---|---|---|"]
    for k, st in res["boot"].items():
        ref = DISCOVERY_REFERENCE.get(k)
        L.append(f"| {k} | {_fmt(st)} | {st['se']:.3f} | {st['q'][f'{ALPHA:.4f}']:+.3f} | {st['q'][a]:+.3f} | "
                 f"[{st['q'][f'{ALPHA:.4f}']:+.3f}, {st['q'][f'{1 - ALPHA:.4f}']:+.3f}] | {'' if ref is None else f'{ref:+.3f}'} |")
    if res.get("epa_side_binomial_p"):
        p = res["epa_side_binomial_p"]
        L += ["", f"EPA-side ATS in disagreement games: {res['boot']['epa_side_win_rate_D']['est']:.3%} "
              f"(n={c['n_epa_side_D']}); naive one-sided p vs 50% = {p['vs_half']:.3f}, vs 52.38% = {p['vs_breakeven_110']:.3f}."]
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sample", choices=["prospective", "discovery"], required=True)
    ap.add_argument("--look", type=int, choices=sorted(LOOK_SEASONS))
    ap.add_argument("--frame", help="pickled frame (discovery reference only)")
    ap.add_argument("--n-boot", type=int, default=N_BOOT)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    if a.sample == "discovery":
        d = pd.read_pickle(a.frame)
        f = pd.DataFrame(dict(game_id=d.game_id, season=d.season, week=d.week, result=d.result, L=d.spread_line,
                              pred=d.pred_margin, E=d.spread_epa, P=d.spread_pts))
        res = evaluate(f, "discovery", n_boot=a.n_boot)
        title = "H5/H6 discovery sample (in-sample reference, not evidence)"
    else:
        from . import ledger, data
        recs = ledger.read()
        games = pd.read_csv(data.DATA_DIR / "games.csv")
        f, excl = prospective_frame(recs, games)
        res = evaluate(f, "prospective", look=a.look, n_boot=a.n_boot)
        res["exclusions"] = excl
        title = "H5/H6 prospective evaluation" + (f" - planned look {a.look}" if a.look else " - INTERIM, NO DECISION")
    md = render(res, title)
    out = Path(a.out) if a.out else OUT_DIR / f"{a.sample}{'_look' + str(a.look) if a.look else ''}_latest"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".json").write_text(json.dumps(res, indent=1, default=str))
    out.with_suffix(".md").write_text(md)
    print(md)
    return res


if __name__ == "__main__":
    main()
