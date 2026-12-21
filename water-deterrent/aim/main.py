"""Aim service: turret/vision -> controller -> Pico at 50 Hz; publishes turret/aim for the state machine.

Run:  python3 main.py --config config.yaml
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import queue
import time
from pathlib import Path

import yaml

from controller import AimConfig, Aimer
from geometry import Ballistics, Camera
from link import PicoLink

log = logging.getLogger("aim")


def load(cfg_path):
    cfg = yaml.safe_load(open(cfg_path))
    calib = {}
    cp = Path(cfg_path).parent / cfg.get("calibration_file", "calib.yaml")
    if cp.exists():
        calib = yaml.safe_load(open(cp)) or {}
    cam = Camera(**{k: calib[k] for k in ("fx", "fy", "cu", "cv", "height_m") if k in calib})
    b = cfg["ballistics"]
    ball = Ballistics(v_exit=b["v_exit"], nozzle_in=b["nozzle_in"], h0=b["nozzle_height_m"],
                      speed_scale=calib.get("speed_scale", 1.0))
    acfg = AimConfig(**cfg["controller"])
    return cfg, cam, ball, acfg, calib


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.yaml")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    cfg, cam, ball, acfg, calib = load(args.config)
    pan_offset = calib.get("pan_offset_deg", 0.0)      # nozzle vs camera yaw, from the water calibration
    aimer = Aimer(acfg, cam, ball)
    link = PicoLink(cfg["link"]["port"], cfg["link"]["baud"])

    import paho.mqtt.client as mqtt
    m = cfg["mqtt"]
    inbox: queue.Queue = queue.Queue(maxsize=10)
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="turret-aim")
    if m.get("username"):
        client.username_pw_set(m["username"], os.environ.get(m.get("password_env", ""), ""))
    client.on_connect = lambda c, u, f, rc, p=None: c.subscribe(m["topic_in"], qos=0)

    def on_message(c, u, msg):
        try:
            inbox.put_nowait(json.loads(msg.payload))
        except queue.Full:
            pass
    client.on_message = on_message
    client.connect_async(m["host"], m["port"])
    client.loop_start()

    Path(cfg["log_dir"]).mkdir(parents=True, exist_ok=True)
    logf = open(Path(cfg["log_dir"]) / time.strftime("aim_%Y%m%d_%H%M%S.csv"), "w", newline="")
    w = csv.writer(logf)
    w.writerow(["t", "target", "cat", "pan_des", "pan_cmd", "tilt_des", "tilt_cmd", "dist", "height",
                "shoulder", "stream_h", "on_target", "water_ok", "reasons", "pico_mode", "pico_faults"])

    period = 1.0 / cfg["link"]["rate_hz"]
    last = time.time()
    try:
        while True:
            now = time.time()
            while not inbox.empty():
                aimer.on_vision(inbox.get_nowait())
            pan, tilt = aimer.step(now, now - last)
            last = now
            link.aim(pan + pan_offset, tilt)
            st = link.poll()
            s = aimer.state
            out = {"t": now, "target": s.target_id, "cat": s.category,
                   "pan": round(pan, 2), "tilt": round(tilt, 2),
                   "distance": s.distance and round(s.distance, 2), "height": s.height and round(s.height, 2),
                   "shoulder": s.shoulder and round(s.shoulder, 2), "stream_h": s.stream_h and round(s.stream_h, 2),
                   "on_target": s.on_target, "water_ok": s.water_ok, "reasons": s.reasons,
                   "pico_ok": link.link_ok(), "pico": st}
            client.publish(m["topic_out"], json.dumps(out), qos=0)
            w.writerow([f"{now:.3f}", s.target_id, s.category, f"{s.pan_des:.2f}", f"{pan:.2f}",
                        f"{s.tilt_des:.2f}", f"{tilt:.2f}", out["distance"], out["height"], out["shoulder"],
                        out["stream_h"], int(s.on_target), int(s.water_ok), ";".join(s.reasons),
                        st.get("mode"), st.get("faults")])
            time.sleep(max(0.0, period - (time.time() - now)))
    finally:
        logf.close()
        client.loop_stop()


if __name__ == "__main__":
    main()
