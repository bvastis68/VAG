"""Turret runtime: aim + fire state machine in one 50 Hz loop. Owns the UART to the Pico.

    python3 main.py --config config.yaml

Replaces aim/main.py in service (aim/main.py stays as the water-free tuning tool from Prompt 5).
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import queue
import sys
import threading
import time
from dataclasses import fields
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "aim"))

from eventlog import EventLog                               # noqa: E402
from statemachine import FireConfig, FireMachine, Inputs    # noqa: E402

log = logging.getLogger("fire")

ON = ("on", "true", "1", "home", "yes")


def event_time(raw: str, retained: bool, now: float, max_age: float = 15.0):
    """When a house-camera event happened, or None if it must not count as a confirmation.

    Retained messages are replays from the broker, never fresh events. A JSON payload with "t" uses that
    time (Ring/Frigate can deliver late); anything older than max_age, or from the future, is ignored."""
    if retained or raw.lower() in ("off", "false", "0", "clear", ""):
        return None
    t = now
    try:
        v = json.loads(raw)
        if isinstance(v, dict) and isinstance(v.get("t"), (int, float)):
            t = float(v["t"])
    except ValueError:
        pass
    if now - t > max_age or t - now > 2.0:
        return None
    return min(t, now)


class Shared:
    """State written by the MQTT thread, read by the control loop."""

    def __init__(self):
        self.lock = threading.Lock()
        self.vision_q: queue.Queue = queue.Queue(maxsize=10)
        self.vision = None
        self.events: dict[str, float] = {}
        self.family_home = True            # fail safe until Home Assistant says otherwise
        self.family_in_yard = False
        self.guest_mode = False
        self.irrigation_running = False
        self.video: dict = {}
        self.app_armed = False             # always boots DISARMED
        self.approve_t = self.stop_t = self.clear_t = 0.0


def start_mqtt(cfg, sh: Shared, elog: EventLog):
    import paho.mqtt.client as mqtt
    m, T = cfg["mqtt"], cfg["mqtt"]["topics"]
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="turret-fire")
    if m.get("username"):
        client.username_pw_set(m["username"], os.environ.get(m.get("password_env", ""), ""))
    subs = [T[k] for k in ("vision", "record_status", "cmd", "house_person", "house_motion", "house_animal",
                           "family_home", "family_in_yard", "guest_mode", "irrigation_running")]

    def on_connect(c, u, f, rc, p=None):
        for t in subs:
            c.subscribe(t, qos=1 if t != T["vision"] else 0)

    def on_message(c, u, msg):
        now, topic = time.time(), msg.topic
        raw = msg.payload.decode(errors="ignore").strip()
        with sh.lock:
            if topic == T["vision"]:
                try:
                    v = json.loads(raw)
                    sh.vision = v
                    sh.vision_q.put_nowait(v)
                except (ValueError, queue.Full):
                    pass
            elif topic == T["record_status"]:
                try:
                    sh.video = json.loads(raw)
                except ValueError:
                    pass
            elif topic in (T["house_person"], T["house_motion"], T["house_animal"]):
                key = {T["house_person"]: "house_person", T["house_motion"]: "house_motion",
                       T["house_animal"]: "house_animal"}[topic]
                t_evt = event_time(raw, msg.retain, now)
                if t_evt is not None:
                    sh.events[key] = max(sh.events.get(key, 0.0), t_evt)
            elif topic == T["family_home"]:
                sh.family_home = raw.lower() in ON
            elif topic == T["family_in_yard"]:
                sh.family_in_yard = raw.lower() in ON
            elif topic == T["guest_mode"]:
                sh.guest_mode = raw.lower() in ON
            elif topic == T["irrigation_running"]:
                sh.irrigation_running = raw.lower() in ON
            elif topic == T["cmd"]:
                try:
                    cmd = json.loads(raw).get("cmd")
                except ValueError:
                    cmd = raw.lower()
                if cmd == "arm":
                    sh.app_armed = True
                elif cmd == "disarm":
                    sh.app_armed = False
                elif cmd == "stop":
                    sh.app_armed, sh.stop_t = False, now
                elif cmd == "approve":
                    sh.approve_t = now
                elif cmd == "clear":
                    sh.clear_t = now
                else:
                    return
                elog.write("command", {"cmd": cmd, "source": "mqtt"}, now)

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect_async(m["host"], m["port"])
    client.loop_start()
    return client


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(HERE / "config.yaml"))
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    cfg = yaml.safe_load(open(args.config))

    import importlib.util
    spec = importlib.util.spec_from_file_location("aim_main", HERE.parent / "aim" / "main.py")
    aim_main = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(aim_main)
    load_aim = aim_main.load
    from controller import Aimer                # noqa: E402
    from link import PicoLink                   # noqa: E402
    from outputs import Pir, Strobe, Voice      # noqa: E402

    aim_path = (HERE / cfg["aim_config"]).resolve()
    acfg_all, cam, ball, acfg, calib = load_aim(str(aim_path))
    pan_offset = calib.get("pan_offset_deg", 0.0)
    aimer = Aimer(acfg, cam, ball)
    link = PicoLink(acfg_all["link"]["port"], acfg_all["link"]["baud"])

    known = {f.name for f in fields(FireConfig)}
    fc = {k: (tuple(v) if isinstance(v, list) else v) for k, v in cfg["fire"].items() if k in known}
    fm = FireMachine(FireConfig(**fc))

    elog = EventLog(cfg["log_dir"], cfg.get("device_name", "turret-1"))
    sh = Shared()
    client = start_mqtt(cfg, sh, elog)
    T = cfg["mqtt"]["topics"]
    o = cfg["outputs"]
    strobe = Strobe(o["strobe_pin"])
    voice = Voice(o["sound_dir"], o.get("volume_pct", 80))
    if o.get("pir_pin") is not None:
        def pir_hit(t):
            with sh.lock:
                sh.events["pir"] = t
        Pir(o["pir_pin"], pir_hit)

    elog.write("boot", {"state": fm.state, "fire_config": fc, "aim_calib": calib})
    period = 1.0 / acfg_all["link"]["rate_hz"]
    last = time.time()
    last_state_pub = 0.0
    last_stop_sent = 0.0
    while True:
        now = time.time()
        while not sh.vision_q.empty():
            aimer.on_vision(sh.vision_q.get_nowait())
        pan, tilt = aimer.step(now, now - last)
        last = now
        link.aim(pan + pan_offset, tilt)
        st = link.poll()
        s = aimer.state
        aim_msg = {"t": s.last_seen, "target": s.target_id, "cat": s.category, "pan": round(pan, 2),
                   "tilt": round(tilt, 2), "distance": s.distance, "height": s.height,
                   "shoulder": s.shoulder, "stream_h": s.stream_h, "on_target": s.on_target,
                   "water_ok": s.water_ok, "reasons": s.reasons}

        with sh.lock:
            inp = Inputs(now=now, app_armed=sh.app_armed, pico=dict(st),
                         pico_age=now - link.status_t, vision=sh.vision, aim=aim_msg,
                         events=dict(sh.events), family_home=sh.family_home,
                         family_in_yard=sh.family_in_yard, guest_mode=sh.guest_mode,
                         irrigation_running=sh.irrigation_running,
                         video=dict(sh.video), approve_t=sh.approve_t, stop_t=sh.stop_t,
                         clear_t=sh.clear_t)
        for act in fm.step(inp):
            kind = act[0]
            if kind == "fire":
                link.fire(act[1])
            elif kind == "valve_stop":
                if st.get("valve") or now - last_stop_sent > 0.5:
                    link.stop()
                    last_stop_sent = now
            elif kind == "chopper":
                link.chopper(act[1])
            elif kind == "strobe":
                strobe.set(act[1])
            elif kind == "voice":
                voice.play(act[1])
            elif kind == "record":
                client.publish(T["record"], json.dumps({"event_id": act[1], "hold_s": act[2]}), qos=1)
            elif kind == "log":
                rec = elog.write(act[1], act[2], now)
                client.publish(T["event"], json.dumps(rec, default=str), qos=1)
                log.info("%s %s", act[1], act[2])

        client.publish(T["aim"], json.dumps(aim_msg), qos=0)
        if now - last_state_pub >= 0.5:
            client.publish(T["state"], json.dumps({
                "t": now, "state": fm.state, "event_id": fm.event_id, "target": fm.target_id,
                "category": fm.target_cat, "bursts": fm.bursts, "water_blocked_by": fm.why,
                "armed": inp.app_armed, "key_on": st.get("rail_water_v", 0) > 9.0,
                "pico": st}), qos=0, retain=True)
            last_state_pub = now
        time.sleep(max(0.0, period - (time.time() - now)))


if __name__ == "__main__":
    main()
