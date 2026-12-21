"""Hardware-free tests for tracker + do-not-fire policy. Run: python3 tests/test_logic.py"""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from policy import Policy, Presence, pick_primary, point_in_polygon  # noqa: E402
from tracker import Detection, Tracker  # noqa: E402

CFG = {
    "human_water": False, "suppress_animals_near_person": True,
    "family_hours": ["06:00", "23:30"], "beacon_grace_secs": 120,
    "own_dog_beacons": [{"name": "dog", "address": "aa:bb:cc:dd:ee:ff"}], "family_beacons": [],
    "no_fire_zones": [{"name": "fence", "polygon": [[0, 0], [0.15, 0], [0.15, 1], [0, 1]]}],
}
NIGHT = datetime(2026, 7, 1, 2, 0)   # 02:00, outside family hours


def run(tr, frames, start=0.0, dt=1 / 30):
    t = start
    for dets in frames:
        tracks = tr.update(dets, t)
        t += dt
    return tracks, t


def box(cx, cy, w=0.1, h=0.2):
    return (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)


def test_confirmation_needs_n_of_m():
    tr = Tracker(confirm_n=8, confirm_m=10)
    tracks, _ = run(tr, [[Detection("animal", "cat", box(0.5, 0.5), 0.8)]] * 7)
    assert not tracks[0].confirmed
    tracks, _ = run(tr, [[Detection("animal", "cat", box(0.5, 0.5), 0.8)]] * 1)
    assert tracks[0].confirmed


def test_single_flicker_never_confirms():
    tr = Tracker(confirm_n=8, confirm_m=10)
    frames = [[Detection("person", "person", box(0.5, 0.5), 0.6)] if i % 3 == 0 else [] for i in range(30)]
    tracks, _ = run(tr, frames)
    assert all(not t.confirmed for t in tracks)


def test_velocity_and_identity_kept_while_moving():
    tr = Tracker()
    frames = [[Detection("animal", "cat", box(0.3 + 0.006 * i, 0.5), 0.8)] for i in range(30)]
    tracks, _ = run(tr, frames)
    assert len(tracks) == 1
    vx, vy = tracks[0].velocity()
    assert 0.15 < vx < 0.2 and abs(vy) < 0.01, (vx, vy)   # 0.006 * 30 fps = 0.18 frame-widths/s


def test_stationary_ornament_filtered():
    tr = Tracker(stationary_secs=20)
    tracks, _ = run(tr, [[Detection("animal", "teddy bear", box(0.6, 0.6), 0.7)]] * (30 * 21))
    assert tracks[0].stationary


def _confirmed(cat, raw, cx, cy=0.5):
    tr = Tracker()
    tracks, _ = run(tr, [[Detection(cat, raw, box(cx, cy), 0.9)]] * 10)
    return tracks[0]


def test_people_warning_only_in_v01():
    t = _confirmed("person", "person", 0.5)
    ok, why = Policy(CFG).evaluate([t], Presence(family_home=False), clock=NIGHT)[t.id]
    assert not ok and "human_warning_only" in why


def test_raccoon_eligible_at_night_when_clear():
    t = _confirmed("animal", "cat", 0.5)
    ok, why = Policy(CFG).evaluate([t], Presence(family_home=False), clock=NIGHT)[t.id]
    assert ok, why


def test_animal_suppressed_when_person_in_frame():
    a, p = _confirmed("animal", "cat", 0.5), _confirmed("person", "person", 0.8)
    p.id = a.id + 100
    v = Policy(CFG).evaluate([a, p], Presence(family_home=False), clock=NIGHT)
    assert "person_in_frame" in v[a.id][1]


def test_own_dog_beacon_blocks_dogs():
    t = _confirmed("dog", "dog", 0.5)
    pres = Presence(family_home=False)
    pres.seen("AA:BB:CC:DD:EE:FF", t=1000.0)
    ok, why = Policy(CFG).evaluate([t], pres, now=1060.0, clock=NIGHT)[t.id]
    assert not ok and "own_dog_out" in why
    ok, _ = Policy(CFG).evaluate([t], pres, now=1300.0, clock=NIGHT)[t.id]   # beacon gone > 120 s
    assert ok


def test_no_fire_zone():
    t = _confirmed("animal", "cat", 0.05)
    ok, why = Policy(CFG).evaluate([t], Presence(family_home=False), clock=NIGHT)[t.id]
    assert not ok and "zone:fence" in why


def test_guest_mode_blocks_everything():
    t = _confirmed("animal", "cat", 0.5)
    ok, why = Policy(CFG).evaluate([t], Presence(family_home=False, guest_mode=True), clock=NIGHT)[t.id]
    assert not ok and "guest_mode" in why


def test_family_hours_wrap_and_presence_default_safe():
    assert Presence().family_home is True        # unknown = assume home
    t = _confirmed("person", "person", 0.5)
    cfg = dict(CFG, human_water=True, family_hours=["22:00", "02:30"])
    ok, why = Policy(cfg).evaluate([t], Presence(), clock=NIGHT)[t.id]
    assert not ok and "family_hours" in why


def test_primary_prefers_eligible_then_closest():
    small, big = _confirmed("animal", "cat", 0.4), _confirmed("animal", "cat", 0.7)
    big.id = small.id + 1
    big.bbox = box(0.7, 0.5, 0.3, 0.4)
    v = Policy(CFG).evaluate([small, big], Presence(family_home=False), clock=NIGHT)
    assert pick_primary([small, big], v).id == big.id


def test_point_in_polygon():
    sq = [[0, 0], [1, 0], [1, 1], [0, 1]]
    assert point_in_polygon(0.5, 0.5, sq) and not point_in_polygon(1.5, 0.5, sq)


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for f in fns:
        f()
        print("PASS", f.__name__)
    print(f"{len(fns)} passed")
