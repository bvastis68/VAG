"""Calibration routines. Stop the vision and aim services first:
    sudo systemctl stop turret-vision turret-fire

  python3 calibrate.py servo              interactive: find servo centre and pulses-per-degree (key OFF)
  python3 calibrate.py camera             automatic sweep: maps camera pixels to turret angles (key OFF)
  python3 calibrate.py water impacts.csv  fits stream speed + nozzle yaw offset from test-burst results
  python3 calibrate.py report             prints the current calib.yaml

All results go into calib.yaml next to this file. The Pico's hard limits are NOT written from here:
you copy the servo numbers into pico/main.py by hand and flash it from a laptop.
"""
from __future__ import annotations

import math
import sys
import time
from pathlib import Path

import yaml

HERE = Path(__file__).parent
CALIB = HERE / "calib.yaml"


def load_calib():
    return yaml.safe_load(open(CALIB)) if CALIB.exists() else {}


def save_calib(upd):
    c = load_calib()
    c.update(upd)
    yaml.safe_dump(c, open(CALIB, "w"), sort_keys=True)
    print(f"Saved to {CALIB}: {upd}")


def fit_line(xs, ys):
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    return slope, my - slope * mx


# ---------------------------------------------------------------- servo
def servo():
    from link import PicoLink
    cfg = yaml.safe_load(open(HERE / "config.yaml"))
    link = PicoLink(cfg["link"]["port"], cfg["link"]["baud"])
    pan_us, tilt_us = 1500, 1500
    print(__doc__)
    print("""SERVO CALIBRATION (arming key must be OFF: the Pico refuses raw moves otherwise)
Commands:  p+10 / p-10 / t+5 / t-5  nudge pan/tilt pulse (microseconds)
           c   record CENTRE (pan straight ahead, nozzle level by a phone level app)
           r   record pan at +30 deg RIGHT mark   (mark the ground with a protractor/string first)
           d   record tilt at -10 deg DOWN        (phone level app on the nozzle)
           q   finish""")
    rec = {}
    while True:
        link.raw(pan_us, tilt_us)
        time.sleep(0.05)
        st = link.poll()
        if st and st.get("mode") == "FAULT":
            print("Pico FAULT:", st.get("faults"))
        cmd = input(f"pan_us={pan_us} tilt_us={tilt_us} > ").strip().lower()
        if cmd.startswith("p") and len(cmd) > 1:
            pan_us = max(500, min(2500, pan_us + int(cmd[1:])))
        elif cmd.startswith("t") and len(cmd) > 1:
            tilt_us = max(500, min(2500, tilt_us + int(cmd[1:])))
        elif cmd == "c":
            rec["pan_c"], rec["tilt_c"] = pan_us, tilt_us
        elif cmd == "r":
            rec["pan_r"] = pan_us
        elif cmd == "d":
            rec["tilt_d"] = tilt_us
        elif cmd == "q":
            break
    if {"pan_c", "tilt_c", "pan_r", "tilt_d"} <= rec.keys():
        pan_per = (rec["pan_r"] - rec["pan_c"]) / 30.0
        tilt_per = (rec["tilt_d"] - rec["tilt_c"]) / -10.0
        print("\nCopy these into pico/main.py, then flash the Pico from a laptop:")
        print(f"PAN_CENTER_US = {rec['pan_c']}\nPAN_US_PER_DEG = {pan_per:.3f}")
        print(f"TILT_CENTER_US = {rec['tilt_c']}\nTILT_US_PER_DEG = {tilt_per:.3f}")
        save_calib({"servo": {k: v for k, v in rec.items()}})
    else:
        print("Incomplete: need c, r and d recorded.")


# ---------------------------------------------------------------- camera
def find_marker(frame):
    """Brightest spot (phone torch / LED at dusk). Returns normalized (u, v) or None."""
    import cv2
    grey = cv2.GaussianBlur(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (11, 11), 0)
    _, maxv, _, loc = cv2.minMaxLoc(grey)
    if maxv < 200:
        return None
    h, w = grey.shape
    return loc[0] / w, loc[1] / h


