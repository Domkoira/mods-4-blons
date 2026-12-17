"""Weekly research report (v1.2).  Read-only: reads the prediction ledger, the line history and the
frozen pre-registration evaluator, and writes reports/research/<season>-W<week>_research.{md,json}.

It answers one question each week: is there evidence that EDGE carries information beyond the market?
It never counts recommendations as success, and every estimate carries its n and an interval.

    python -m edge.weekly                 # latest scan's week
    python -m edge.weekly --week 15
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import data, ledger, lines, prereg

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "reports" / "research"
MIN_N_ESTIMATE = 30          # below this, scores are listed but not summarised as estimates


def _scans(recs):
    out, cur = [], None
    for r in recs:
        t = r.get("record_type")
        if t == "scan_meta":
            cur = dict(meta=r, cands=[], model_outputs=[])
            out.append(cur)
        elif t == "prediction" and cur is not None:
            cur["cands"].append(r)
        elif t == "model_output" and cur is not None:
            cur["model_outputs"].append(r)
    return out


def _mean_ci(x, z=1.96):
    x = np.asarray(x, dtype=float)
    x = x[~np.isnan(x)]
    if len(x) < 2:
        return dict(n=int(len(x)), mean=float(x.mean()) if len(x) else None, lo95=None, hi95=None)
    se = x.std(ddof=1) / np.sqrt(len(x))
    return dict(n=int(len(x)), mean=float(x.mean()), lo95=float(x.mean() - z * se), hi95=float(x.mean() + z * se))


def coverage_section(scan: dict, season: int) -> dict:
    m = scan["meta"]
    av = pd.DataFrame(m.get("availability") or [])
    out = dict(run_utc=m["run_utc"], model_version=m["model_version"], current_week=m.get("current_week"),
               last_pbp_week=m.get("last_pbp_week"), data_fingerprint=m.get("data_fingerprint"),
               score_mismatch=m.get("score_mismatch"), dropped_invalid_quotes=m.get("dropped_invalid_quotes"),
               sources=m.get("source_status", []), quote_sources=m.get("quote_sources"))
    if len(av):
        out["availability_by_market"] = {mk: d.status.value_counts().to_dict() for mk, d in av.groupby("market")}
        out["games_with_2plus_independent_groups"] = int(av[av.market == "spread"].independent_groups.apply(len).ge(2).sum())
        out["games_priced"] = int(av[av.market == "spread"].game_id.nunique())
        out["operators_seen"] = sorted({o for ops in av.operators for o in ops})
        out["independent_groups_seen"] = sorted({g for gs in av.independent_groups for g in gs})
    # closing-price capture from our own line history
    try:
        hist = lines.load(season)
    except FileNotFoundError:
        hist = pd.DataFrame()
    mo = pd.DataFrame(scan["model_outputs"])
    if len(hist) and len(mo):
        h = hist.assign(t=pd.to_datetime(hist.fetched_utc, utc=True))
        kick = mo.drop_duplicates("game_id").set_index("game_id").kickoff_utc.map(lambda s: pd.Timestamp(s))
        now = pd.Timestamp.now(tz="UTC")
        started = kick[kick < now]
        cap = {}
        for gid, k in started.items():
            last = h[(h.game_id == gid) & (h.t < k)].t.max()
            cap[gid] = None if pd.isna(last) else float((k - last).total_seconds() / 60)
        out["closing_capture"] = dict(games_kicked_off=len(started),
                                      with_quote_within_60min=sum(1 for v in cap.values() if v is not None and v <= 60),
                                      minutes_before_kickoff=cap)
        out["line_history_snapshots"] = int(h.fetched_utc.nunique())
    return out


def funnel_section(scan: dict) -> dict:
    c = pd.DataFrame(scan["cands"])
    if c.empty:
        return dict(n=0)
    prim = pd.Series([r["category"] if r else None for r in c.primary_reason]).value_counts().to_dict()
    codes = pd.Series([r["code"] if r else None for r in c.primary_reason]).value_counts().to_dict()
    # candidates with at least one reason of each category (a candidate counts once per category)
    anyc = pd.Series([cat for p, rs in zip(c.primary_reason, c.secondary_reasons)
                      for cat in {x["category"] for x in ([p] if p else []) + list(rs)}]).value_counts().to_dict()
    near = c[c.status != "RECOMMENDED"].sort_values("ev_conservative", ascending=False).head(5)
    return dict(n=int(len(c)), status=c.status.value_counts().to_dict(), primary_category=prim, primary_code=codes,
                any_category=anyc, n_recommended=int((c.status == "RECOMMENDED").sum()),
                n_watchlist=int((c.status == "WATCHLIST").sum()),
                ev_market_only=_mean_ci(c.ev_market_only), ev_model_component=_mean_ci(c.ev_model_component),
                closest=[dict(game=r.matchup, market=r.market, side=r.side, odds=r.odds, ev_posterior=r.ev_posterior,
                              ev_conservative=r.ev_conservative, primary=r.primary_reason["code"] if r.primary_reason else None)
                         for r in near.itertuples()])


def model_scores_section(recs, games) -> dict:
    """Prospective probability scores of the RAW model (eligible model_output records) against outcomes,
    next to the closing market's own price."""
    from .model import build_dists
    from .posterior import _cover_nopush
    from . import market as mk
    f, excl = prereg.prospective_frame(recs, games)
    g = games.set_index("game_id")
    f = f[f.result.notna() & f.L.notna()]
    out = dict(eligible_exclusions=excl, n_graded=int(len(f)))
    if f.empty:
        return out
    mdist, _ = build_dists(games)
    mo = {r["game_id"]: r for r in recs if r.get("record_type") == "model_output"}
    rows = []
    for r in f.itertuples():
        if r.result == r.L:
            continue
        sig = mo[r.game_id].get("sigma_margin") or 13.0
        p_model = _cover_nopush(mdist, r.pred, sig, r.L)
        ho, ao = g.loc[r.game_id, ["home_spread_odds", "away_spread_odds"]]
        p_mkt = mk.devig_power(ho, ao) if pd.notna(ho) and pd.notna(ao) else np.nan
        rows.append(dict(y=int(r.result > r.L), p_model=p_model, p_market=p_mkt))
    d = pd.DataFrame(rows)
    out["n_scored"] = int(len(d))
    if len(d):
        ll = lambda p, y: -(y * np.log(np.clip(p, 1e-6, 1)) + (1 - y) * np.log(np.clip(1 - p, 1e-6, 1)))
        dm = d.dropna()
        out["brier_model_minus_market"] = _mean_ci((dm.p_model - dm.y) ** 2 - (dm.p_market - dm.y) ** 2)
        out["logloss_model_minus_market"] = _mean_ci(ll(dm.p_model, dm.y) - ll(dm.p_market, dm.y))
        out["brier_model"] = float(((d.p_model - d.y) ** 2).mean())
        out["note"] = ("negative = model better than the closing price; n below "
                       f"{MIN_N_ESTIMATE} is listed for the record, not an estimate")
    return out


