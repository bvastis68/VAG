"""Ring Partner API webhook receiver -> MQTT confirmation events for the turret.

Ring's cloud POSTs a signed JSON event here. We verify the signature, drop duplicates and stale events,
keep only the cameras that watch the turret's yard, and publish:

    motion_detected + sub_type human   -> house/person
    motion_detected + sub_type animal  -> house/animal
    any other motion                   -> house/motion

These are CONFIRMATIONS only. Nothing here can start water: the turret still needs its own detection,
the arming key, the app arm, and the Pico's rules (Prompt 6).

VERIFY AT SETUP: field paths and the signature header come from Ring Partner API documentation as reported
in search results (developer.amazon.com/docs/ring/api-documentation.html); they could not be read directly
when this was written. All of them are configurable in ring_webhook.yaml. Run with --log-raw first and
compare a real payload against the config before trusting it.

Run behind an HTTPS tunnel (Cloudflare Tunnel or Nabu Casa); listen on localhost only.
    python3 ring_webhook.py --config ring_webhook.yaml
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import logging
import os
import time
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import yaml

log = logging.getLogger("ring")
MAX_BODY = 64 * 1024


def dig(obj, path):
    """Follow a dotted path ('data.attributes.sub_type') through dicts. None if missing."""
    for part in path.split("."):
        if not isinstance(obj, dict) or part not in obj:
            return None
        obj = obj[part]
    return obj


def first(obj, paths):
    for p in paths:
        v = dig(obj, p)
        if v is not None:
            return v
    return None


def verify_signature(secret: bytes, body: bytes, header_value: str | None) -> bool:
    """HMAC-SHA256 over the raw body. Accepts plain hex, 'sha256=<hex>' or base64."""
    if not secret or not header_value:
        return False
    sig = header_value.strip()
    if sig.lower().startswith("sha256="):
        sig = sig[7:]
    mac = hmac.new(secret, body, hashlib.sha256)
    import base64
    return hmac.compare_digest(sig.lower(), mac.hexdigest()) or \
        hmac.compare_digest(sig, base64.b64encode(mac.digest()).decode())


class Dedup:
    def __init__(self, size=500):
        self.seen: OrderedDict[str, float] = OrderedDict()
        self.size = size

    def check(self, key):
        if key is None:
            return True
        if key in self.seen:
            return False
        self.seen[key] = time.time()
        while len(self.seen) > self.size:
            self.seen.popitem(last=False)
        return True


def classify(cfg, payload, now=None):
    """Return (topic_key or None, info dict, reason). Pure function: unit-tested."""
    now = now or time.time()
    f = cfg["fields"]
    etype = first(payload, f["event_type"])
    sub = first(payload, f["sub_type"])
    device = first(payload, f["device_id"])
    ts = first(payload, f["timestamp"])
    info = {"event_type": etype, "sub_type": sub, "device": device, "source": "ring_partner_api"}

    allow = cfg.get("devices") or {}
    if allow and str(device) not in allow:
        return None, info, "device_not_watching_yard"
    if device is not None and str(device) in allow:
        info["camera"] = allow[str(device)]

    t_evt = None
    if isinstance(ts, (int, float)):
        t_evt = ts / 1000.0 if ts > 1e11 else float(ts)
    elif isinstance(ts, str):
        try:
            from datetime import datetime
            t_evt = datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
        except ValueError:
            t_evt = None
    if t_evt is not None:
        info["t"] = t_evt
        if now - t_evt > cfg.get("max_age_s", 15):
            return None, info, "stale"
    else:
        info["t"] = now

    if etype in cfg["person_event_types"]:
        return "house_person", info, "ok"
    if etype in cfg["motion_event_types"]:
        s = str(sub or "").lower()
        if s in cfg["human_sub_types"]:
            return "house_person", info, "ok"
        if s in cfg["animal_sub_types"]:
            return "house_animal", info, "ok"
        return "house_motion", info, "ok"
    return None, info, "ignored_event_type"


def make_handler(cfg, publish, dedup, secret):
    path_ok = cfg.get("path", "/ring")

    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _reply(self, code):
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_POST(self):
            if self.path.split("?")[0] != path_ok:
                return self._reply(404)
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > MAX_BODY:
                return self._reply(413)
            body = self.rfile.read(n)
            if not verify_signature(secret, body, self.headers.get(cfg["signature_header"])):
                log.warning("bad signature from %s", self.client_address[0])
                return self._reply(401)
            try:
                payload = json.loads(body)
            except ValueError:
                return self._reply(400)
            if cfg.get("log_raw"):
                log.info("raw %s", json.dumps(payload)[:2000])
            if not dedup.check(first(payload, cfg["fields"]["request_id"])):
                return self._reply(200)                    # duplicate retry: acknowledge, ignore
            key, info, why = classify(cfg, payload)
            if key:
                publish(cfg["topics"][key], json.dumps(info))
                log.info("%s %s", key, info)
            else:
                log.info("not used (%s): %s", why, info)
            return self._reply(200)

        def do_GET(self):
            self._reply(404)

    return H


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="ring_webhook.yaml")
    ap.add_argument("--log-raw", action="store_true", help="log each verified payload (setup only)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    cfg = yaml.safe_load(open(args.config))
    cfg["log_raw"] = args.log_raw
    secret = os.environ.get(cfg["secret_env"], "").encode()
    if not secret:
        raise SystemExit(f"set {cfg['secret_env']} (the webhook signing secret from the Ring developer console)")

    import paho.mqtt.client as mqtt
    m = cfg["mqtt"]
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="turret-ring")
    if m.get("username"):
        client.username_pw_set(m["username"], os.environ.get(m.get("password_env", ""), ""))
    client.connect_async(m["host"], m["port"])
    client.loop_start()

    def publish(topic, payload):
        client.publish(topic, payload, qos=1, retain=False)   # events are NEVER retained

    srv = ThreadingHTTPServer((cfg.get("listen", "127.0.0.1"), cfg.get("port", 8787)),
                              make_handler(cfg, publish, Dedup(), secret))
    log.info("listening on %s:%s%s", cfg.get("listen"), cfg.get("port"), cfg.get("path"))
    srv.serve_forever()


if __name__ == "__main__":
    main()
