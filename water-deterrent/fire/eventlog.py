"""Append-only event log with a hash chain, so later edits or deletions are detectable.

One JSON object per line in <dir>/events-YYYY-MM.jsonl. Each record carries the SHA-256 of the previous
record, so changing or removing any line breaks every hash after it. `python3 eventlog.py verify <file>`
checks a file. This is evidence quality, not proof: also copy logs and clips off the device daily (Prompt 7).
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


def _digest(rec: dict) -> str:
    body = json.dumps({k: v for k, v in rec.items() if k != "hash"}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode()).hexdigest()


class EventLog:
    def __init__(self, directory, device="turret-1"):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.device = device
        self.prev = None
        self.seq = 0

    def _file(self, now):
        return self.dir / time.strftime("events-%Y-%m.jsonl", time.localtime(now))

    def _load_tail(self, path):
        self.prev, self.seq = "0" * 64, 0
        if path.exists():
            last = None
            with open(path, "rb") as f:
                for line in f:
                    if line.strip():
                        last = line
            if last:
                rec = json.loads(last)
                self.prev, self.seq = rec["hash"], rec["seq"]

    def write(self, kind: str, data: dict, now: float | None = None) -> dict:
        now = now or time.time()
        path = self._file(now)
        if self.prev is None or getattr(self, "_path", None) != path:
            self._load_tail(path)
            self._path = path
        self.seq += 1
        rec = {"seq": self.seq, "t": round(now, 3),
               "utc": datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="milliseconds"),
               "device": self.device, "kind": kind, "data": data, "prev": self.prev}
        rec["hash"] = _digest(rec)
        with open(path, "a") as f:
            f.write(json.dumps(rec, separators=(",", ":"), default=str) + "\n")
            f.flush()
            os.fsync(f.fileno())
        self.prev = rec["hash"]
        return rec


def verify(path) -> tuple[bool, str]:
    prev = "0" * 64
    with open(path) as f:
        for n, line in enumerate(f, 1):
            if not line.strip():
                continue
            rec = json.loads(line)
            if rec["prev"] != prev:
                return False, f"line {n}: chain broken (a line before it was changed or removed)"
            if _digest(rec) != rec["hash"]:
                return False, f"line {n}: contents changed"
            prev = rec["hash"]
    return True, "chain intact"


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "verify":
        ok, msg = verify(sys.argv[2])
        print(msg)
        sys.exit(0 if ok else 1)
    print("usage: python3 eventlog.py verify events-YYYY-MM.jsonl")
