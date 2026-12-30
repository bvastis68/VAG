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

from cmdsign import Nonces, load_key, verify               # noqa: E402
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
        self.approve_t = self.stop_t = self.clear_t = self.test_t = 0.0
        self.approve_mode = "ground"
        self.settings_q: list[dict] = []   # signed "set" requests, applied by the control loop


SETTABLE = {"engage_mode": ("stream", "pulse"), "animal_mode": (True, False)}


def handle_cmd(sh: Shared, raw: str, now: float, key, nonces: Nonces):
    """Apply one turret/cmd message. Returns (cmd, accepted, reason, user) for the event log.
    Caller holds sh.lock."""
    try:
        msg = json.loads(raw)
        if not isinstance(msg, dict):
            raise ValueError
    except ValueError:
        msg = {"cmd": raw.strip().lower()}
    cmd, user = msg.get("cmd"), str(msg.get("user", "?"))[:32]
    if cmd not in ("arm", "disarm", "stop", "approve", "clear", "test", "set"):
        return cmd, False, "unknown_command", user
    ok, why = verify(key, msg, now, nonces)
    if not ok:
        return cmd, False, why, user
    if cmd == "arm":
        sh.app_armed = True
    elif cmd == "disarm":
        sh.app_armed = False
    elif cmd == "stop":
        sh.app_armed, sh.stop_t = False, now
    elif cmd == "approve":
        mode = msg.get("mode", "ground")
        if mode not in ("ground", "soak"):
            return cmd, False, "bad_mode", user
        sh.approve_t, sh.approve_mode = now, mode
    elif cmd == "clear":
        sh.clear_t = now
    elif cmd == "test":
        sh.test_t = now
    elif cmd == "set":
        req = {k: msg[k] for k in SETTABLE if k in msg}
        if not req:
            return cmd, False, "nothing_to_set", user
        sh.settings_q.append(req)
    return cmd, True, why, user


def apply_settings(fm: FireMachine, req: dict):
    """Change engage mode / animal mode. Only while DISARMED or ARMED (never mid-event).
    Returns None if applied, else the refusal reason."""
    from statemachine import ARMED, DISARMED
    if fm.state not in (DISARMED, ARMED):
        return "busy:" + fm.state
    for k, v in req.items():
        if k not in SETTABLE or v not in SETTABLE[k]:
            return f"bad_value:{k}"
    if req.get("engage_mode") == "pulse" and not fm.cfg.chopper_fitted:
        return "chopper_not_fitted"
    for k, v in req.items():
        setattr(fm.cfg, k, v)
    return None


def settings_view(fm: FireMachine) -> dict:
    c = fm.cfg
    return {"engage_mode": c.engage_mode, "animal_mode": c.animal_mode, "chopper_fitted": c.chopper_fitted,
            "test_ms": max(100, min(800, int(c.test_ms))), "human_water": False}