def h5h6_section(recs, games) -> dict:
    f, excl = prereg.prospective_frame(recs, games)
    res = prereg.evaluate(f, "prospective")
    hold = [r for r in recs if r.get("record_type") == "holdout_result" and r.get("protocol_id") == prereg.PROTOCOL_ID]
    am = [r for r in recs if r.get("record_type") == "preregistration_amendment"]
    fr = prereg.freeze_record(recs)
    return dict(protocol_id=prereg.PROTOCOL_ID, t0=fr["logged_utc"] if fr else None, amendments=len(am),
                prospective=dict(counts=res["counts"], decisions=res["decisions"], note=res.get("note"),
                                 exclusions=excl,
                                 estimates={k: dict(est=v["est"], se=v["se"], lo90=v["q"][f"{prereg.ALPHA:.4f}"],
                                                    hi90=v["q"][f"{1 - prereg.ALPHA:.4f}"])
                                            for k, v in res.get("boot", {}).items()
                                            if k in ("theta5", "theta6", "c_all", "c_D", "c_A", "theta5_clv", "c_clv_all")}),
                holdout=None if not hold else dict(seq=hold[0]["seq"], counts=hold[0]["counts"], decisions=hold[0]["decisions"],
                                                   estimates={k: hold[0]["estimates"][k] for k in ("theta5", "theta6", "c_all", "c_D", "c_A")}),
                discovery_reference=prereg.DISCOVERY_REFERENCE)


def clv_section() -> dict:
    from . import grade
    try:
        rep = grade.evaluate()
    except Exception as e:  # noqa: BLE001
        return dict(error=str(e))
    keep = ("n_predictions", "n_graded", "recommended", "model_lean_clv", "all_candidates_shadow", "probability_scores",
            "hypotheses_prospective")
    return {k: rep.get(k) for k in keep if k in rep}


