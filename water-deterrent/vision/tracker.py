"""Simple IoU tracker with N-of-M confirmation, stationary filter and velocity estimate.

Pure Python, no hardware needed: unit-tested in tests/test_logic.py.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from itertools import count


def iou(a, b):
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    ix0, iy0, ix1, iy1 = max(ax0, bx0), max(ay0, by0), min(ax1, bx1), min(ay1, by1)
    inter = max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)
    union = (ax1 - ax0) * (ay1 - ay0) + (bx1 - bx0) * (by1 - by0) - inter
    return inter / union if union > 0 else 0.0


@dataclass
class Detection:
    category: str          # person | dog | animal
    raw: str               # model class name, e.g. "cat"
    bbox: tuple            # (x0, y0, x1, y1) normalized
    score: float


@dataclass
class Track:
    id: int
    category: str
    raw: str
    bbox: tuple
    score: float
    first_seen: float
    last_seen: float
    misses: int = 0
    hits: deque = field(default_factory=lambda: deque(maxlen=64))       # 1/0 per frame
    centres: deque = field(default_factory=lambda: deque(maxlen=900))   # (t, cx, cy), ~30 s at 30 fps
    confirmed: bool = False
    stationary: bool = False

    @property
    def centre(self):
        x0, y0, x1, y1 = self.bbox
        return ((x0 + x1) / 2, (y0 + y1) / 2)

    def velocity(self, window=0.5):
        """Centre velocity in frame-widths per second over the last `window` seconds (least squares)."""
        if len(self.centres) < 3:
            return (0.0, 0.0)
        t_end = self.centres[-1][0]
        pts = [p for p in self.centres if p[0] >= t_end - window]
        if len(pts) < 3:
            return (0.0, 0.0)
        n = len(pts)
        mt = sum(p[0] for p in pts) / n
        mx = sum(p[1] for p in pts) / n
        my = sum(p[2] for p in pts) / n
        stt = sum((p[0] - mt) ** 2 for p in pts)
        if stt == 0:
            return (0.0, 0.0)
        vx = sum((p[0] - mt) * (p[1] - mx) for p in pts) / stt
        vy = sum((p[0] - mt) * (p[2] - my) for p in pts) / stt
        return (vx, vy)


class Tracker:
    def __init__(self, iou_match=0.3, max_misses=10, confirm_n=8, confirm_m=10,
                 stationary_secs=20.0, stationary_move=0.02):
        self.iou_match = iou_match
        self.max_misses = max_misses
        self.confirm_n = confirm_n
        self.confirm_m = confirm_m
        self.stationary_secs = stationary_secs
        self.stationary_move = stationary_move
        self.tracks: list[Track] = []
        self._ids = count(1)

    def update(self, detections: list[Detection], t: float) -> list[Track]:
        unmatched = list(range(len(detections)))
        # Greedy matching, best IoU first, same category only.
        pairs = sorted(
            ((iou(tr.bbox, d.bbox), ti, di)
             for ti, tr in enumerate(self.tracks)
             for di, d in enumerate(detections) if d.category == tr.category),
            reverse=True)
        used_t, used_d = set(), set()
        for score, ti, di in pairs:
            if score < self.iou_match or ti in used_t or di in used_d:
                continue
            used_t.add(ti)
            used_d.add(di)
            tr, d = self.tracks[ti], detections[di]
            tr.bbox, tr.score, tr.raw, tr.last_seen, tr.misses = d.bbox, d.score, d.raw, t, 0
            tr.hits.append(1)
            tr.centres.append((t, *tr.centre))
        unmatched = [i for i in unmatched if i not in used_d]

        for ti, tr in enumerate(self.tracks):
            if ti not in used_t:
                tr.misses += 1
                tr.hits.append(0)
        self.tracks = [tr for tr in self.tracks if tr.misses <= self.max_misses]

        for di in unmatched:
            d = detections[di]
            tr = Track(next(self._ids), d.category, d.raw, d.bbox, d.score, t, t)
            tr.hits.append(1)
            tr.centres.append((t, *tr.centre))
            self.tracks.append(tr)

        for tr in self.tracks:
            recent = list(tr.hits)[-self.confirm_m:]
            if sum(recent) >= self.confirm_n:
                tr.confirmed = True          # stays confirmed until the track dies
            tr.stationary = self._is_stationary(tr, t)
        return self.tracks

    def _is_stationary(self, tr: Track, t: float) -> bool:
        if t - tr.first_seen < self.stationary_secs:
            return False
        pts = [p for p in tr.centres if p[0] >= t - self.stationary_secs]
        if not pts:
            return False
        xs, ys = [p[1] for p in pts], [p[2] for p in pts]
        return (max(xs) - min(xs)) < self.stationary_move and (max(ys) - min(ys)) < self.stationary_move
