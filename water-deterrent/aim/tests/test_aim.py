"""Hardware-free tests: geometry, ballistics, shoulder clamp, and a simulated turret tracking a moving target.

Run: python3 tests/test_aim.py
"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from controller import AimConfig, Aimer  # noqa: E402
from geometry import Ballistics, Camera, ground_distance, object_height  # noqa: E402

BALL = Ballistics()   # 3/16" at ~24 m/s from 0.6 m, built once (takes a second)
CAM = Camera()


def test_ground_distance_roundtrip():
    for d in (3.0, 6.0, 10.0):
        elev = -math.degrees(math.atan(CAM.height_m / d))
        v = CAM.cv - CAM.fy * math.tan(math.radians(elev - 2.0))   # turret tilted +2 deg
        assert abs(ground_distance(CAM, 2.0, v) - d) < 1e-6


def test_object_height_roundtrip():
    d, H = 6.0, 1.75
    elev_top = math.degrees(math.atan((H - CAM.height_m) / d))
    v_top = CAM.cv - CAM.fy * math.tan(math.radians(elev_top))
    assert abs(object_height(CAM, 0.0, v_top, d) - H) < 1e-6


def test_ballistics_matches_prompt2_table():
    # Prompt 2 Part C: 0.6 m mount, +6 deg -> lands ~12.8 m, peak ~0.88 m
    land = next(x / 10 for x in range(1, 200) if math.isnan(BALL.height_at(6.0, x / 10)))
    assert 12.3 < land < 13.3, land
    assert abs(BALL.peak_until(6.0, 12.0) - 0.88) < 0.03


def test_solve_angle_hits_target_height():
    for d, y in ((3, 0.3), (6, 0.4), (10, 0.3)):
        a = BALL.solve_angle(d, y, -12, 5.5)
        assert a is not None and abs(BALL.height_at(a, d) - y) < 0.01


def test_out_of_reach_returns_none():
    assert BALL.solve_angle(16.0, 0.5, -12, 5.5) is None


def test_max_angle_below_ceiling():
    a = BALL.max_angle_below(8.0, 0.75, -12, 5.5)
    assert a is not None and BALL.peak_until(a, 8.0) <= 0.75 + 1e-3


# ---------- simulated turret ----------
def simulate(cat="animal", d=6.0, H=0.35, w_deg_s=0.0, b0=10.0, seconds=6.0, cfg=None, ground=None):
    cfg = cfg or AimConfig(track_people=True)
    aim = Aimer(cfg, CAM, BALL)
    aim.ground_short_m = ground
    dt, fps_dt = 0.02, 1 / 30
    t, next_frame, frame_queue = 0.0, 0.0, []
    log = []
    while t < seconds:
        pan_cmd, tilt_cmd = aim.step(t, dt)
        if t >= next_frame:                         # camera captures now, message arrives later
            pan_act, tilt_act = aim.pointing_at(t)
            bearing = b0 + w_deg_s * t
            cx = CAM.cu + CAM.fx * math.tan(math.radians(bearing - pan_act))
            elev_feet = -math.degrees(math.atan(CAM.height_m / d))
            elev_top = math.degrees(math.atan((H - CAM.height_m) / d))
            vb = CAM.cv - CAM.fy * math.tan(math.radians(elev_feet - tilt_act))
            vt = CAM.cv - CAM.fy * math.tan(math.radians(elev_top - tilt_act))
            msg = {"t": t + cfg.camera_latency_s, "primary": 1, "targets": [{
                "id": 1, "cat": cat, "cx": cx, "cy": (vb + vt) / 2,
                "bbox": [cx - 0.03, max(vt, 0.03), cx + 0.03, min(vb, 0.97)]}]}
            frame_queue.append(msg)
            next_frame += fps_dt
        while frame_queue and frame_queue[0]["t"] <= t:
            aim.on_vision(frame_queue.pop(0))
        log.append((t, pan_cmd, b0 + w_deg_s * t, aim.state))
        t += dt
    return aim, log


def test_locks_on_static_target():
    aim, log = simulate(b0=15.0)
    t, pan, truth, s = log[-1]
    assert abs(pan - truth) < 0.5, (pan, truth)
    assert abs(s.distance - 6.0) < 0.2 and s.water_ok and s.on_target


def test_leads_moving_target():
    w = 10.0   # deg/s, about 1 m/s crossing at 6 m
    aim, log = simulate(w_deg_s=w, b0=-20.0)
    t, pan, truth, s = log[-1]
    tof = BALL.flight_time(0.0, 6.0)
    assert pan > truth, "should aim ahead of a target moving right"
    c = aim.cfg
    expected_lead = w * (c.servo_lag_s + c.valve_delay_s + tof)   # nozzle must point where target will be
    assert abs((pan - truth) - expected_lead) < 0.5, (pan - truth, expected_lead)


def test_no_lead_when_disabled():
    cfg = AimConfig(track_people=True, lead=False)
    aim, log = simulate(w_deg_s=10.0, b0=-20.0, cfg=cfg)
    t, pan, truth, s = log[-1]
    assert abs((pan - truth) - 10.0 * cfg.servo_lag_s) < 0.5     # only servo-lag compensation


def test_adult_tilt_clamped_below_shoulder():
    aim, log = simulate(cat="person", d=5.0, H=1.75)
    s = aim.state
    assert s.shoulder and abs(s.shoulder - 0.82 * 1.75) < 0.05
    assert BALL.peak_until(s.tilt_des, s.distance) <= s.shoulder - 0.15 + 1e-3
    assert "small_person" not in s.reasons


def test_child_is_small_person_no_water():
    aim, log = simulate(cat="person", d=5.0, H=1.15)
    s = aim.state
    assert "small_person" in s.reasons and not s.water_ok


def test_too_close_blocks_water():
    aim, log = simulate(d=2.2)
    assert "too_close" in aim.state.reasons and not aim.state.water_ok


def test_people_not_followed_by_default_v01():
    cfg = AimConfig()          # track_people False
    aim, log = simulate(cat="person", d=5.0, H=1.75, b0=20.0, cfg=cfg)
    assert abs(log[-1][1] - cfg.home_pan) < 1e-6


def test_tilt_never_exceeds_limit_and_returns_home():
    aim, log = simulate(d=11.5, seconds=4.0)
    assert max(s.tilt_des for _, _, _, s in log) <= aim.cfg.tilt_max + 1e-9
    aim.step(100.0, 0.02)
    for i in range(300):
        aim.step(100.0 + i * 0.02, 0.02)
    assert abs(aim.pan_cmd - aim.cfg.home_pan) < 1e-6 and aim.state.target_id is None


def test_slew_limit():
    aim = Aimer(AimConfig(track_people=True), CAM, BALL)
    aim.state.pan_des, aim.state.last_seen = 60.0, 0.0
    p, _ = aim.step(0.0, 0.02)
    assert abs(p - 120.0 * 0.02) < 1e-9


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for f in fns:
        f()
        print("PASS", f.__name__)
    print(f"{len(fns)} passed")


def test_owner_ground_burst_aims_short_of_person():
    """Forced-entry "ground" burst: the stream lands on the ground before the person, never on them."""
    normal, _ = simulate(cat="person", d=6.0, H=1.75)
    ground, _ = simulate(cat="person", d=6.0, H=1.75, ground=1.5)
    assert ground.state.tilt_des < normal.state.tilt_des
    assert abs(ground.state.distance - normal.state.distance) < 1e-6  # true distance still reported
    land = BALL.height_at(ground.state.tilt_des, 6.0)
    assert math.isnan(land) or land <= 0.05                           # landed before reaching the person