def build(week: int | None = None, season: int = 2026) -> dict:
    recs = ledger.read()
    ok, msg = ledger.verify()
    lok, lmsg = ledger.verify(lines.path_for(season))
    games = pd.read_csv(data.DATA_DIR / "games.csv")
    sc = [s for s in _scans(recs) if s["cands"] and s["cands"][0].get("season") == season]
    if week is not None:
        sc = [s for s in sc if s["meta"].get("current_week") == week]
    if not sc:
        raise SystemExit("no scan of record for that week")
    scan = sc[-1]
    week = scan["meta"].get("current_week")
    return dict(generated_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"), season=season, week=week,
                ledger=msg, ledger_ok=ok, line_history=lmsg, line_history_ok=lok,
                scans_this_week=[dict(seq=s["meta"]["seq"], run_utc=s["meta"]["run_utc"], version=s["meta"]["model_version"],
                                      n_candidates=len(s["cands"]), n_model_outputs=len(s["model_outputs"]))
                                 for s in sc if s["meta"].get("current_week") == week],
                coverage=coverage_section(scan, season), funnel=funnel_section(scan),
                model_scores=model_scores_section(recs, games), h5h6=h5h6_section(recs, games), clv=clv_section())


def _ci(e):
    if not e or e.get("mean") is None:
        return "n/a"
    if e.get("lo95") is None:
        return f"{e['mean']:+.4f} (n={e['n']})"
    return f"{e['mean']:+.4f} [{e['lo95']:+.4f}, {e['hi95']:+.4f}] (n={e['n']})"


