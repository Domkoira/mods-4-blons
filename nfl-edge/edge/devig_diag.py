"""De-vig method diagnostics (v1.2).

PRE-SPECIFIED (committed before any result of this module was computed):

  Data      nflverse games.csv closing prices; completed games, seasons 2006-2025.  2026 is excluded:
            incomplete, and it overlaps the prospective period.
  Markets   moneyline: home win (ties excluded);
            spread: home covers at spread_line (pushes excluded);
            total: over at total_line (pushes excluded).
  Methods   multiplicative, additive, power, shin, odds_ratio (all parameter-free).
  Windows   A = 2006-2017, B = 2018-2025.  No method has a free parameter, so nothing is fitted.  The
            split guards against picking a method on one window and reporting it on the same window.
  Metrics   log loss (primary, proper); Brier; calibration-in-the-large (mean p - mean y);
            calibration slope (logistic regression of y on logit p; 1 = calibrated).
  Strata    market x odds band.
            ML: favourite's power-fair probability in [.5,.6), [.6,.7), [.7,.8), [.8,1].
            spread/total: asymmetry of the raw implied probabilities |q1-q2|: symmetric < .005,
            mild [.005, .03), strong >= .03.
  Paired    per-game delta log loss of each method vs power; week-clustered bootstrap, B=1000, seed 7.
  Decision  power stays the default unless, for a market, another method has lower log loss than
            power in BOTH windows AND window B's 95% interval of the mean delta excludes zero.
            EV is reported only as a sensitivity (how far EV moves between methods at the same price)
            and is NEVER an input to the choice.

    python -m edge.devig_diag   ->  reports/diagnostics/09_devig_diagnostics.{md,json}
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import data, market as mk

ROOT = Path(__file__).resolve().parent.parent
METHODS = ["multiplicative", "additive", "power", "shin", "odds_ratio"]
WINDOWS = {"A_2006_2017": (2006, 2017), "B_2018_2025": (2018, 2025)}
N_BOOT, SEED = 1000, 7
P_CLIP = 1e-6
ML_BANDS = [(0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 1.0001)]
ASYM_BANDS = [("symmetric", 0.0, 0.005), ("mild", 0.005, 0.03), ("strong", 0.03, 9.0)]


def build(games: pd.DataFrame) -> pd.DataFrame:
    """One row per game x market with every method's fair probability for the positive side."""
    g = games[games.result.notna() & games.season.between(2006, 2025)]
    rows = []
    specs = [("moneyline", "home_moneyline", "away_moneyline", lambda r: r.result, 0.0),
             ("spread", "home_spread_odds", "away_spread_odds", lambda r: r.result, "spread_line"),
             ("total", "over_odds", "under_odds", lambda r: r.total, "total_line")]
    for market, c1, c2, outcome, line in specs:
        h = g[g[c1].notna() & g[c2].notna()]
        if market != "moneyline":
            h = h[h[line].notna()]
        for r in h.itertuples():
            a1, a2 = getattr(r, c1), getattr(r, c2)
            try:
                mk.validate_american(a1), mk.validate_american(a2)
            except mk.OddsError:
                continue
            L = 0.0 if market == "moneyline" else getattr(r, line)
            v = outcome(r) - L
            if v == 0:
                continue                                # tie / push: excluded
            q1, q2 = float(mk.implied_prob(a1)), float(mk.implied_prob(a2))
            row = dict(game_id=r.game_id, season=int(r.season), week=int(r.week), market=market, a1=a1, a2=a2,
                       y=int(v > 0), q1=q1, q2=q2, overround=q1 + q2 - 1, asym=abs(q1 - q2))
            for m in METHODS:
                row[f"p_{m}"] = float(mk.devig(a1, a2, m))
            rows.append(row)
    d = pd.DataFrame(rows)
    fav = np.maximum(d.p_power, 1 - d.p_power)
    d["band"] = np.where(d.market == "moneyline",
                         pd.cut(fav, [b[0] for b in ML_BANDS] + [ML_BANDS[-1][1]], right=False,
                                labels=[f"fav {a:.1f}-{min(b, 1):.1f}" for a, b in ML_BANDS]).astype(str),
                         pd.cut(d.asym, [b[1] for b in ASYM_BANDS] + [ASYM_BANDS[-1][2]], right=False,
                                labels=[b[0] for b in ASYM_BANDS]).astype(str))
    d["window"] = np.where(d.season <= 2017, "A_2006_2017", "B_2018_2025")
    return d