def camera():
    """Marker must sit where the nozzle points at pan=0, tilt=0: look along the nozzle and place it there,
    at the nozzle's height, 5 m away. Then the sweep maps pixels to turret angles, including any
    camera-vs-nozzle misalignment."""
    from picamera2 import Picamera2
    from link import PicoLink
    cfg = yaml.safe_load(open(HERE / "config.yaml"))
    dist = float(input("Marker distance from nozzle (m) [5]: ") or 5)
    marker_h = float(input("Marker height above ground (m) [0.6]: ") or 0.6)
    cam_h = float(input("Camera lens height above ground (m) [0.7]: ") or 0.7)
    link = PicoLink(cfg["link"]["port"], cfg["link"]["baud"])
    cam = Picamera2()
    cam.configure(cam.create_video_configuration(main={"size": (1536, 864), "format": "RGB888"}))
    cam.start()
    eps_marker = math.degrees(math.atan((marker_h - cam_h) / dist))   # marker elevation seen from camera
    pans, us = [], []
    tilts, vs = [], []
    for p in range(-20, 21, 4):
        for _ in range(35):
            link.aim(p, 0.0)
            time.sleep(0.02)
        m = find_marker(cam.capture_array("main"))
        if m:
            pans.append(math.tan(math.radians(0.0 - p)))
            us.append(m[0])
            print(f"pan {p:+3d}: u={m[0]:.4f}")
    for t in range(-10, 6, 3):
        for _ in range(35):
            link.aim(0.0, t)
            time.sleep(0.02)
        m = find_marker(cam.capture_array("main"))
        if m:
            tilts.append(math.tan(math.radians(eps_marker - t)))
            vs.append(m[1])
            print(f"tilt {t:+3d}: v={m[1]:.4f}")
    link.aim(0.0, 0.0)
    cam.stop()
    if len(us) < 5 or len(vs) < 4:
        print("Not enough marker sightings. Do this at dusk with a bright torch, nothing else bright in view.")
        return
    fx, cu = fit_line(pans, us)
    neg_fy, cv = fit_line(tilts, vs)
    fy = -neg_fy
    hfov = 2 * math.degrees(math.atan(0.5 / fx))
    vfov = 2 * math.degrees(math.atan(0.5 / fy))
    print(f"\nfx={fx:.4f} (HFOV {hfov:.1f} deg)  cu={cu:.4f}   fy={fy:.4f} (VFOV {vfov:.1f} deg)  cv={cv:.4f}")
    if not (55 < hfov < 75 and 33 < vfov < 50):
        print("WARNING: field of view far from the expected ~66 x 41 deg. Check the marker and repeat.")
    save_calib({"fx": fx, "fy": fy, "cu": cu, "cv": cv, "height_m": cam_h})


# ---------------------------------------------------------------- water
def water(csv_path):
    """CSV columns: distance_m,tilt_deg,impact_height_m,lateral_miss_m  (+ = water landed right of target).
    Collect with Prompt 6 test-fire: aim with the camera crosshair, short burst, measure the wet spot."""
    import csv
    from geometry import Ballistics
    cfg = yaml.safe_load(open(HERE / "config.yaml"))
    b = cfg["ballistics"]
    rows = [{k: float(v) for k, v in r.items()} for r in csv.DictReader(open(csv_path))]
    best = None
    for scale in [0.80 + 0.01 * i for i in range(41)]:
        ball = Ballistics(v_exit=b["v_exit"], nozzle_in=b["nozzle_in"], h0=b["nozzle_height_m"], speed_scale=scale)
        errs = []
        for r in rows:
            h = ball.height_at(r["tilt_deg"], r["distance_m"])
            errs.append(1.0 if math.isnan(h) else (h - r["impact_height_m"]) ** 2)
        rms = math.sqrt(sum(errs) / len(errs))
        if best is None or rms < best[1]:
            best = (scale, rms)
    yaw = sum(math.degrees(math.atan2(r["lateral_miss_m"], r["distance_m"])) for r in rows) / len(rows)
    print(f"speed_scale={best[0]:.2f} (height RMS error {best[1] * 100:.1f} cm)   pan_offset_deg={-yaw:.2f}")
    save_calib({"speed_scale": best[0], "pan_offset_deg": -yaw})


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "report"
    if cmd == "servo":
        servo()
    elif cmd == "camera":
        camera()
    elif cmd == "water":
        water(sys.argv[2])
    else:
        print(yaml.safe_dump(load_calib()) if CALIB.exists() else "No calib.yaml yet.")