def render(R: dict) -> str:
    L = [f"# EDGE research report — {R['season']} week {R['week']}", "",
         f"Generated {R['generated_utc']}. Ledger: {R['ledger']}. Line history: {R['line_history']}.", "",
         "Purpose: measure whether EDGE carries information beyond the closing market. Pick volume is not a success metric.", ""]
    L += ["## Scans of record this week", "", "| seq | run (UTC) | model | candidates | model outputs |", "|---|---|---|---|---|"]
    L += [f"| {s['seq']} | {s['run_utc']} | {s['version']} | {s['n_candidates']} | {s['n_model_outputs']} |" for s in R["scans_this_week"]]
    c = R["coverage"]
    L += ["", "## 1. Data coverage", "",
          f"- Play-by-play through week {c['last_pbp_week']} (scan week {c['current_week']}). Score mismatches: {c['score_mismatch'] or 'none'}.",
          f"- Data fingerprint: `{c['data_fingerprint']}`. Invalid quotes dropped: {c['dropped_invalid_quotes']}."]
    L += ["", "## 2. Independent book coverage", ""]
    for s in c["sources"]:
        L.append(f"- **{s.get('source')}**: " + ("ok, " + f"{s.get('quotes')} quotes, operators {s.get('operators')}" if s.get("ok")
                                              else f"UNAVAILABLE ({str(s.get('error', ''))[:90]})"))
    if c.get("availability_by_market"):
        L += [f"- Games priced: {c['games_priced']}. Games with ≥ 2 independent, ownership-checked groups: **{c['games_with_2plus_independent_groups']}**.",
              f"- Operators seen: {c['operators_seen']}; independent groups: {c['independent_groups_seen']}.",
              "- Market status (game × market): " + "; ".join(f"{m}: {d}" for m, d in c["availability_by_market"].items())]
    if c.get("closing_capture"):
        cc = c["closing_capture"]
        L.append(f"- Closing-price capture: {cc['with_quote_within_60min']}/{cc['games_kicked_off']} kicked-off games have our own quote ≤ 60 min before kickoff.")
    f = R["funnel"]
    L += ["", "## 3. Candidates and rejection reasons (latest scan of record)", "",
          f"- Candidates evaluated: {f['n']}; status {f.get('status')}.",
          f"- Primary rejection category: {f.get('primary_category')}.",
          f"- Primary code: {f.get('primary_code')}.",
          f"- Candidates failing for each category (primary or secondary): {f.get('any_category')}.",
          f"- Market-only EV (what the price costs): {_ci(f.get('ev_market_only'))}; model component: {_ci(f.get('ev_model_component'))}.", ""]
    L.append("**NO QUALIFIED OPPORTUNITIES IDENTIFIED.**" if f.get("n_recommended", 0) == 0 else f"Recommended: {f['n_recommended']} (see scan report).")
    m = R["model_scores"]
    L += ["", "## 4. Model calibration (prospective, raw model vs closing price)", "",
          f"- Eligible graded games: {m.get('n_graded', 0)}."]
    if m.get("n_scored"):
        L += [f"- Brier (model − closing price): {_ci(m['brier_model_minus_market'])}; log loss (model − price): {_ci(m['logloss_model_minus_market'])}. {m['note']}."]
    else:
        L += ["- No post-freeze game has been graded yet."]
    h = R["h5h6"]
    pc = h["prospective"]["counts"]
    L += ["", "## 5. H5 / H6 (pre-registered, protocol " + f"`{h['protocol_id']}`, T0 {h['t0']}, amendments {h['amendments']})", "",
          f"- **Prospective (interim — no decision):** n={pc['n']} graded games (disagree {pc['n_D']}, agree {pc['n_A']}). "
          + (h["prospective"].get("note") or "") + f" Decisions: {h['prospective']['decisions']}.",
          f"- Ineligible/pending records: {h['prospective']['exclusions']}."]
    for k, v in h["prospective"]["estimates"].items():
        L.append(f"  - {k}: {v['est']:+.3f} (se {v['se']:.3f}, 90% [{v['lo90']:+.3f}, {v['hi90']:+.3f}])")
    if h["holdout"]:
        ho = h["holdout"]
        L += [f"- **Untouched holdout 2002–2015 (run once, ledger seq {ho['seq']}):** n={ho['counts']['n']} (disagree {ho['counts']['n_D']}). Decisions: {ho['decisions']}."]
        for k, v in ho["estimates"].items():
            L.append(f"  - {k}: {v['est']:+.3f} (se {v['se']:.3f}, one-sided 95% LB {v['q'][f'{prereg.ALPHA:.4f}']:+.3f})")
    d = h["discovery_reference"]
    L += [f"- Discovery reference (in-sample, never evidence; v1 model): theta5 {d['theta5']:+.3f} (se {d['theta5_se']:.3f}), theta6 {d['theta6']:+.3f} (se {d['theta6_se']:.3f}), c_all {d['c_all']:+.3f}."]
    fx = prereg.OUT_DIR / "discovery_reference_fixed_model.json"
    if fx.exists():
        b = json.loads(fx.read_text())["boot"]
        L.append(f"- Discovery reference with the franchise-code fix (v1.2.1, in-sample): theta5 {b['theta5']['est']:+.3f} "
                 f"(se {b['theta5']['se']:.3f}), theta6 {b['theta6']['est']:+.3f} (se {b['theta6']['se']:.3f}), c_all {b['c_all']['est']:+.3f}.")
    cl = R["clv"]
    L += ["", "## 6. CLV and ROI (graded candidate records)", "",
          f"- Prediction records: {cl.get('n_predictions')}; graded: {cl.get('n_graded')}."]
    if cl.get("model_lean_clv"):
        for mk_, v in cl["model_lean_clv"].items():
            L.append(f"  - model-lean CLV, {mk_}: n={v.get('n')}, mean CLV EV {v.get('mean_clv')}, t {v.get('clv_t')}")
    else:
        L.append("- No graded candidates yet.")
    L += ["", "## 7. Uncertainty and sample size", "",
          f"- Planned look 1 (after the 2027 season) is expected to read INSUFFICIENT SAMPLE for H5 (≈111 disagreement games < {prereg.MIN_N_PER_GROUP}).",
          "- Power for an outcome-based prospective H5 test stays below 15% through look 3 even at the inflated discovery effect (protocol section 10).",
          "- Line-movement endpoints (theta5_clv, c_clv_all) are roughly 10× less noisy and are the first prospective signal worth watching. They measure whether the market moves toward EDGE, not whether EDGE beats the close.",
          "- Weekly numbers are interim. No model, gate or threshold changes in response to them (protocol section 8)."]
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--week", type=int)
    a = ap.parse_args(argv)
    R = build(a.week)
    OUT.mkdir(parents=True, exist_ok=True)
    stem = OUT / f"{R['season']}-W{R['week']:02d}_research"
    stem.with_suffix(".json").write_text(json.dumps(R, indent=1, default=str))
    md = render(R)
    stem.with_suffix(".md").write_text(md)
    print(md)
    return R


if __name__ == "__main__":
    main()