def start_mqtt(cfg, sh: Shared, elog: EventLog, key=None):
    import paho.mqtt.client as mqtt
    m, T = cfg["mqtt"], cfg["mqtt"]["topics"]
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="turret-fire")
    if m.get("username"):
        client.username_pw_set(m["username"], os.environ.get(m.get("password_env", ""), ""))
    nonces = Nonces()
    EVENT_TOPICS = {T[k]: k for k in ("house_person", "house_motion", "house_animal", "door_forced", "glass_break")
                    if k in T}
    subs = [T[k] for k in ("vision", "record_status", "cmd", "family_home", "family_in_yard", "guest_mode",
                           "irrigation_running")] + list(EVENT_TOPICS)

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
            elif topic in EVENT_TOPICS:
                key = EVENT_TOPICS[topic]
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
                if msg.retain:
                    return                     # a retained command is a replay, never act on it
                cmd, ok, why, user = handle_cmd(sh, raw, now, key, nonces)
                elog.write("command" if ok else "command_refused",
                           {"cmd": cmd, "user": user, "auth": why, "source": "mqtt"}, now)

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
    from outputs import Pir, Siren, Strobe, Voice   # noqa: E402

    aim_path = (HERE / cfg["aim_config"]).resolve()
    acfg_all, cam, ball, acfg, calib = load_aim(str(aim_path))
    pan_offset = calib.get("pan_offset_deg", 0.0)
    aimer = Aimer(acfg, cam, ball)
    link = PicoLink(acfg_all["link"]["port"], acfg_all["link"]["baud"])

    known = {f.name for f in fields(FireConfig)}
    fc = {k: (tuple(v) if isinstance(v, list) else v) for k, v in cfg["fire"].items() if k in known}
    fm = FireMachine(FireConfig(**fc))

    runtime = Path(cfg.get("runtime_file", "/home/pi/turret-data/runtime.json"))
    if runtime.exists():                         # app settings survive a restart
        try:
            saved = json.loads(runtime.read_text())
            if apply_settings(fm, {k: v for k, v in saved.items() if k in SETTABLE}) is None:
                fc.update(saved)
        except (ValueError, OSError):
            pass

    elog = EventLog(cfg["log_dir"], cfg.get("device_name", "turret-1"))
    sh = Shared()
    key = load_key(os.environ.get(cfg.get("cmd_key_env", "TURRET_CMD_KEY")))
    if key is None:
        log.warning("no TURRET_CMD_KEY: arm/test/settings from the app are refused (stop/disarm still work)")
    client = start_mqtt(cfg, sh, elog, key)
    T = cfg["mqtt"]["topics"]
    o = cfg["outputs"]
    strobe = Strobe(o["strobe_pin"])
    voice = Voice(o["sound_dir"], o.get("volume_pct", 80))
    siren = Siren(o["siren_pin"], max_on_s=fc.get("siren_max_s", 180)) if o.get("siren_pin") is not None else None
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
        # Owner chose a "ground" warning burst: aim at the ground short of the person, not at them.
        aimer.ground_short_m = fc.get("ground_short_m", 1.5) if (
            fm.state in ("WARNING", "ENGAGE") and sh.approve_mode == "ground") else None
        pan, tilt = aimer.step(now, now - last)
        last = now
        if fm.test_active:                       # test fire: park on the test spot, not on a target
            pan, tilt = fm.test_target()
        link.aim(pan + pan_offset, tilt)
        st = link.poll()
        test_aimed = (fm.test_active and abs(st.get("pan", 1e9) - (pan + pan_offset)) <= 1.0
                      and abs(st.get("tilt", 1e9) - tilt) <= 1.0)

        with sh.lock:
            pending, sh.settings_q = sh.settings_q, []
        for req in pending:
            why = apply_settings(fm, req)
            rec = elog.write("settings" if why is None else "refused",
                             {"what": "settings", "request": req, "why": why, "now": settings_view(fm)}, now)
            client.publish(T["event"], json.dumps(rec, default=str), qos=1)
            if why is None:
                try:
                    runtime.parent.mkdir(parents=True, exist_ok=True)
                    runtime.write_text(json.dumps({k: getattr(fm.cfg, k) for k in SETTABLE}))
                except OSError as e:
                    log.error("could not save settings: %s", e)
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
                         video=dict(sh.video), approve_t=sh.approve_t, approve_mode=sh.approve_mode,
                         stop_t=sh.stop_t,
                         clear_t=sh.clear_t, test_t=sh.test_t, test_aimed=test_aimed)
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
            elif kind == "siren":
                if siren is not None:
                    siren.set(act[1])
            elif kind == "notify":                       # phone push via the app (forced entry)
                client.publish(T["alert"], json.dumps({"t": now, "kind": act[1], "event_id": act[2]}), qos=1)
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
                "forced_entry": fm.forced, "siren": fm.siren_on, "water_mode": fm.water_mode,
                "armed": inp.app_armed, "key_on": st.get("rail_water_v", 0) > 9.0,
                "estop": st.get("rail_motion_v", 0) <= 9.0, "test_active": fm.test_active,
                "video": inp.video, "irrigation_running": inp.irrigation_running,
                "family_home": inp.family_home, "family_in_yard": inp.family_in_yard,
                "guest_mode": inp.guest_mode, "settings": settings_view(fm),
                "pico": st}), qos=0, retain=True)
            last_state_pub = now
        time.sleep(max(0.0, period - (time.time() - now)))


if __name__ == "__main__":
    main()
