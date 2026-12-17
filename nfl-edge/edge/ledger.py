"""Append-only, hash-chained prediction ledger.

Every evaluated candidate (recommended, watchlist AND rejected) is written
before kickoff.  Records are never edited: results, closing lines and
corrections are appended as new records that reference the original by hash.
Each record carries sha256(prev_hash + canonical_json(record)), so any edit to a
historical line breaks the chain and `verify()` fails.  Committing and pushing
the ledger to git before kickoff gives an external timestamp on top of that.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

LEDGER = Path(__file__).resolve().parent.parent / "ledger" / "ledger.jsonl"
GENESIS = "0" * 64


def _canon(rec: dict) -> str:
    return json.dumps({k: v for k, v in rec.items() if k != "hash"}, sort_keys=True, separators=(",", ":"), default=str)


def read(path: Path | None = None) -> list[dict]:
    path = path or LEDGER
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()]


def verify(path: Path | None = None) -> tuple[bool, str]:
    path = path or LEDGER
    prev = GENESIS
    recs = read(path)
    for i, rec in enumerate(recs):
        if rec.get("seq") != i:
            return False, f"sequence break at line {i}"
        if rec.get("prev_hash") != prev:
            return False, f"prev_hash mismatch at seq {i}"
        h = hashlib.sha256((prev + _canon(rec)).encode()).hexdigest()
        if h != rec.get("hash"):
            return False, f"hash mismatch at seq {i} (record was modified)"
        prev = h
    return True, f"ok ({len(recs)} records, chain intact)"


def append(records: list[dict], path: Path | None = None) -> list[dict]:
    path = path or LEDGER
    ok, msg = verify(path)
    if not ok:
        raise RuntimeError(f"refusing to append to a corrupted ledger: {msg}")
    existing = read(path)
    prev = existing[-1]["hash"] if existing else GENESIS
    seq = len(existing)
    out = []
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        for r in records:
            rec = dict(r)
            rec.setdefault("logged_utc", datetime.now(timezone.utc).isoformat(timespec="seconds"))
            rec["seq"] = seq
            rec["prev_hash"] = prev
            rec["hash"] = hashlib.sha256((prev + _canon(rec)).encode()).hexdigest()
            f.write(json.dumps(rec, sort_keys=True, default=str) + "\n")
            out.append(rec)
            prev, seq = rec["hash"], seq + 1
    return out


def open_predictions(path: Path | None = None) -> list[dict]:
    """Prediction records that do not yet have a result record."""
    path = path or LEDGER
    recs = read(path)
    graded = {r["ref_hash"] for r in recs if r.get("record_type") == "result"}
    return [r for r in recs if r.get("record_type") == "prediction" and r["hash"] not in graded]
