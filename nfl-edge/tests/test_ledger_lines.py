"""Append-only hash-chained ledger and line-history store."""
import json

import pandas as pd
import pytest

from edge import ledger, lines
from tests.conftest import two_way, ROOT


def test_append_and_verify(tmp_path):
    p = tmp_path / "l.jsonl"
    out = ledger.append([dict(record_type="prediction", x=1), dict(record_type="prediction", x=2)], path=p)
    assert [r["seq"] for r in out] == [0, 1]
    assert out[1]["prev_hash"] == out[0]["hash"]
    assert ledger.verify(p)[0]
    ledger.append([dict(record_type="result", ref_hash=out[0]["hash"])], path=p)
    ok, msg = ledger.verify(p)
    assert ok and "3 records" in msg


def test_tamper_detected_and_append_refused(tmp_path):
    p = tmp_path / "l.jsonl"
    ledger.append([dict(record_type="prediction", ev=-0.02), dict(record_type="prediction", ev=0.01)], path=p)
    lines_ = p.read_text().splitlines()
    rec = json.loads(lines_[0])
    rec["ev"] = 0.05                          # "improve" a historical prediction
    lines_[0] = json.dumps(rec, sort_keys=True)
    p.write_text("\n".join(lines_) + "\n")
    ok, msg = ledger.verify(p)
    assert not ok and "hash mismatch at seq 0" in msg
    with pytest.raises(RuntimeError):
        ledger.append([dict(record_type="prediction")], path=p)


def test_deleted_record_detected(tmp_path):
    p = tmp_path / "l.jsonl"
    ledger.append([dict(i=i) for i in range(4)], path=p)
    lines_ = p.read_text().splitlines()
    p.write_text("\n".join(lines_[:1] + lines_[2:]) + "\n")
    ok, msg = ledger.verify(p)
    assert not ok and "sequence break" in msg


def test_open_predictions(tmp_path):
    p = tmp_path / "l.jsonl"
    a, b = ledger.append([dict(record_type="prediction", k="a"), dict(record_type="prediction", k="b")], path=p)
    ledger.append([dict(record_type="result", ref_hash=a["hash"])], path=p)
    assert [r["k"] for r in ledger.open_predictions(p)] == ["b"]


def test_committed_ledger_chain_intact():
    p = ROOT / "ledger" / "ledger.jsonl"
    if not p.exists():
        pytest.skip("no ledger")
    ok, msg = ledger.verify(p)
    assert ok, msg


def test_lines_record_load_movement_closing(tmp_path):
    p = tmp_path / "lines.jsonl"
    q1 = pd.DataFrame(two_way("draftkings", "spread", 3.0, -110, -110, fetched="2026-12-17T18:00:00+00:00", open_line=2.5))
    q2 = pd.DataFrame(two_way("draftkings", "spread", 3.5, -105, -115, fetched="2026-12-17T21:00:00+00:00", open_line=2.5))
    q3 = pd.DataFrame(two_way("draftkings", "spread", 4.0, -110, -110, fetched="2026-12-18T02:00:00+00:00", open_line=2.5))
    q1.loc[0, "book_updated_utc"] = float("nan")
    assert lines.record(q1, 2026, path=p) == 2
    lines.record(q2, 2026, path=p)
    lines.record(q3, 2026, path=p)
    assert ledger.verify(p)[0]
    h = lines.load(2026, path=p)
    assert len(h) == 6 and (h.record_type == "quote").all()
    assert h.book_updated_utc.iloc[0] is None           # NaN stored as null, never invented
    mv = lines.movement(h, "2026_15_NE_KC", "spread", "home")
    assert mv.loc["draftkings", "first_line"] == 3.0 and mv.loc["draftkings", "latest_line"] == 4.0
    assert mv.loc["draftkings", "n_snapshots"] == 3
    close = lines.closing(h, "2026_15_NE_KC", "2026-12-18T01:15:00Z")
    assert set(close.line) == {3.5}                     # the 02:00 quote is after kickoff


def test_lines_record_empty():
    assert lines.record(pd.DataFrame(), 2026) == 0
