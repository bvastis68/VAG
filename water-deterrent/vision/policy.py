"""Do-not-fire policy. Recognition can only SUPPRESS water, never enable it.

Pure Python, no hardware needed: unit-tested in tests/test_logic.py.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime


def point_in_polygon(x, y, poly):
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            xin = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < xin:
                inside = not inside
    return inside


@dataclass
class Presence:
    """Shared state fed by MQTT (Home Assistant) and the BLE scanner thread."""
    family_home: bool = True        # fail safe: assume home until HA says otherwise
    family_in_yard: bool = False
    guest_mode: bool = False
    beacons_last_seen: dict = field(default_factory=dict)   # address -> epoch seconds
    lock: threading.Lock = field(default_factory=threading.Lock)

    def seen(self, address, t=None):
        with self.lock:
            self.beacons_last_seen[address.upper()] = t or time.time()

    def last_seen(self, address):
        with self.lock:
            return self.beacons_last_seen.get(address.upper(), 0.0)


def _in_hours(now: datetime, start: str, end: str) -> bool:
    s = datetime.strptime(start, "%H:%M").time()
    e = datetime.strptime(end, "%H:%M").time()
    n = now.time()
    return s <= n <= e if s <= e else (n >= s or n <= e)


class Policy:
    def __init__(self, cfg: dict):
        self.cfg = cfg

    def evaluate(self, tracks, presence: Presence, now: float | None = None, clock: datetime | None = None):
        """Return {track_id: (eligible: bool, reasons: list[str])}."""
        now = now or time.time()
        clock = clock or datetime.now()
        c = self.cfg
        person_present = any(t.category == "person" and t.confirmed for t in tracks)
        own_dog_out = any(now - presence.last_seen(b["address"]) <= c.get("beacon_grace_secs", 120)
                          for b in c.get("own_dog_beacons", []))
        family_tag_near = any(now - presence.last_seen(b["address"]) <= c.get("beacon_grace_secs", 120)
                              for b in c.get("family_beacons", []))
        out = {}
        for t in tracks:
            reasons = []
            if not t.confirmed:
                reasons.append("unconfirmed")
            if t.stationary:
                reasons.append("stationary")
            if presence.guest_mode:
                reasons.append("guest_mode")
            cx, cy = t.centre
            for z in c.get("no_fire_zones", []):
                if point_in_polygon(cx, cy, z["polygon"]):
                    reasons.append(f"zone:{z['name']}")
            if t.category == "person":
                if not c.get("human_water", False):
                    reasons.append("human_warning_only")
                if presence.family_in_yard or family_tag_near:
                    reasons.append("family_in_yard")
                if presence.family_home and _in_hours(clock, *c.get("family_hours", ["00:00", "23:59"])):
                    reasons.append("family_hours")
            else:
                if c.get("suppress_animals_near_person", True) and person_present:
                    reasons.append("person_in_frame")
                if t.category == "dog" and own_dog_out:
                    reasons.append("own_dog_out")
            out[t.id] = (len(reasons) == 0, reasons)
        return out


PRIORITY = {"person": 0, "dog": 1, "animal": 1}


def pick_primary(tracks, verdicts):
    """Primary target = eligible, highest priority, then largest box (closest)."""
    cands = [t for t in tracks if verdicts.get(t.id, (False, []))[0]]
    if not cands:
        # No eligible target: still report the best confirmed one so WARNING can run on people.
        cands = [t for t in tracks if t.confirmed and not t.stationary]
    if not cands:
        return None

    def area(t):
        x0, y0, x1, y1 = t.bbox
        return (x1 - x0) * (y1 - y0)
    return sorted(cands, key=lambda t: (PRIORITY.get(t.category, 9), -area(t)))[0]
