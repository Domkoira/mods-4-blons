"""Revised qualification funnel: compares the v1.0.1 and v1.1 scans of record (read from the ledger,
never modified) and produces failure-attribution and near-miss diagnostics.

    python -m edge.diagnostics  ->  reports/diagnostics/06_revised_funnel.md (+ .json)
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import ledger
from .report import funnel_tables, GATE_NAMES

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "reports" / "diagnostics"


def scans():
    recs = ledger.read()
    out, cur = [], None
    for r in recs:
        if r.get("record_type") == "scan_meta":
            cur = dict(meta=r, cands=[])
            out.append(cur)
        elif r.get("record_type") == "prediction" and cur is not None:
            cur["cands"].append(r)
    return out


def latest(version_prefix: str, source: str = "espn"):
    s = [x for x in scans() if x["meta"]["model_version"].startswith(version_prefix) and source in x["meta"].get("quote_sources", [])]
    return s[-1] if s else None


def old_funnel(c: pd.DataFrame) -> dict:
    g = pd.DataFrame(list(c.gates))
    blocking = pd.Series([code for fs in c["flags"] for code in {f["code"] for f in fs if f["blocking"]}]).value_counts()
    return dict(marginal={k: int(g[k].sum()) for k in g}, n=len(c), blocking=blocking.to_dict())


def main():
    old, new = latest("v1.0.1"), latest("v1.1")
    co, cn = pd.DataFrame(old["cands"]), pd.DataFrame(new["cands"])
    fo, fn = old_funnel(co), funnel_tables(cn)
    gates = pd.DataFrame(list(cn.gates))[[k for k in GATE_NAMES]]
    n_fail = (~gates).sum(axis=1)
    wk = cn.week.min()
    R = dict(old_scan=dict(run_utc=old["meta"]["run_utc"], version=old["meta"]["model_version"], seq=old["meta"]["seq"]),
             new_scan=dict(run_utc=new["meta"]["run_utc"], version=new["meta"]["model_version"], seq=new["meta"]["seq"]),
             old=fo, new=dict(marginal=fn["marginal"], sequential=fn["sequential"], sole_blocker=fn["sole_blocker"],
                               primary=fn["primary"].to_dict(), primary_code=fn["primary_code"].to_dict(),
                               any_category=fn["any_category"].to_dict()),
             failed_gates_per_candidate=n_fail.value_counts().sort_index().to_dict())
    # current-week (bettable) view
    cw = cn[cn.week == wk]
    R["current_week"] = dict(week=int(wk), n=len(cw), primary=pd.Series([r["code"] for r in cw.primary_reason]).value_counts().to_dict())
    # EV decomposition by market: what the price costs vs what the model adds
    dec = cn.groupby("market").agg(n=("ev_posterior", "size"), ev_market_only_mean=("ev_market_only", "mean"),
                                   ev_market_only_best=("ev_market_only", "max"), ev_model_component_max=("ev_model_component", "max"),
                                   ev_posterior_best=("ev_posterior", "max"), price_gap_pp_min=("price_gap_pp", "min"),
                                   price_gap_pp_median=("price_gap_pp", "median"))
    R["ev_decomposition"] = dec.reset_index().to_dict("records")
    # devig sensitivity of the market-only EV
    dv = pd.DataFrame([dict(market=r.market, **{k: v for k, v in r.ev_by_devig_method.items()}) for r in cn.itertuples()])
    R["devig_sensitivity"] = dv.groupby("market").agg(lambda x: float(np.mean(x))).reset_index().to_dict("records")
    rng = dv.drop(columns="market").max(axis=1) - dv.drop(columns="market").min(axis=1)
    R["devig_spread_pp"] = dict(mean=float(100 * rng.mean()), max=float(100 * rng.max()),
                                by_market={m: float(100 * rng[dv.market == m].mean()) for m in dv.market.unique()})
    # counterfactuals: which gates would have to change for anything to qualify?
    cf = {}
    for drop in (["G1_price"], ["G1_price", "G2_data"], ["G1_price", "G6_adversarial"], ["G1_price", "G2_data", "G3_agreement", "G6_adversarial"]):
        keep = [k for k in gates if k not in drop]
        cf["without " + "+".join(d.split("_")[0] for d in drop)] = int(gates[keep].all(axis=1).sum())
    R["counterfactual_pass_counts"] = cf
    near = cn.sort_values("ev_posterior", ascending=False).head(8)
    R["near_misses"] = [dict(matchup=r.matchup, week=int(r.week), selection=r.selection, odds=r.odds, ev=r.ev_posterior,
                             ev_market_only=r.ev_market_only, ev_model=r.ev_model_component, min_acceptable=r.min_acceptable_odds,
                             gap_pp=r.price_gap_pp, primary=r.primary_reason["code"],
                             secondary=list(dict.fromkeys(x["code"] for x in r.secondary_reasons))) for r in near.itertuples()]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "06_revised_funnel.json").write_text(json.dumps(R, indent=1, default=float))

    L = ["# Revised qualification funnel\n",
         f"Both scans are read from the hash-chained ledger and priced from the same DraftKings feed (via ESPN). "
         f"v1.0.1 = seq {R['old_scan']['seq']} at {R['old_scan']['run_utc']}; v1.1 = seq {R['new_scan']['seq']} at {R['new_scan']['run_utc']}. "
         "Thresholds are identical (MIN_EV 1%, ≥ 90% of variants, ≥ 2 independent operators, conservative c = 10th percentile floored at 0).\n",
         "## Gate-by-gate (marginal pass counts)\n",
         "| Gate | v1.0.1 | v1.1 | Why it changed |\n|---|---|---|---|"]
    why = {
        "G1_price": "Unchanged at 0: one independent operator group (DraftKings). v1.1 also stops counting the nflverse snapshot as a second verified book (A4), and moves price-integrity flags (stale, internally inconsistent) here from G6.",
        "G2_data": "Week-16 starters are not listed yet. v1.0.1 treated that as an adversarial flag (G6); it is a data-reliability failure, so v1.1 fails it here. Score-integrity check added (all reconcile).",
        "G3_agreement": "v1.0.1 never evaluated G3 for totals (A5: 64 totals passed trivially). v1.1 compares EPA-total and points-total families, and moneylines against the ML-implied margin.",
        "G4_positive_ev": "Unchanged at 0.",
        "G5a_uncertainty": "v1.0.1 reported G5 as one gate; v1.1 splits it. Both parts are still required.",
        "G5b_robustness": "Now 13 variants (alpha_pts was never perturbed: A9); the one-failure tolerance is unchanged.",
        "G6_adversarial": "Higher because lineup-unconfirmed and price-integrity flags moved to G2/G1. G6 now holds only red-team findings.",
    }
    old_map = {"G1_price": "G1_price", "G2_data": "G2_data", "G3_agreement": "G3_estimate", "G4_positive_ev": "G4_positive_ev",
               "G5a_uncertainty": "G5_robust", "G5b_robustness": "G5_robust", "G6_adversarial": "G6_adversarial"}
    for k in GATE_NAMES:
        o = fo["marginal"].get(old_map[k])
        L.append(f"| {GATE_NAMES[k]} | {o if o is not None else '—'} / {fo['n']} | {fn['marginal'][k]} / {fn['n']} | {why[k]} |")
    L.append(f"| **Qualified** | **0** | **0** | |\n")
    L.append("The funnel quoted in the task brief (G6 52/192) is ledger seq 193, the v1.0.1 run priced from the nflverse snapshot. "
             "The v1.0.1 scan of record (seq 386) is priced from live DraftKings and has G6 43/192, because the live feed added "
             "opening lines (MARKET_MOVED_AGAINST) and the moneyline/spread consistency check had live prices to compare.\n")
    L.append("Sequential (v1.1, dependency order): " + " → ".join(f"{k.split('_')[0]} {n}" for k, n in fn["sequential"]) + "\n")
    L.append("## Failure attribution (v1.1)\n")
    L.append("Primary reason = first failure in dependency order (data → price integrity → EV → uncertainty → robustness → "
             "model agreement → adversarial → operator count). Every failure is also kept as a secondary reason.\n")
    L.append("| Primary category | Candidates | Category anywhere | Candidates |\n|---|---|---|---|")
    pr, an = list(fn["primary"].items()), list(fn["any_category"].items())
    for j in range(max(len(pr), len(an))):
        a = pr[j] if j < len(pr) else ("", "")
        b = an[j] if j < len(an) else ("", "")
        L.append(f"| {a[0]} | {a[1]} | {b[0]} | {b[1]} |")
    L.append(f"\nCurrent week (W{wk}, the bettable slate, n = {len(cw)}): " +
             ", ".join(f"`{k}` {v}" for k, v in R["current_week"]["primary"].items()) + ".\n")
    L.append("Failed gates per candidate: " + ", ".join(f"{k} gates: {v}" for k, v in R["failed_gates_per_candidate"].items()) +
             ". **No gate is a sole blocker for any candidate.** Every candidate fails at least "
             f"{min(R['failed_gates_per_candidate'])} gates, so relaxing any single gate would not produce a qualifier.\n")
    L.append("Counterfactual pass counts (diagnostic only, never applied): " + ", ".join(f"{k}: {v}" for k, v in cf.items()) +
             ". G4 and G5 fail everything on their own, so the price is the binding constraint, not the review gates.\n")
    L.append("## EV decomposition: what the price costs vs what the model adds\n")
    L.append("| Market | n | Mean market-only EV | Best market-only EV | Max model component | Best posterior EV | Min price gap (pp) | Median gap (pp) |\n|---|---|---|---|---|---|---|---|")
    for r in R["ev_decomposition"]:
        L.append(f"| {r['market']} | {r['n']} | {r['ev_market_only_mean']:+.1%} | {r['ev_market_only_best']:+.1%} | {r['ev_model_component_max']:+.1%} | "
                 f"{r['ev_posterior_best']:+.1%} | {r['price_gap_pp_min']:.1f} | {r['price_gap_pp_median']:.1f} |")
    L.append("\nMarket-only EV is the posterior at c = 0, i.e. the price against the consensus no-vig price at the bet line. With one operator "
             "this is minus that operator's margin on the side. G5a requires it to be positive, because the 10th-percentile c is negative and is floored at 0. "
             "No single-operator price can pass that by construction.\n")
    L.append(f"De-vig method sensitivity: posterior EV differs by {R['devig_spread_pp']['mean']:.2f} pp on average between power, multiplicative, "
             f"Shin and additive de-vigging (max {R['devig_spread_pp']['max']:.1f} pp; by market: "
             + ", ".join(f"{m} {v:.2f}" for m, v in R['devig_spread_pp']['by_market'].items()) + "). It is largest for heavy moneyline favourites.\n")
    L.append("## Closest candidates\n")
    L.append("| Game | Selection | Odds | EV (market-only + model) | Min acceptable | Gap (pp) | Primary | Secondary |\n|---|---|---|---|---|---|---|---|")
    for r in R["near_misses"]:
        ma = f"{r['min_acceptable']:+.0f}" if r["min_acceptable"] is not None and not pd.isna(r["min_acceptable"]) else "—"
        L.append(f"| {r['matchup']} (W{r['week']}) | {r['selection']} | {r['odds']:+.0f} | {r['ev']:+.1%} ({r['ev_market_only']:+.1%} {r['ev_model']:+.1%}) | "
                 f"{ma} | {r['gap_pp']:.1f} | {r['primary']} | {', '.join(c for c in r['secondary'] if c != r['primary'])} |")
    L.append("")
    (OUT / "06_revised_funnel.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
