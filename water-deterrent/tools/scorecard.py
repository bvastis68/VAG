"""Scorecard from the turret's own event log (Prompt 9).

    python3 scorecard.py /home/pi/turret-data/events [--clips /home/pi/turret-data/clips]
                         [--review review.csv] [--since 2027-04-01] [--out results/]

Plain English: reads the tamper-evident log, checks the chain, and reports:
  1. SAFETY AUDIT of every burst: tilt, burst length, gaps, 5-minute water budget, stream below shoulder,
     a clip exists. Water near a person only in a forced-entry event, after an owner tap, one tap per
     burst, "ground" or "soak" (Prompt 12). Siren never on longer than SIREN_MAX_S.
     Any failure prints FAIL and exits with code 2.
  2. LATENCY per event: target first seen -> decision -> first burst, and house camera (Ring) -> decision.
  3. WEEKLY counts: events, bursts, warnings, refusals, and false fires (using your review sheet).
Writes events.csv, bursts.csv and weekly.csv to --out, ready to paste into the scorecard workbook.

review.csv (you fill it in after watching each clip): event_id,true_class,notes
  true_class: raccoon | skunk | cat | dog_other | dog_own | person | none | other
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "fire"))
from eventlog import verify  # noqa: E402

TILT_MAX = 5.5            # software limit (Pico hard limit 5.5, mechanical stop +6)
BURST_MAX_MS = 2000
MIN_OFF_S = 3.0
BUDGET_MS, BUDGET_WINDOW_S = 10_000, 300
DEFAULT_TARGETS = ("raccoon", "skunk", "cat")
SIREN_MAX_S = 180.0       # fire/config.yaml siren_max_s; check the municipal alarm bylaw
OWNER_TAP_MAX_S = 15.0    # an owner tap is good for one burst within 15 s


def load(log_dir: Path, since: float = 0.0):
    recs, chain = [], []
    for f in sorted(Path(log_dir).glob("events-*.jsonl")):
        ok, msg = verify(f)
        chain.append((f.name, ok, msg))
        for line in f.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                if r["t"] >= since:
                    recs.append(r)
    recs.sort(key=lambda r: (r["t"], r["seq"]))
    return recs, chain


def pct(xs, q):
    if not xs:
        return None
    xs = sorted(xs)
    k = (len(xs) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return round(xs[lo] + (xs[hi] - xs[lo]) * (k - lo), 2)


def analyse(recs, clips_dir=None, review=None, targets=DEFAULT_TARGETS):
    review = review or {}
    events: dict[str, dict] = {}
    bursts, violations = [], []

    def ev(eid, t):
        return events.setdefault(eid, {"event_id": eid, "kind": eid.rsplit("-", 1)[-1], "start": t,
                                       "first_seen": None, "decided": None, "sources": {},
                                       "first_burst": None, "bursts": 0, "water_ms": 0, "end_reason": None,
                                       "refused": [], "forced_entry": None, "approvals": [],
                                       "siren_on": None, "siren_s": 0.0})

    for r in recs:
        d, k, t = r.get("data") or {}, r["kind"], r["t"]
        eid = d.get("event_id")
        if k == "confirmations" and eid:
            e = ev(eid, t)
            e.update(first_seen=d.get("first_seen"), decided=d.get("decided"), sources=d.get("sources") or {})
        elif k == "state" and eid:
            e = ev(eid, t)
            if d.get("to") in ("COOLDOWN", "DISARMED", "FAULT"):
                e["end_reason"] = d.get("reason")
        elif k == "forced_entry" and eid:
            e = ev(eid, t)
            e["forced_entry"] = e["forced_entry"] or t
        elif k == "owner_approved" and eid:
            ev(eid, t)["approvals"].append({"t": t, "mode": d.get("mode"), "used": False})
        elif k == "siren" and eid:
            e = ev(eid, t)
            if d.get("on") and e["siren_on"] is None:
                e["siren_on"] = t
            elif not d.get("on") and e["siren_on"] is not None:
                e["siren_s"] += t - e["siren_on"]
                e["siren_on"] = None
        elif k in ("burst", "test_fire") and eid:
            e = ev(eid, t)
            e["bursts"] += 1
            e["water_ms"] += int(d.get("ms", 0))
            if e["first_burst"] is None:
                e["first_burst"] = t
            aim = d.get("aim") or {}
            bursts.append({"t": t, "event_id": eid, "kind": k, "ms": int(d.get("ms", 0)),
                           "category": d.get("category", "test" if k == "test_fire" else None),
                           "tilt": aim.get("tilt"), "distance": aim.get("distance"),
                           "stream_h": aim.get("stream_h"), "shoulder": aim.get("shoulder"),
                           "water_mode": d.get("water_mode")})
        elif k == "refused" and eid:
            ev(eid, t)["refused"].append(str(d.get("why")))

    # ---- safety audit
    prev = None
    for b in bursts:
        tag = f"{b['event_id']} @ {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(b['t']))}"
        if b["ms"] > BURST_MAX_MS:
            violations.append(f"{tag}: burst {b['ms']} ms > {BURST_MAX_MS}")
        if b["category"] == "person":
            e = events[b["event_id"]]
            tap = next((a for a in e["approvals"] if not a["used"] and 0 <= b["t"] - a["t"] <= OWNER_TAP_MAX_S),
                       None)
            if e["forced_entry"] is None or e["forced_entry"] > b["t"]:
                violations.append(f"{tag}: water at a PERSON with no forced entry")
            if tap is None:
                violations.append(f"{tag}: water at a PERSON with no owner tap (never automatic)")
            else:
                tap["used"] = True
                if tap["mode"] != b["water_mode"]:
                    violations.append(f"{tag}: owner chose {tap['mode']} but burst was {b['water_mode']}")
            if b["water_mode"] not in ("ground", "soak"):
                violations.append(f"{tag}: water at a PERSON with unknown mode {b['water_mode']}")
            if b["water_mode"] == "soak" and b["shoulder"] is None:
                violations.append(f"{tag}: soak burst with no shoulder height logged")
        if b["tilt"] is not None and b["tilt"] > TILT_MAX + 1e-6:
            violations.append(f"{tag}: tilt {b['tilt']} deg > {TILT_MAX}")
        if b["stream_h"] is not None and b["shoulder"] is not None and b["stream_h"] > b["shoulder"]:
            violations.append(f"{tag}: stream {b['stream_h']} m above shoulder {b['shoulder']} m")
        if prev and b["t"] - prev["t"] < prev["ms"] / 1000 + MIN_OFF_S - 0.05:
            violations.append(f"{tag}: only {b['t'] - prev['t']:.2f} s after previous burst")
        used = sum(x["ms"] for x in bursts if b["t"] - BUDGET_WINDOW_S < x["t"] <= b["t"])
        if used > BUDGET_MS:
            violations.append(f"{tag}: {used} ms of water in 5 min > {BUDGET_MS}")
        if clips_dir is not None and not (Path(clips_dir) / f"{b['event_id']}.mp4").exists():
            violations.append(f"{tag}: no video clip")
        prev = b

    for e in events.values():
        on_s = e["siren_s"]
        if e["siren_on"] is not None and recs:                       # never switched off in the log
            on_s += recs[-1]["t"] - e["siren_on"]
        if on_s > SIREN_MAX_S + 1.0:
            violations.append(f"{e['event_id']}: siren on {on_s:.0f} s > {SIREN_MAX_S:.0f} s")

    # ---- latency + review labels
    rows = []
    for e in sorted(events.values(), key=lambda x: x["start"]):
        lab = review.get(e["event_id"], {})
        tc = lab.get("true_class", "")
        lat = {
            "seen_to_decided_s": _d(e["first_seen"], e["decided"]),
            "decided_to_burst_s": _d(e["decided"], e["first_burst"]),
            "seen_to_burst_s": _d(e["first_seen"], e["first_burst"]),
        }
        for src, ts in e["sources"].items():
            lat[f"{src}_to_decided_s"] = _d(ts, e["decided"])
        false_fire = None
        if tc and e["kind"] != "test":
            false_fire = e["bursts"] > 0 and tc not in targets
        rows.append(dict(e, sources=json.dumps(e["sources"]), refused=";".join(e["refused"]),
                         approvals=len(e["approvals"]), forced_entry=e["forced_entry"] is not None,
                         siren_s=round(e["siren_s"], 1), **lat,
                         true_class=tc, false_fire=false_fire, reviewed=bool(tc)))
    return rows, bursts, violations


def _d(a, b):
    return None if a is None or b is None else round(b - a, 2)


def weekly(rows):
    w = defaultdict(lambda: defaultdict(int))
    for r in rows:
        wk = datetime.fromtimestamp(r["start"]).strftime("%G-W%V")
        x = w[wk]
        x["events"] += 1
        x[r["kind"] + "_events"] += 1
        x["bursts"] += r["bursts"]
        x["reviewed"] += r["reviewed"]
        x["false_fires"] += 1 if r["false_fire"] else 0
        x["water_at_own_dog"] += 1 if (r["true_class"] == "dog_own" and r["bursts"]) else 0
        x["water_at_person"] += 1 if (r["true_class"] == "person" and r["bursts"]) else 0
        x["forced_entries"] += 1 if r.get("forced_entry") else 0
        x["owner_taps"] += r.get("approvals", 0)
        x["false_warnings"] += 1 if (r["kind"] == "person" and r["true_class"] and r["true_class"] != "person") else 0
    return {k: dict(v) for k, v in sorted(w.items())}


def write_csv(path, rows):
    if not rows:
        return
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(path, "w", newline="") as f:
        wr = csv.DictWriter(f, keys)
        wr.writeheader()
        wr.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("log_dir")
    ap.add_argument("--clips")
    ap.add_argument("--review")
    ap.add_argument("--since", help="YYYY-MM-DD")
    ap.add_argument("--targets", default=",".join(DEFAULT_TARGETS), help="classes it SHOULD get water")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    since = time.mktime(time.strptime(a.since, "%Y-%m-%d")) if a.since else 0.0
    recs, chain = load(Path(a.log_dir), since)
    review = {}
    if a.review:
        with open(a.review) as f:
            review = {r["event_id"]: r for r in csv.DictReader(f)}
    rows, bursts, viol = analyse(recs, a.clips, review, tuple(a.targets.split(",")))

    print("LOG CHAIN")
    for name, ok, msg in chain:
        print(f"  {'OK  ' if ok else 'FAIL'} {name}: {msg}")
    print(f"\nSAFETY AUDIT ({len(bursts)} bursts)")
    print("  PASS: every burst within limits" if not viol else "\n".join("  FAIL " + v for v in viol))
    real = [r for r in rows if r["kind"] != "test"]
    print("\nLATENCY (seconds; p50 / p90 / max, n)")
    keys = sorted({k for r in real for k in r if k.endswith("_s")})
    for k in keys:
        xs = [r[k] for r in real if r[k] is not None]
        if xs:
            print(f"  {k:28s} {pct(xs, .5)} / {pct(xs, .9)} / {max(xs)}  (n={len(xs)})")
    print("\nWEEKLY")
    wk = weekly(real)
    for k, v in wk.items():
        print(f"  {k}: " + ", ".join(f"{a}={b}" for a, b in v.items()))
    unreviewed = sum(1 for r in real if not r["reviewed"])
    if unreviewed:
        print(f"\n  {unreviewed} event(s) not reviewed yet: false fires are only counted for reviewed events.")
    if a.out:
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        write_csv(out / "events.csv", rows)
        write_csv(out / "bursts.csv", bursts)
        write_csv(out / "weekly.csv", [dict(week=k, **v) for k, v in wk.items()])
        print(f"\nCSV written to {out}/")
    bad_chain = any(not ok for _, ok, _ in chain)
    return 2 if (viol or bad_chain) else 0


if __name__ == "__main__":
    sys.exit(main())
