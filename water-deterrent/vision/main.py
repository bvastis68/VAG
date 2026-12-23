"""Turret vision service: detect -> track -> do-not-fire policy -> publish target over MQTT.

Publishes JSON on `turret/vision` every frame (>= 15 fps target). Prompts 5 and 6 consume it.

Run:  python3 main.py --config config.yaml [--debug-dir /tmp/turret-debug]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import threading
import time
from pathlib import Path

import yaml

from policy import Policy, Presence, pick_primary
from tracker import Detection, Tracker

log = logging.getLogger("vision")


def categorize(raw_dets, categories):
    lookup = {raw: cat for cat, raws in categories.items() for raw in raws}
    return [Detection(lookup[r], r, b, s) for r, b, s in raw_dets if r in lookup]


def start_mqtt(cfg, presence: Presence, on_record=None):
    import paho.mqtt.client as mqtt

    m = cfg["mqtt"]
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="turret-vision")
    if m.get("username"):
        client.username_pw_set(m["username"], os.environ.get(m.get("password_env", ""), ""))
    topics = {m["topic_family_home"]: "family_home",
              m["topic_family_in_yard"]: "family_in_yard",
              m["topic_guest_mode"]: "guest_mode"}

    def on_connect(c, userdata, flags, rc, props=None):
        for t in topics:
            c.subscribe(t, qos=1)
        c.subscribe(m.get("topic_record", "turret/record"), qos=1)

    def on_message(c, userdata, msg):
        if msg.topic == m.get("topic_record", "turret/record"):
            try:
                req = json.loads(msg.payload)
                if on_record:
                    on_record(str(req["event_id"]), float(req.get("hold_s", 15)))
            except (ValueError, KeyError) as e:
                log.warning("bad record request: %s", e)
            return
        val = msg.payload.decode(errors="ignore").strip().lower() in ("on", "true", "1", "home")
        setattr(presence, topics[msg.topic], val)
        log.info("presence %s=%s", topics[msg.topic], val)

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect_async(m["host"], m["port"])
    client.loop_start()
    return client


def start_ble(cfg, presence: Presence):
    """Background BLE scan for the own-dog collar beacon and optional family tags."""
    wanted = {b["address"].upper() for b in cfg["policy"].get("own_dog_beacons", []) +
              cfg["policy"].get("family_beacons", [])}
    if not wanted:
        return

    async def scan():
        from bleak import BleakScanner

        def cb(device, adv):
            if device.address.upper() in wanted:
                presence.seen(device.address)
        async with BleakScanner(detection_callback=cb):
            while True:
                await asyncio.sleep(3600)

    def run():
        while True:
            try:
                asyncio.run(scan())
            except Exception as e:          # adapter reset etc. Keep trying.
                log.warning("BLE scan error: %s", e)
                time.sleep(5)

    threading.Thread(target=run, daemon=True, name="ble").start()


def save_crop(frame, track, root: Path, night: bool):
    import cv2
    h, w = frame.shape[:2]
    x0, y0, x1, y1 = track.bbox
    pad = 0.15
    bw, bh = x1 - x0, y1 - y0
    xa, ya = int(max(0, x0 - pad * bw) * w), int(max(0, y0 - pad * bh) * h)
    xb, yb = int(min(1, x1 + pad * bw) * w), int(min(1, y1 + pad * bh) * h)
    if xb - xa < 16 or yb - ya < 16:
        return
    day = time.strftime("%Y-%m-%d")
    d = root / day / f"{track.raw.replace(' ', '_')}_{'night' if night else 'day'}"
    d.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(d / f"{int(time.time() * 1000)}_t{track.id}.jpg"), frame[ya:yb, xa:xb])


def draw_debug(frame, tracks, verdicts, primary, path, width=None, quality=80):
    """Annotated frame: boxes, why each target is or isn't eligible, crosshair on the primary target.
    Written atomically (temp file + rename) so the phone app never reads half a JPEG."""
    import cv2
    img = frame.copy()
    h, w = img.shape[:2]
    for t in tracks:
        x0, y0, x1, y1 = t.bbox
        ok, reasons = verdicts[t.id]
        colour = (0, 0, 255) if ok else (0, 200, 0)
        cv2.rectangle(img, (int(x0 * w), int(y0 * h)), (int(x1 * w), int(y1 * h)), colour, 2)
        label = f"#{t.id} {t.raw} {t.score:.2f} {'ELIGIBLE' if ok else ','.join(reasons)}"
        cv2.putText(img, label, (int(x0 * w), max(12, int(y0 * h) - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, colour, 1)
    if primary:
        cx, cy = primary.centre
        cv2.drawMarker(img, (int(cx * w), int(cy * h)), (0, 255, 255), cv2.MARKER_CROSS, 30, 2)
    if width and w > width:
        img = cv2.resize(img, (width, int(h * width / w)), interpolation=cv2.INTER_AREA)
    tmp = path + ".tmp.jpg"
    cv2.imwrite(tmp, img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--debug-dir", help="write an annotated frame here once per second")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")

    cfg = yaml.safe_load(open(args.config))
    from detector import Detector

    presence = Presence()
    det = Detector(cfg)
    rec = None
    if cfg.get("recording", {}).get("enabled", True):
        from recorder import Recorder
        r = cfg.get("recording", {})
        rec = Recorder(det.picam2, r.get("dir", "/home/pi/turret-data/clips"), fps=cfg["camera"]["fps"],
                       preroll_s=r.get("preroll_s", 5), bitrate=r.get("bitrate", 4_000_000))
    mqttc = start_mqtt(cfg, presence, on_record=rec.request if rec else None)
    start_ble(cfg, presence)
    rec_t = 0.0
    trk = Tracker(**cfg["tracker"])
    pol = Policy(cfg["policy"])
    crop_root = Path(cfg["dataset"]["dir"])
    last_crop: dict[int, float] = {}
    frames, fps, fps_t0, dbg_t = 0, 0.0, time.time(), 0.0
    live = cfg.get("live", {})
    live_t = 0.0
    if live.get("enabled", True):
        os.makedirs(os.path.dirname(live.get("path", "/dev/shm/turret/live.jpg")), exist_ok=True)

    try:
        while True:
            raw, frame, md = det.read()
            now = time.time()
            tracks = trk.update(categorize(raw, cfg["categories"]), now)
            verdicts = pol.evaluate(tracks, presence, now)
            primary = pick_primary(tracks, verdicts)

            frames += 1
            if now - fps_t0 >= 2.0:
                fps, frames, fps_t0 = frames / (now - fps_t0), 0, now
                if fps < 15:
                    log.warning("fps below target: %.1f", fps)

            msg = {
                "t": now, "fps": round(fps, 1), "night": det.night, "lux": md.get("Lux"),
                "primary": primary.id if primary else None,
                "targets": [{
                    "id": t.id, "cat": t.category, "raw": t.raw, "score": round(t.score, 3),
                    "bbox": [round(v, 4) for v in t.bbox],
                    "cx": round(t.centre[0], 4), "cy": round(t.centre[1], 4),
                    "vx": round(t.velocity()[0], 4), "vy": round(t.velocity()[1], 4),
                    "confirmed": t.confirmed, "eligible": verdicts[t.id][0], "reasons": verdicts[t.id][1],
                    "first_seen": round(t.first_seen, 3),        # for latency scoring (Prompt 9)
                } for t in tracks if t.misses == 0],
            }
            mqttc.publish(cfg["mqtt"]["topic_out"], json.dumps(msg), qos=0)
            if rec and now - rec_t >= 1.0:
                rec.tick()
                mqttc.publish(cfg["mqtt"].get("topic_record", "turret/record") + "/status",
                              json.dumps(rec.status()), qos=0)
                rec_t = now

            if cfg["dataset"]["save_crops"]:
                for t in tracks:
                    if t.category != "person" and t.misses == 0 and \
                            now - last_crop.get(t.id, 0) >= cfg["dataset"]["every_secs"]:
                        save_crop(frame, t, crop_root, det.night)
                        last_crop[t.id] = now

            # Live view for the phone app (Prompt 8): RAM only, never stored, overwritten every frame.
            if live.get("enabled", True) and now - live_t >= 1.0 / live.get("fps", 4):
                try:
                    draw_debug(frame, tracks, verdicts, primary, live.get("path", "/dev/shm/turret/live.jpg"),
                               width=live.get("width", 960), quality=live.get("quality", 70))
                except Exception as e:                 # live view must never stop detection
                    log.debug("live frame failed: %s", e)
                live_t = now

            if args.debug_dir and now - dbg_t >= 1.0:
                os.makedirs(args.debug_dir, exist_ok=True)
                draw_debug(frame, tracks, verdicts, primary, os.path.join(args.debug_dir, "latest.jpg"))
                dbg_t = now
    finally:
        det.close()
        mqttc.loop_stop()


if __name__ == "__main__":
    main()
