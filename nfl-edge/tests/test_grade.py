"""End-to-end grading on real completed games: settlement, P&L, CLV, voiding, append-only."""
import pandas as pd
import pytest

from edge import grade, ledger, lines, settlement
from edge import data as edata
from tests.conftest import requires_data, data_dir


@requires_data
def test_grade_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr(edata, "DATA_DIR", data_dir())
    monkeypatch.setattr(ledger, "LEDGER", tmp_path / "ledger.jsonl")
    monkeypatch.setattr(lines, "LINES_DIR", tmp_path / "lines")
    g = edata.load_games(refresh=False)
    done = g[(g.season == 2025) & g.result.notna() & g.spread_line.notna()].head(4)
    recs = []
    for r in done.itertuples():
        kick = (pd.Timestamp(f"{r.gameday:%Y-%m-%d} {r.gametime}").tz_localize("America/New_York").tz_convert("UTC")).isoformat()
        base = dict(record_type="prediction", game_id=r.game_id, season=2025, kickoff_utc=kick, status="REJECTED",
                    logged_utc="2025-01-01T00:00:00+00:00")
        recs += [dict(base, market="spread", side="home", line=float(r.spread_line), odds=-110.0),
                 dict(base, market="total", side="under", line=float(r.total_line), odds=-105.0),
                 dict(base, market="moneyline", side="away", line=None, odds=float(r.away_moneyline))]
    # one prediction whose logged kickoff is 3 days before the game was actually played -> void
    r0 = done.iloc[0]
    early = (pd.Timestamp(f"{r0.gameday:%Y-%m-%d} {r0.gametime}").tz_localize("America/New_York").tz_convert("UTC")
             - pd.Timedelta(days=3)).isoformat()
    recs.append(dict(recs[0], kickoff_utc=early))
    ledger.append(recs)
    n = grade.grade(refresh=False)
    assert n == len(recs)
    assert ledger.verify()[0]
    allr = ledger.read()
    preds = [x for x in allr if x["record_type"] == "prediction"]
    res = {x["ref_hash"]: x for x in allr if x["record_type"] == "result"}
    assert len(res) == len(preds)
    for p in preds[:-1]:
        gg = done.set_index("game_id").loc[p["game_id"]]
        out = res[p["hash"]]
        assert out["outcome"] == settlement.settle_record(p, gg.home_score, gg.away_score)
        assert out["pnl_units"] == pytest.approx(settlement.pnl(out["outcome"], p["odds"]))
        assert "clv_ev" in out and out["settlement_rules"] == settlement.DEFAULT_RULES.version
        if p["market"] == "moneyline":
            assert out["closing_push"] > 0      # ties are refunded in CLV too
    assert res[preds[-1]["hash"]]["outcome"] == "void" and res[preds[-1]["hash"]]["pnl_units"] == 0
    # grading again appends nothing: predictions are graded exactly once
    assert grade.grade(refresh=False) == 0
