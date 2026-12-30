"""Pan/tilt tracking controller. Pure Python, unit-tested with a simulated turret.

Idea: the camera rides on the turret, so each frame gives the target's position *relative* to where the
turret was pointing when the frame was taken. Add the two and you get the target's real-world bearing.
Filter that bearing (alpha-beta filter = a PID-like smoother with a built-in speed estimate), aim ahead by
the time the water takes to arrive, solve the stream arc for the right tilt, then clamp tilt so the stream
stays below the person's shoulders.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field

from geometry import Ballistics, Camera, ground_distance, object_height, size_distance

ASSUMED_HEIGHT = {"person": 1.70, "dog": 0.55, "animal": 0.35}   # fallback only
SHOULDER_FRACTION = 0.82                                         # shoulder ~82% of standing height


class AlphaBeta:
    """alpha ~ how fast it trusts new measurements (P), beta ~ how fast it learns speed (I/D-like)."""

    def __init__(self, alpha: float, beta: float):
        self.alpha, self.beta = alpha, beta
        self.x = None
        self.v = 0.0
        self.t = None

    def reset(self):
        self.x, self.v, self.t = None, 0.0, None

    def update(self, z: float, t: float):
        if self.x is None:
            self.x, self.t = z, t
            return self.x, self.v
        dt = max(1e-3, t - self.t)
        self.t = t
        pred = self.x + self.v * dt
        r = z - pred
        self.x = pred + self.alpha * r
        self.v = self.v + self.beta * r / dt
        return self.x, self.v


@dataclass
class AimConfig:
    alpha: float = 0.5
    beta: float = 0.1
    camera_latency_s: float = 0.06       # capture -> message, measured in tuning step 2
    servo_lag_s: float = 0.08            # command -> servo actually there
    extra_lead_s: float = 0.0            # fine-tune knob for lead on moving targets
    valve_delay_s: float = 0.08          # command -> water leaving the nozzle
    lead: bool = True
    slew_deg_s: float = 120.0
    pan_min: float = -60.0
    pan_max: float = 60.0
    tilt_min: float = -12.0
    tilt_max: float = 5.5                # software limit, just under the +6 deg hardware stop
    home_pan: float = 0.0
    home_tilt: float = 0.0
    lost_hold_s: float = 1.5
    min_distance_m: float = 3.0
    max_distance_m: float = 12.0
    small_person_m: float = 1.40         # shorter than this = treat as a child: never water
    shoulder_margin_m: float = 0.15
    animal_aim_max_m: float = 0.40
    on_target_deg: float = 1.5
    track_people: bool = False           # v0.1: turret does not follow people (warning only)


@dataclass
class AimState:
    target_id: int | None = None
    category: str | None = None
    pan_des: float = 0.0
    tilt_des: float = 0.0
    distance: float | None = None
    height: float | None = None
    shoulder: float | None = None
    stream_h: float | None = None
    on_target: bool = False
    water_ok: bool = False
    reasons: list = field(default_factory=list)
    last_seen: float = -1e9


class Aimer:
    def __init__(self, cfg: AimConfig, cam: Camera, ball: Ballistics):
        self.cfg, self.cam, self.ball = cfg, cam, ball
        self.pan_f = AlphaBeta(cfg.alpha, cfg.beta)
        self.dist_ema = None
        self.ground_short_m = None                  # set by fire/main.py for an owner "ground" burst
        self.cmd_hist = deque(maxlen=200)          # (t, pan_cmd, tilt_cmd)
        self.pan_cmd, self.tilt_cmd = cfg.home_pan, cfg.home_tilt
        self.state = AimState(pan_des=cfg.home_pan, tilt_des=cfg.home_tilt)
        self._track = None            # (bearing, rate, t_frame, time_of_flight) from the last frame

    # ---- where was the turret actually pointing at time t? (command delayed by the servo lag) ----
    def pointing_at(self, t: float):
        tt = t - self.cfg.servo_lag_s
        best = None
        for h in self.cmd_hist:
            if h[0] <= tt:
                best = h
            else:
                break
        if best is None:
            return (self.cmd_hist[0][1], self.cmd_hist[0][2]) if self.cmd_hist else (self.pan_cmd, self.tilt_cmd)
        return best[1], best[2]

    def on_vision(self, msg: dict):
        """Feed one turret/vision message. Updates the desired aim."""
        c = self.cfg
        tgt = next((t for t in msg.get("targets", []) if t["id"] == msg.get("primary")), None)
        if tgt is None or (tgt["cat"] == "person" and not c.track_people):
            return self.state
        t_frame = msg["t"] - c.camera_latency_s
        pan_at, tilt_at = self.pointing_at(t_frame)
        x0, y0, x1, y1 = tgt["bbox"]
        reasons = []

        if tgt["id"] != self.state.target_id:
            self.pan_f.reset()
            self.dist_ema = None
        bearing, rate = self.pan_f.update(pan_at + self.cam.angle_x(tgt["cx"]), t_frame)

        # Distance: feet on the ground first, apparent size as a fallback.
        d = None
        if y1 < 0.98:
            d = ground_distance(self.cam, tilt_at, y1)
        if d is None:
            d = size_distance(self.cam, y0, y1, ASSUMED_HEIGHT.get(tgt["cat"], 0.5))
            reasons.append("distance_uncertain")
        if d is not None:
            self.dist_ema = d if self.dist_ema is None else 0.7 * self.dist_ema + 0.3 * d
            d = self.dist_ema

        height = shoulder = None
        if d is not None and y0 > 0.02:
            height = object_height(self.cam, tilt_at, y0, d)
        elif d is not None:
            reasons.append("height_unknown")          # top of the target is cut off by the frame
        if tgt["cat"] == "person":
            if height is None:
                reasons.append("height_unknown")
            else:
                shoulder = SHOULDER_FRACTION * height
                if height < c.small_person_m:
                    reasons.append("small_person")

        if d is None:
            reasons.append("no_distance")
        elif d < c.min_distance_m:
            reasons.append("too_close")
        elif d > c.max_distance_m:
            reasons.append("out_of_range")

        # Lead is applied in step(), which extrapolates the filtered bearing to the current time.
        tof = 0.0
        if d is not None:
            tof = self.ball.flight_time(0.0, min(d, 12.0))
            tof = 0.0 if math.isnan(tof) else tof
        self._track = (bearing, rate, t_frame, tof)

        # Tilt: solve the arc to hit the aim height, then clamp below the ceiling.
        tilt_des, stream_h = tilt_at + self.cam.angle_y(tgt["cy"]), None
        if d is not None:
            aim_d = d
            if tgt["cat"] == "person" and self.ground_short_m:
                aim_d = max(c.min_distance_m, d - self.ground_short_m)   # owner's "ground" warning burst
                aim_h = 0.0
            elif tgt["cat"] == "person":
                aim_h = min(0.55 * height, shoulder - 0.25) if height else 0.8
            else:
                aim_h = min(max(0.1, (height or 0.3) * 0.5), c.animal_aim_max_m)
            a = self.ball.solve_angle(aim_d, aim_h, c.tilt_min, c.tilt_max)
            if a is None:
                a = c.tilt_max
                reasons.append("cannot_reach")
            ceiling = 0.88
            if tgt["cat"] == "person" and shoulder is not None:
                ceiling = min(ceiling, shoulder - c.shoulder_margin_m)
            a_max = self.ball.max_angle_below(d, ceiling, c.tilt_min, c.tilt_max)
            if a_max is None:
                reasons.append("ceiling_unreachable")
            elif a > a_max:
                a = a_max
                reasons.append("tilt_clamped")
            tilt_des = a
            stream_h = self.ball.height_at(a, d)

        s = self.state
        s.target_id, s.category, s.last_seen = tgt["id"], tgt["cat"], msg["t"]
        s.tilt_des = min(max(tilt_des, c.tilt_min), c.tilt_max)
        s.distance, s.height, s.shoulder = d, height, shoulder
        s.stream_h = None if stream_h is None or math.isnan(stream_h) else stream_h
        blocking = {"small_person", "height_unknown", "no_distance", "too_close", "out_of_range",
                    "cannot_reach", "ceiling_unreachable"}
        if tgt["cat"] != "person":
            blocking -= {"height_unknown"}
        s.reasons = reasons
        s.water_ok = not (blocking & set(reasons))
        return s

    def step(self, now: float, dt: float):
        """Called at ~50 Hz. Moves the command toward the desired aim with a slew limit."""
        c, s = self.cfg, self.state
        if now - s.last_seen > c.lost_hold_s:
            s.target_id, s.water_ok, self._track = None, False, None
            s.pan_des, s.tilt_des = c.home_pan, c.home_tilt
        elif self._track is not None:
            # Where must the nozzle point *now*? The servo needs servo_lag to get there, then the water
            # needs valve_delay + time of flight to arrive. Extrapolate the target to that moment.
            bearing, rate, t_frame, tof = self._track
            ahead = min(now - t_frame, 0.5) + c.servo_lag_s
            if c.lead:
                ahead += c.valve_delay_s + tof + c.extra_lead_s
            s.pan_des = min(max(bearing + rate * ahead, c.pan_min), c.pan_max)
        max_step = c.slew_deg_s * dt
        self.pan_cmd += max(-max_step, min(max_step, s.pan_des - self.pan_cmd))
        self.tilt_cmd += max(-max_step, min(max_step, s.tilt_des - self.tilt_cmd))
        self.pan_cmd = min(max(self.pan_cmd, c.pan_min), c.pan_max)
        self.tilt_cmd = min(max(self.tilt_cmd, c.tilt_min), c.tilt_max)
        self.cmd_hist.append((now, self.pan_cmd, self.tilt_cmd))
        s.on_target = (s.target_id is not None and abs(s.pan_des - self.pan_cmd) < c.on_target_deg
                       and abs(s.tilt_des - self.tilt_cmd) < c.on_target_deg)
        return self.pan_cmd, self.tilt_cmd
