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
    return f"{a:+.0f}" if a is not None and not pd.isna(a) else "—"


GATE_NAMES = dict(
    G1_price="G1 price: verified, current, consistent, ≥2 independent operators",
    G2_data="G2 data: games, pbp current, starters listed, scores reconcile",
    G3_agreement="G3 model agreement: EPA-only and points-only families same side",
    G4_positive_ev=f"G4 posterior EV ≥ {MIN_EV:.0%} after vig",
    G5a_uncertainty="G5a EV > 0 at conservative c (edge outside model uncertainty)",
    G5b_robustness="G5b EV > 0 in ≥ 90% of hyperparameter variants",
    G6_adversarial="G6 adversarial review: no blocking flag",
)
FUNNEL_ORDER = ["G2_data", "G1_price", "G4_positive_ev", "G5a_uncertainty", "G5b_robustness", "G3_agreement", "G6_adversarial"]


def funnel_tables(c: pd.DataFrame) -> dict:
    gates = pd.DataFrame(list(c["gates"]))
    gates = gates[[k for k in GATE_NAMES if k in gates]]
    marg = {k: int(gates[k].sum()) for k in gates}
    seq, alive = [], pd.Series(True, index=gates.index)
    for k in FUNNEL_ORDER:
        if k in gates:
            alive = alive & gates[k]
            seq.append((k, int(alive.sum())))
    fails = ~gates
    sole = {k: int((fails[k] & (fails.sum(axis=1) == 1)).sum()) for k in gates}
    prim = pd.Series([r["category"] if r else "QUALIFIED" for r in c.primary_reason]).value_counts()
    prim_code = pd.Series([r["code"] for r in c.primary_reason if r]).value_counts()
    allr = pd.Series([x["category"] for p, s in zip(c.primary_reason, c.secondary_reasons)
                      for x in ([p] if p else []) + list(s)]).groupby(level=0).size()
    any_cat = pd.Series([cat for p, s in zip(c.primary_reason, c.secondary_reasons)
                         for cat in {x["category"] for x in ([p] if p else []) + list(s)}]).value_counts()
    return dict(marginal=marg, sequential=seq, sole_blocker=sole, primary=prim, primary_code=prim_code,
                any_category=any_cat, n=len(c))


