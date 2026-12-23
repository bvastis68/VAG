"""Accuracy test: run the detector over recorded clips and score it against hand labels.

labels.csv columns:  clip,present,distance_m,lighting,notes
  clip      = file name in the clips folder (mp4)
  present   = what is really in the clip, ';'-separated categories: person;dog;animal;own_dog;none
  distance_m, lighting (day/night), notes = free text for slicing results

Run on the Pi:  python3 eval_clips.py --config config.yaml --clips ~/turret-data/clips --labels labels.csv
Output: per-clip results CSV + a summary table (recall per category, false positives on 'none' clips).
"""
from __future__ import annotations

import argparse
import csv
from collections import defaultdict

import cv2
import yaml

from detector import load_labels, parse_nms, to_model_input
from main import categorize
from tracker import Tracker


def run_clip(hailo, path, cfg, labels, mw, mh, night):
    cap = cv2.VideoCapture(path)
    trk = Tracker(**cfg["tracker"])
    frames, hit_frames, confirmed = 0, defaultdict(int), set()
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    while True:
        ok, bgr = cap.read()
        if not ok:
            break
        frames += 1
        rgb = cv2.cvtColor(cv2.resize(bgr, (mw, mh)), cv2.COLOR_BGR2RGB)
        raw = parse_nms(hailo.run(to_model_input(rgb, night)), labels, cfg["model"]["score_threshold"])
        dets = categorize(raw, cfg["categories"])
        for c in {d.category for d in dets}:
            hit_frames[c] += 1
        for t in trk.update(dets, frames / fps):
            if t.confirmed and not t.stationary:
                confirmed.add(t.category)
    cap.release()
    return frames, hit_frames, confirmed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--clips", required=True)
    ap.add_argument("--labels", required=True)
    ap.add_argument("--out", default="eval_results.csv")
    args = ap.parse_args()
    cfg = yaml.safe_load(open(args.config))
    labels = load_labels(cfg["model"]["labels"])

    from picamera2.devices import Hailo
    rows, stats = [], defaultdict(lambda: [0, 0])     # category -> [clips with it, clips detected]
    fp_clips, none_clips = 0, 0
    with Hailo(cfg["model"]["hef"]) as hailo:
        mh, mw, _ = hailo.get_input_shape()
        for r in csv.DictReader(open(args.labels)):
            truth = {x.strip() for x in r["present"].split(";") if x.strip()}
            # Own dog is detected as 'dog'; the do-not-fire part is tested separately with the beacon.
            truth_cats = {"dog" if x == "own_dog" else x for x in truth} - {"none"}
            night = r.get("lighting", "day").strip().lower() == "night"
            frames, hits, conf = run_clip(hailo, f"{args.clips}/{r['clip']}", cfg, labels, mw, mh, night)
            for c in truth_cats:
                stats[(c, r.get("lighting", "day"))][0] += 1
                stats[(c, r.get("lighting", "day"))][1] += int(c in conf)
            if not truth_cats:
                none_clips += 1
                fp_clips += int(bool(conf))
            rows.append({**r, "frames": frames, "confirmed": ";".join(sorted(conf)),
                         **{f"hit_frac_{c}": round(hits[c] / max(frames, 1), 3) for c in ("person", "dog", "animal")},
                         "false_extra": ";".join(sorted(conf - truth_cats))})

    with open(args.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    print(f"\n{'category':10} {'light':6} {'clips':>5} {'found':>5} {'recall':>7}")
    for (c, light), (n, k) in sorted(stats.items()):
        print(f"{c:10} {light:6} {n:5d} {k:5d} {k / n:7.0%}")
    if none_clips:
        print(f"\nEmpty-scene clips with a false confirmed target: {fp_clips}/{none_clips}")
    print(f"\nPer-clip detail: {args.out}")


if __name__ == "__main__":
    main()