def _ll(p, y):
    p = np.clip(p, P_CLIP, 1 - P_CLIP)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def calib_slope(p, y, iters=50):
    """Logistic regression y ~ a + b*logit(p) by Newton; returns b (1 = calibrated)."""
    x = np.log(np.clip(p, P_CLIP, 1 - P_CLIP) / (1 - np.clip(p, P_CLIP, 1 - P_CLIP)))
    X = np.column_stack([np.ones(len(x)), x])
    w = np.array([0.0, 1.0])
    for _ in range(iters):
        mu = 1 / (1 + np.exp(-X @ w))
        H = X.T @ (X * (mu * (1 - mu))[:, None]) + 1e-9 * np.eye(2)
        step = np.linalg.solve(H, X.T @ (y - mu))
        w += step
        if np.abs(step).max() < 1e-10:
            break
    return float(w[1])


def metrics(d: pd.DataFrame) -> dict:
    y = d.y.to_numpy(float)
    out = {"n": int(len(d)), "base_rate": float(y.mean()) if len(d) else None}
    for m in METHODS:
        p = d[f"p_{m}"].to_numpy(float)
        out[m] = dict(log_loss=float(_ll(p, y).mean()), brier=float(((p - y) ** 2).mean()),
                      cal_in_large=float(p.mean() - y.mean()),
                      cal_slope=calib_slope(p, y) if len(d) >= 50 and d[f"p_{m}"].std() > 1e-6 else None)
    return out


def paired_delta(d: pd.DataFrame, n_boot=N_BOOT, seed=SEED) -> dict:
    """Mean per-game log-loss difference (method - power), week-clustered bootstrap CI."""
    y = d.y.to_numpy(float)
    base = _ll(d.p_power.to_numpy(float), y)
    key = (d.season.astype(str) + "-" + d.week.astype(str)).to_numpy()
    codes, inv = np.unique(key, return_inverse=True)
    rng = np.random.default_rng(seed)
    draws = [rng.integers(0, len(codes), len(codes)) for _ in range(n_boot)]
    out = {}
    for m in METHODS:
        if m == "power":
            continue
        delta = _ll(d[f"p_{m}"].to_numpy(float), y) - base
        s = np.bincount(inv, weights=delta, minlength=len(codes))
        c = np.bincount(inv, minlength=len(codes)).astype(float)
        bs = np.array([s[i].sum() / c[i].sum() for i in draws])
        out[m] = dict(mean=float(delta.mean()), lo95=float(np.quantile(bs, .025)), hi95=float(np.quantile(bs, .975)),
                      share_games_better=float((delta < 0).mean()))
    return out


def ev_sensitivity(d: pd.DataFrame) -> dict:
    """How far EV (per unit, side 1 at its quoted price) moves when only the de-vig method changes."""
    dec = np.array([mk.american_to_decimal(a) for a in d.a1])
    ev_power = d.p_power.to_numpy() * dec - 1
    out = {}
    for m in METHODS:
        if m == "power":
            continue
        diff = (d[f"p_{m}"].to_numpy() * dec - 1) - ev_power
        out[m] = dict(mean_abs_pp=float(100 * np.abs(diff).mean()), p95_abs_pp=float(100 * np.quantile(np.abs(diff), .95)),
                      max_abs_pp=float(100 * np.abs(diff).max()))
    return out


def decide(res: dict) -> dict:
    """Apply the pre-specified rule per market."""
    out = {}
    for market in ("moneyline", "spread", "total"):
        r = res["by_market"][market]
        winners = []
        for m in METHODS:
            if m == "power":
                continue
            a = r["windows"]["A_2006_2017"]["paired_vs_power"][m]["mean"]
            b = r["windows"]["B_2018_2025"]["paired_vs_power"][m]
            if a < 0 and b["mean"] < 0 and b["hi95"] < 0:
                winners.append(m)
        out[market] = dict(default="power" if not winners else f"REVIEW: {winners} beat power under the pre-specified rule",
                           methods_meeting_rule=winners)
    return out