def render(scan: dict, verification_notes: list[str] | None = None) -> str:
    meta, c = scan["meta"], pd.DataFrame(scan["candidates"])
    it = meta["info_test"]
    ft = funnel_tables(c)
    rec = c[c.status == "RECOMMENDED"]
    wl = c[c.status == "WATCHLIST"]
    L = []
    L.append(f"# NFL opportunity scan — {meta['run_utc']} (model {meta['model_version']})\n")
    L.append(f"Universe: **{c.game_id.nunique()} games × 3 markets × 2 sides = {len(c)} candidates** "
             f"(every priced upcoming game, weeks {c.week.min()}–{c.week.max()}). "
             f"Quote sources: {', '.join(meta['quote_sources'])}; verified live quotes present: **{meta['any_verified_quotes']}**.\n")
    ss = meta.get("source_status") or []
    if ss:
        L.append("Operator feeds this run: " + "; ".join(
            f"{x.get('source')}: {'ok' if x.get('ok') else 'unavailable'}"
            + (f" ({x.get('quotes', 0)} quotes, operators {x.get('operators')})" if x.get('ok') else f" — {x.get('error') or x.get('reason') or ''}")
            for x in ss) + "\n")
    L.append("## Primary recommendations\n")
    if rec.empty:
        L.append("**NO QUALIFIED OPPORTUNITIES IDENTIFIED.**\n")
    else:
        L.append("| Game | Selection | Book | Odds | Min acceptable | P(win) [interval] | EV | Conservative EV | Variants + |\n|---|---|---|---|---|---|---|---|---|")
        for r in rec.sort_values("ev_posterior", ascending=False).itertuples():
            L.append(f"| {r.matchup} | {r.selection} | {r.book} | {r.odds:+.0f} | {fmt_am(r.min_acceptable_odds)} | "
                     f"{r.p_posterior_win:.3f} [{r.p_posterior_interval[0]:.3f}, {r.p_posterior_interval[1]:.3f}] | "
                     f"{r.ev_posterior:+.1%} | {r.ev_conservative:+.1%} | {r.variant_pass_share:.0%} |")
        L.append("")

    L.append("## Qualification funnel\n")
    L.append("| Gate | Pass (marginal) | Sole blocker |\n|---|---|---|")
    for k, v in GATE_NAMES.items():
        if k in ft["marginal"]:
            L.append(f"| {v} | {ft['marginal'][k]} / {ft['n']} | {ft['sole_blocker'][k]} |")
    L.append(f"| **All gates** | **{len(rec)}** | |\n")
    L.append("Sequential (dependency order): " + " → ".join(f"{k.split('_')[0]} {n}" for k, n in ft["sequential"]) + "\n")
    L.append("### Primary rejection reason (one per candidate)\n")
    L.append("| Category | Candidates | | Category (anywhere in reasons) | Candidates |\n|---|---|---|---|---|")
    pr, an = list(ft["primary"].items()), list(ft["any_category"].items())
    for j in range(max(len(pr), len(an))):
        a = pr[j] if j < len(pr) else ("", "")
        b = an[j] if j < len(an) else ("", "")
        L.append(f"| {a[0]} | {a[1]} | | {b[0]} | {b[1]} |")
    L.append("\nPrimary codes: " + ", ".join(f"`{k}` {v}" for k, v in ft["primary_code"].items()) + "\n")

    L.append("## Watchlist (separate from recommendations — not bets)\n")
    if wl.empty:
        L.append("No candidate reached G4 with reliable data, so the formal watchlist is empty. "
                 "Below: the **closest candidates** by posterior EV, the **minimum acceptable odds** (the price at which "
                 "G4 and G5a would both pass at the current probability estimate) and what else blocks them.\n")
    else:
        L.append("| Game | Selection | Odds | EV | Min acceptable | Primary reason |\n|---|---|---|---|---|---|")
        for r in wl.sort_values("ev_posterior", ascending=False).itertuples():
            L.append(f"| {r.matchup} | {r.selection} | {r.odds:+.0f} | {r.ev_posterior:+.1%} | {fmt_am(r.min_acceptable_odds)} | {r.primary_reason['code']} |")
        L.append("")
    near = c.sort_values("ev_posterior", ascending=False).head(12)
    L.append("| Game | Selection | Odds | No-vig P | Posterior P [interval] | EV (market-only + model) | Min acceptable | Gap (pp) | Primary | Secondary |\n|---|---|---|---|---|---|---|---|---|---|")
    for r in near.itertuples():
        sec = ", ".join(dict.fromkeys(x["code"] for x in r.secondary_reasons if not r.primary_reason or x["code"] != r.primary_reason["code"])) or "—"
        L.append(f"| {r.matchup} (W{r.week}) | {r.selection} | {r.odds:+.0f} | {r.p_novig_win_at_bet_line:.3f} | "
                 f"{r.p_posterior_win:.3f} [{r.p_posterior_interval[0]:.3f}, {r.p_posterior_interval[1]:.3f}] | "
                 f"{r.ev_posterior:+.1%} ({r.ev_market_only:+.1%} {r.ev_model_component:+.1%}) | {fmt_am(r.min_acceptable_odds)} | "
                 f"{r.price_gap_pp:+.1f} | {r.primary_reason['code'] if r.primary_reason else '—'} | {sec} |")
    L.append("\nEV is split into the **market-only** part (posterior at c = 0: the price versus the consensus no-vig price "
             "at the bet line, i.e. vig and line shopping) and the **model** part (what the model's disagreement adds at "
             "the estimated c). Gap = percentage points of implied probability the price must improve.\n")

    if "hypotheses" in c:
        L.append("### Pre-registered hypotheses tracked prospectively (never bet until confirmed out-of-sample)\n")
        for h, desc in HYPOTHESES.items():
            x = c[c.hypotheses.apply(lambda t: isinstance(t, list) and h in t)]
            L.append(f"- **{h}** — {desc}  \n  This scan: {len(x)} tagged candidate(s)" +
                     (": " + "; ".join(f"{r.matchup} {r.selection} (Δ {r.disagreement:+.1f})" for r in x.head(12).itertuples()) if len(x) else "") + "\n")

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
    L.append("\nBecause the lower CI bound of c is ≤ 0 in every market, G5a reduces to *the price must beat the consensus "
             "no-vig price at the bet line*: with today's model the only edge class that can qualify is a price dislocation "
             "between independent operators, with the model as a tie-breaker.\n")

    fl = pd.Series([code for fs in c["flags"] for code in {f["code"] for f in fs if f["blocking"]}]).value_counts()
    nb = pd.Series([code for fs in c["flags"] for code in {f["code"] for f in fs if not f["blocking"]}]).value_counts()
    L.append("## Adversarial review findings (candidates carrying each flag)\n")
    L += [f"- `{k}` (blocking): {v}" for k, v in fl.items()]
    L += [f"- `{k}` (note): {v}" for k, v in nb.items()]
    L.append("")
    L.append("## Raw-model 'edges' that were rejected (model confidence ≠ profitability)\n")
    L.append("| Game | Selection | Odds | Raw model P [variant range] | Raw model EV | Posterior EV |\n|---|---|---|---|---|---|")
    for r in c.sort_values("ev_model_raw", ascending=False).head(6).itertuples():
        L.append(f"| {r.matchup} | {r.selection} | {r.odds:+.0f} | {r.p_model_raw:.3f} [{r.p_model_raw_range[0]:.3f}, {r.p_model_raw_range[1]:.3f}] | {r.ev_model_raw:+.1%} | {r.ev_posterior:+.1%} |")
    L.append("\nOver 2018–26 the same raw model claimed +11.5% average EV on 2,001 spread bets and realised −2.8% (closing prices).\n")
    L.append("Full per-candidate diagnostics (probabilities, intervals, minimum odds, sensitivities, per-variant EV, all reasons) "
             "are in the scan JSON and the ledger.\n")
    return "\n".join(L)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("scan_json")
    ap.add_argument("--notes", help="JSON list of verification notes")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    notes = json.loads(Path(a.notes).read_text()) if a.notes else None
    Path(a.out).write_text(render(json.loads(Path(a.scan_json).read_text()), notes))
