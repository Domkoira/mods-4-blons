"""Render a scan JSON into the markdown opportunity report."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .scan import MIN_EV, HYPOTHESES

ROOT = Path(__file__).resolve().parent.parent


def dec_to_american(d):
    return round((d - 1) * 100) if d >= 2 else round(-100 / (d - 1))


def required_price(p_win, p_push, ev_target):
    """Minimum decimal odds for EV >= ev_target given win/push probabilities."""
    if p_win <= 0:
        return None
    return 1 + (ev_target + 1 - p_win - p_push) / p_win


def fmt_am(a):
    return f"{a:+.0f}" if a is not None else "—"


def render(scan: dict, verification_notes: list[str] | None = None) -> str:
    meta, c = scan["meta"], pd.DataFrame(scan["candidates"])
    it = meta["info_test"]
    gates = pd.DataFrame(list(c["gates"]))
    rec = c[c.status == "RECOMMENDED"]
    wl = c[c.status == "WATCHLIST"]
    L = []
    L.append(f"# NFL opportunity scan — {meta['run_utc']} (model {meta['model_version']})\n")
    L.append(f"Universe: **{c.game_id.nunique()} games × 3 markets × 2 sides = {len(c)} candidates** "
             f"(every priced upcoming game, weeks {c.week.min()}–{c.week.max()}). "
             f"Quote sources: {', '.join(meta['quote_sources'])}; verified live quotes present: **{meta['any_verified_quotes']}**.\n")
    L.append("## Primary recommendations\n")
    if rec.empty:
        L.append("**NO QUALIFIED OPPORTUNITIES IDENTIFIED.**\n")
    else:
        L.append("| Game | Selection | Book | Odds | Posterior P(win) | EV | Conservative EV | Variants + |\n|---|---|---|---|---|---|---|---|")
        for r in rec.sort_values("ev_posterior", ascending=False).itertuples():
            L.append(f"| {r.matchup} | {r.selection} | {r.book} | {r.odds:+.0f} | {r.p_posterior_win:.3f} | {r.ev_posterior:+.1%} | {r.ev_conservative:+.1%} | {r.variant_pass_share:.0%} |")
        L.append("")

    L.append("## Qualification funnel\n")
    L.append("| Gate | Candidates passing |\n|---|---|")
    names = dict(G1_price="G1 verified & current price", G2_data="G2 reliable data", G3_estimate="G3 independent estimate (model families agree)",
                 G4_positive_ev=f"G4 posterior EV ≥ {MIN_EV:.0%} after vig", G5_robust="G5 robust (conservative c & ≥90% variants)",
                 G6_adversarial="G6 adversarial review (no blocking flag)")
    for k, v in names.items():
        L.append(f"| {v} | {int(gates[k].sum())} / {len(gates)} |")
    L.append(f"| **All six** | **{int(gates.all(axis=1).sum())}** |\n")

    L.append("## Watchlist (separate from recommendations — not bets)\n")
    if wl.empty:
        L.append("No candidate reached positive posterior EV, so the formal watchlist is empty. "
                 "Below are the **closest candidates** and the **price at which each would clear G4 and G5**, "
                 "i.e. conditions to check against live multi-book prices, not opinions about the games.\n")
    near = c.sort_values("ev_posterior", ascending=False).head(10)
    L.append("| Game | Selection | Listed odds | Model Δ (pts) | Δ needed | Posterior EV | Price needed to qualify | Blocking flags |\n|---|---|---|---|---|---|---|---|")
    for r in near.itertuples():
        p_post, p_push = r.p_posterior_win, r.p_push
        p_mkt = (1 - p_push) * r.consensus_fair
        d1 = required_price(p_post, p_push, MIN_EV)          # G4 at point-estimate c
        d0 = required_price(p_mkt, p_push, 0.0)               # G5: beat consensus fair (c_lo10 clipped to 0)
        need = dec_to_american(max(d1, d0)) if d1 and d0 else None
        bl = ", ".join(sorted({f["code"] for f in r.flags if f["blocking"]})) or "—"
        be = f"{r.breakeven_disagreement:+.1f}" if r.breakeven_disagreement is not None and not pd.isna(r.breakeven_disagreement) else "—"
        L.append(f"| {r.matchup} (W{r.week}) | {r.selection} | {r.odds:+.0f} | {r.disagreement:+.1f} | {be} | {r.ev_posterior:+.1%} | {fmt_am(need)} | {bl} |")
    L.append("")

    if "hypotheses" in c:
        L.append("### Pre-registered hypotheses tracked prospectively (never bet until confirmed out-of-sample)\n")
        for h, desc in HYPOTHESES.items():
            x = c[c.hypotheses.apply(lambda t: isinstance(t, list) and h in t)]
            L.append(f"- **{h}** — {desc}  \n  This scan: {len(x)} tagged candidate(s)" +
                     (": " + "; ".join(f"{r.matchup} {r.selection} (Δ {r.disagreement:+.1f})" for r in x.itertuples()) if len(x) else "") + "\n")

    if verification_notes:
        L.append("## Price verification (gate 1) — adversarial findings\n")
        L += [f"- {n}" for n in verification_notes]
        L.append("")

    L.append("## Why the bar is where it is — model vs market, out of sample\n")
    L.append("Information test: `(outcome − line) = a + c·(model − line)`, cluster-bootstrapped by week, 2018–2026 walk-forward predictions vs **closing** lines.\n")
    L.append("| Market | c (info beyond market) | 90% CI | n | sd of model–market gap |\n|---|---|---|---|---|")
    for m in ("spread", "total", "moneyline"):
        x = it[m]
        L.append(f"| {m} | {x['c']:+.3f} | [{x['lo05']:+.3f}, {x['hi95']:+.3f}] | {x['n']} | {x['sd_disagree']:.2f} |")
    L.append("\nWith c ≈ 0.1 on spreads, a 5-point disagreement moves the posterior ~0.5 pt — worth ~1.5% win probability, "
             "less than the ~2.4% needed to beat −110. Breaking even requires a ~7.5-point disagreement, which historically "
             "is almost always a model blind spot (QB change, injury) rather than market error. Because the lower CI bound "
             "of c is ≤ 0 in every market, G5 currently reduces to *the price must beat the consensus no-vig fair price*: "
             "the only qualifying edge class today is price dislocation across books, with the model as a tie-breaker.\n")

    fl = pd.Series([code for fs in c["flags"] for code in {f["code"] for f in fs if f["blocking"]}]).value_counts()
    L.append("## Rejections by blocking flag (candidate count)\n")
    L += [f"- `{k}`: {v}" for k, v in fl.items()]
    L.append("")
    L.append("## Raw-model 'edges' that were rejected (illustration of model confidence ≠ profitability)\n")
    L.append("| Game | Selection | Odds | Raw model EV | Posterior EV |\n|---|---|---|---|---|")
    for r in c.sort_values("ev_model_raw", ascending=False).head(6).itertuples():
        L.append(f"| {r.matchup} | {r.selection} | {r.odds:+.0f} | {r.ev_model_raw:+.1%} | {r.ev_posterior:+.1%} |")
    L.append("\nOver 2018–26 the same raw model claimed +11.5% average EV on 2,001 spread bets and realised −2.8% (closing prices).\n")
    return "\n".join(L)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("scan_json")
    ap.add_argument("--notes", help="JSON list of verification notes")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    notes = json.loads(Path(a.notes).read_text()) if a.notes else None
    Path(a.out).write_text(render(json.loads(Path(a.scan_json).read_text()), notes))
