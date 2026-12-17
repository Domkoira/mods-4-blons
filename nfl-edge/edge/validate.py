"""Reproduce the out-of-sample validation report (reports/validation.md)."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from . import backtest as bt, market as mk
from .model import build_dists
from .pipeline import prepare, walk_forward_features, stage2_predictions
from .scan import load_params

ROOT = Path(__file__).resolve().parent.parent


def main():
    P = load_params()
    games, pbp = prepare()
    df = bt.add_model_probs(stage2_predictions(walk_forward_features(games, pbp, P)), *build_dists(games))
    done = df[df.result.notna() & df.pred_margin.notna() & (df.season >= 2018)]
    L = ["# Out-of-sample validation\n",
         f"Frozen params (tuned on 2018–21 forecast RMSE only, market-free): `{json.dumps(json.loads((ROOT / 'params.json').read_text()))}`\n",
         "All predictions are walk-forward: ratings use only games before the week; stage-2 maps use only earlier seasons. Lines are nflverse closing lines.\n",
         "## Accuracy and information beyond the market\n",
         "| Period | n | Margin RMSE model / market | Total RMSE model / market | c spread [90% CI] | c total [90% CI] | c ML [90% CI] | Brier home-win model / market |",
         "|---|---|---|---|---|---|---|---|"]
    for name, sub in [("2018–21 (tuning)", done[done.season <= 2021]), ("2022–26 (test)", done[done.season >= 2022]), ("2018–26", done)]:
        it = bt.info_test(sub, n_boot=1000)
        m = sub[sub.home_moneyline.notna() & (sub.result != 0)]
        pm = np.array([mk.devig_power(h, a) for h, a in zip(m.home_moneyline, m.away_moneyline)])
        y = (m.result > 0).astype(float)
        f = lambda k: f"{it[k]['c']:+.2f} [{it[k]['lo05']:+.2f}, {it[k]['hi95']:+.2f}]"
        L.append(f"| {name} | {len(sub)} | {np.sqrt(((sub.result - sub.pred_margin) ** 2).mean()):.2f} / {np.sqrt(((sub.result - sub.spread_line) ** 2).mean()):.2f} | "
                 f"{np.sqrt(((sub.total - sub.pred_total) ** 2).mean()):.2f} / {np.sqrt(((sub.total - sub.total_line) ** 2).mean()):.2f} | "
                 f"{f('spread')} | {f('total')} | {f('moneyline')} | {bt.brier(m.p_home_win_model, y):.4f} / {bt.brier(pm, y):.4f} |")
    L.append("\n## Season-by-season information slope (drift / heterogeneity)\n")
    d = done.assign(x=done.pred_margin - done.spread_line, y=done.result - done.spread_line)
    rows = [(s, *stats.linregress(g.x, g.y)[0:1], stats.linregress(g.x, g.y).stderr, len(g)) for s, g in d.groupby("season")]
    t = pd.DataFrame(rows, columns=["season", "c", "se", "n"])
    w = 1 / t.se ** 2; cbar = (w * t.c).sum() / w.sum(); Q = (w * (t.c - cbar) ** 2).sum()
    L.append("| Season | c | se | n |\n|---|---|---|---|")
    L += [f"| {int(r.season)} | {r.c:+.3f} | {r.se:.3f} | {int(r.n)} |" for r in t.itertuples()]
    L.append(f"\nPooled c = {cbar:.3f}; Cochran Q = {Q:.2f} on {len(t) - 1} df (p = {1 - stats.chi2.cdf(Q, len(t) - 1):.2f}). "
             "No evidence the slope varies by season, so any single season's estimate (including 2026's) is shrunk to the pooled value.\n")
    L.append("## Naive strategy: trust the raw model (closing prices, 2018–26)\n")
    tab, bets = bt.roi_sim(done)
    L.append("| Market | EV threshold | Bets | Realised ROI | SE | Model-claimed mean EV |\n|---|---|---|---|---|---|")
    L += [f"| {r.market} | {r.ev_threshold:.0%} | {r.n_bets} | {r.roi:+.1%} | {r.roi_se:.1%} | {r.mean_model_ev:+.1%} |" for r in tab.itertuples()]
    b = bets[(bets.market == "moneyline") & (bets.ev > 0.04)].copy()
    b["band"] = pd.cut(b.odds, [-10000, -300, -150, 100, 200, 400, 10000])
    L.append("\nMoneyline by price band (model EV > 4%):\n\n| Band | Bets | ROI |\n|---|---|---|")
    L += [f"| {k} | {int(v['size'])} | {v['mean']:+.1%} |" for k, v in b.groupby("band", observed=True).pnl.agg(["size", "mean"]).iterrows()]
    (ROOT / "reports" / "validation.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