def run() -> dict:
    games = pd.read_csv(data.DATA_DIR / "games.csv")
    d = build(games)
    res = dict(spec=__doc__.split("PRE-SPECIFIED")[1].split("python -m")[0].strip(), n_rows=int(len(d)), by_market={})
    for market, dm in d.groupby("market"):
        r = dict(all=metrics(dm), windows={}, bands={}, ev_sensitivity=ev_sensitivity(dm),
                 overround=dict(mean=float(dm.overround.mean()), p05=float(dm.overround.quantile(.05)),
                                p95=float(dm.overround.quantile(.95))))
        for w, dw in dm.groupby("window"):
            r["windows"][w] = dict(metrics=metrics(dw), paired_vs_power=paired_delta(dw))
        for b, db in dm.groupby("band"):
            r["bands"][b] = dict(metrics=metrics(db), paired_vs_power=paired_delta(db, n_boot=300),
                                 ev_sensitivity=ev_sensitivity(db))
        res["by_market"][market] = r
    res["decision"] = decide(res)
    return res


def render(res: dict) -> str:
    L = ["# 09 — De-vig method diagnostics (v1.2)", "",
         "Pre-specified analysis; the rule was committed before any result was computed:", "", "```", res["spec"], "```", "",
         f"Rows (game × market, ties and pushes excluded): {res['n_rows']}.", "", "## Decision (pre-specified rule)", ""]
    for m, d in res["decision"].items():
        L.append(f"- **{m}**: {d['default']}")
    for market, r in res["by_market"].items():
        a = r["all"]
        L += ["", f"## {market} (n={a['n']}, base rate {a['base_rate']:.3f}, mean overround {100 * r['overround']['mean']:.2f}%)", "",
              "| method | log loss | Brier | calibration-in-the-large | calibration slope | Δ log loss vs power, window A | window B [95% CI] | share of games better | EV shift vs power: mean / p95 / max (pp) |",
              "|---|---|---|---|---|---|---|---|---|"]
        for m in METHODS:
            mm = a[m]
            pa = r["windows"]["A_2006_2017"]["paired_vs_power"].get(m)
            pb = r["windows"]["B_2018_2025"]["paired_vs_power"].get(m)
            ev = r["ev_sensitivity"].get(m)
            cs = "n/a" if mm["cal_slope"] is None else f"{mm['cal_slope']:.3f}"
            L.append(f"| {m} | {mm['log_loss']:.5f} | {mm['brier']:.5f} | {mm['cal_in_large']:+.4f} | {cs} | "
                     + ("—" if pa is None else f"{pa['mean']:+.5f}") + " | "
                     + ("—" if pb is None else f"{pb['mean']:+.5f} [{pb['lo95']:+.5f}, {pb['hi95']:+.5f}]") + " | "
                     + ("—" if pb is None else f"{pb['share_games_better']:.2f}") + " | "
                     + ("—" if ev is None else f"{ev['mean_abs_pp']:.2f} / {ev['p95_abs_pp']:.2f} / {ev['max_abs_pp']:.2f}") + " |")
        L += ["", "By odds band (all windows):", "", "| band | n | power cal-in-large | mult cal-in-large | shin cal-in-large | odds-ratio cal-in-large | Δ LL mult vs power [95%] | Δ LL shin vs power [95%] | EV shift mult vs power, mean pp |",
              "|---|---|---|---|---|---|---|---|---|"]
        for b, rb in sorted(r["bands"].items()):
            mt, pv, ev = rb["metrics"], rb["paired_vs_power"], rb["ev_sensitivity"]
            L.append(f"| {b} | {mt['n']} | {mt['power']['cal_in_large']:+.4f} | {mt['multiplicative']['cal_in_large']:+.4f} | "
                     f"{mt['shin']['cal_in_large']:+.4f} | {mt['odds_ratio']['cal_in_large']:+.4f} | "
                     f"{pv['multiplicative']['mean']:+.5f} [{pv['multiplicative']['lo95']:+.5f}, {pv['multiplicative']['hi95']:+.5f}] | "
                     f"{pv['shin']['mean']:+.5f} [{pv['shin']['lo95']:+.5f}, {pv['shin']['hi95']:+.5f}] | "
                     f"{ev['multiplicative']['mean_abs_pp']:.2f} |")
    return "\n".join(L) + "\n"


def main():
    res = run()
    out = ROOT / "reports" / "diagnostics" / "09_devig_diagnostics"
    out.with_suffix(".json").write_text(json.dumps(res, indent=1, default=str))
    out.with_suffix(".md").write_text(render(res))
    print(render(res))
    return res


if __name__ == "__main__":
    main()
