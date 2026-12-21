"""Camera geometry, distance/height estimation and stream ballistics. Pure Python, unit-tested.

Angles in degrees. Pan: + = right. Tilt/elevation: + = up. Heights in metres above the ground.
Image coords normalized 0..1 (u right, v down), as published on turret/vision.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


def fov_to_f(fov_deg: float) -> float:
    """Normalized focal length from a field of view: tan(angle) = (u - cu) / f."""
    return 0.5 / math.tan(math.radians(fov_deg) / 2)


@dataclass
class Camera:
    fx: float = fov_to_f(66.0)     # Camera Module 3 standard lens, ~66 deg horizontal (calibrated later)
    fy: float = fov_to_f(41.0)     # ~41 deg vertical
    cu: float = 0.5                # image column the turret's pan=0 points at (after calibration)
    cv: float = 0.5                # image row the turret's tilt=0 points at
    height_m: float = 0.70         # camera lens height above ground (nozzle at 0.6 m, camera ~10 cm above)

    def angle_x(self, u: float) -> float:
        return math.degrees(math.atan((u - self.cu) / self.fx))

    def angle_y(self, v: float) -> float:
        return math.degrees(math.atan((self.cv - v) / self.fy))


def ground_distance(cam: Camera, tilt_deg: float, v_bottom: float, min_depression=0.5):
    """Distance to an object standing on flat ground, from where its feet appear in the image.

    Returns None when the feet are at or above the horizon (too far / not on visible ground).
    """
    elev = tilt_deg + cam.angle_y(v_bottom)
    if elev > -min_depression:
        return None
    return cam.height_m / math.tan(math.radians(-elev))


def object_height(cam: Camera, tilt_deg: float, v_top: float, distance: float) -> float:
    """Height of the top of the object above ground, given its distance."""
    elev_top = tilt_deg + cam.angle_y(v_top)
    return cam.height_m + distance * math.tan(math.radians(elev_top))


def size_distance(cam: Camera, v_top: float, v_bottom: float, assumed_height_m: float):
    """Fallback distance from apparent size (used only when the feet aren't visible)."""
    ang = math.radians(cam.angle_y(v_top) - cam.angle_y(v_bottom))
    if ang <= 0:
        return None
    return assumed_height_m / (2 * math.tan(ang / 2))


class Ballistics:
    """Stream trajectory table (same droplet-drag model as tools/hydraulics.py).

    Pre-computes height vs distance for launch angles a_min..a_max so per-frame lookups are cheap.
    """

    def __init__(self, v_exit=24.0, nozzle_in=0.1875, h0=0.60, shield=0.7, cd=0.5,
                 speed_scale=1.0, a_min=-12.0, a_max=6.0, a_step=0.1, x_max=20.0, dx=0.1):
        self.h0, self.a_min, self.a_step, self.dx = h0, a_min, a_step, dx
        self.n_a = int(round((a_max - a_min) / a_step)) + 1
        self.n_x = int(round(x_max / dx)) + 1
        k = shield * 0.75 * (1.2 / 1000.0) * cd / (1.89 * nozzle_in * 0.0254)
        v = v_exit * speed_scale
        self.y, self.peak, self.tof = [], [], []
        for i in range(self.n_a):
            ys, pk, tf = self._integrate(v, k, a_min + i * a_step)
            self.y.append(ys)
            self.peak.append(pk)
            self.tof.append(tf)

    def _integrate(self, v, k, ang, dt=0.0005):
        th = math.radians(ang)
        x, y, vx, vy, t = 0.0, self.h0, v * math.cos(th), v * math.sin(th), 0.0
        ys = [math.nan] * self.n_x
        pk = [math.nan] * self.n_x
        tf = [math.nan] * self.n_x
        ys[0], pk[0], tf[0] = y, y, 0.0
        peak, j = y, 1
        while y > 0 and j < self.n_x:
            sp = math.hypot(vx, vy)
            vx -= k * sp * vx * dt
            vy -= (9.81 + k * sp * vy) * dt
            x += vx * dt
            y += vy * dt
            t += dt
            peak = max(peak, y)
            while j < self.n_x and x >= j * self.dx:
                if y > 0:
                    ys[j], pk[j], tf[j] = y, peak, t
                j += 1
        for jj in range(self.n_x):          # after landing the peak can't grow: carry it forward
            if math.isnan(pk[jj]):
                pk[jj] = peak
        return ys, pk, tf

    def _lookup(self, table, ang, x):
        ai = (ang - self.a_min) / self.a_step
        xi = x / self.dx
        if ai < 0 or ai > self.n_a - 1 or xi < 0 or xi > self.n_x - 1:
            return math.nan
        a0, x0 = int(ai), int(xi)
        a1, x1 = min(a0 + 1, self.n_a - 1), min(x0 + 1, self.n_x - 1)
        fa, fx = ai - a0, xi - x0
        q00, q01 = table[a0][x0], table[a0][x1]
        q10, q11 = table[a1][x0], table[a1][x1]
        return (q00 * (1 - fa) * (1 - fx) + q01 * (1 - fa) * fx + q10 * fa * (1 - fx) + q11 * fa * fx)

    def height_at(self, ang, x):
        """Stream height at horizontal distance x. NaN if the stream has already landed."""
        return self._lookup(self.y, ang, x)

    def peak_until(self, ang, x):
        """Highest point of the stream between the nozzle and distance x."""
        return self._lookup(self.peak, ang, x)

    def flight_time(self, ang, x):
        return self._lookup(self.tof, ang, x)

    def solve_angle(self, x, y_target, a_lo=None, a_hi=None):
        """Launch angle that puts the stream at y_target at distance x. None if unreachable."""
        lo = self.a_min if a_lo is None else max(a_lo, self.a_min)
        hi = self.a_min + (self.n_a - 1) * self.a_step if a_hi is None else a_hi

        def f(a):
            h = self.height_at(a, x)
            return -1e9 if math.isnan(h) else h - y_target   # landed short = too low
        if f(hi) < 0:
            return None                                      # can't reach even at max angle
        if f(lo) > 0:
            return lo                                        # even the lowest angle is high enough
        for _ in range(40):
            mid = (lo + hi) / 2
            if f(mid) < 0:
                lo = mid
            else:
                hi = mid
        return hi

    def max_angle_below(self, x, ceiling, a_lo, a_hi):
        """Largest launch angle whose stream stays <= ceiling everywhere up to distance x."""
        if not (self.peak_until(a_lo, x) <= ceiling):
            return None
        lo, hi = a_lo, a_hi
        if self.peak_until(hi, x) <= ceiling:
            return hi
        for _ in range(40):
            mid = (lo + hi) / 2
            if self.peak_until(mid, x) <= ceiling:
                lo = mid
            else:
                hi = mid
        return lo
