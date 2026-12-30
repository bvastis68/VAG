"""Phone control app for the water deterrent (Prompt 8). Python standard library only.

    python3 server.py --config config.yaml

Listens on 127.0.0.1 only. Your iPhone reaches it through Tailscale (`tailscale serve`), which adds HTTPS,
at home on Wi-Fi and away. Nothing is opened to the internet. See outputs/08-phone-app.md.

What it does:
  - sign-in (owner / family), lock-out after 5 wrong passwords
  - live view (annotated camera frames from the vision service, RAM only)
  - state: what the turret is doing and why water is blocked, pushed live (Server-Sent Events)
  - arm / disarm, stream vs pulse, animal mode, test fire, clear fault, STOP
  - event history from the tamper-evident log, with the video clip of each event

The app never drives the valve. It sends commands on MQTT; the turret's state machine and the Pico decide.
Arm, test fire, settings and clear-fault are signed (fire/cmdsign.py) so only this app can send them.
"""
from __future__ import annotations

import argparse
import json
import logging
import mimetypes
import os
import re
import sys
import threading
import time
from collections import deque
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "fire"))
from cmdsign import load_key, sign          # noqa: E402

from auth import Limiter, Sessions, Users   # noqa: E402

log = logging.getLogger("app")

COOKIE = "turret_session"
STATIC = {"/": "index.html", "/index.html": "index.html", "/app.js": "app.js", "/style.css": "style.css",
          "/manifest.webmanifest": "manifest.webmanifest", "/icon.svg": "icon.svg",
          "/icon-180.png": "icon-180.png"}
CLIP_RE = re.compile(r"^/clips/([A-Za-z0-9_-]{1,64})\.mp4$")
# Who may do what. "pw" = must re-type the password (second confirmation for anything that can wet someone).
RULES = {
    "stop":    {"roles": ("owner", "family"), "pw": False, "signed": False},
    "disarm":  {"roles": ("owner", "family"), "pw": False, "signed": False},
    "arm":     {"roles": ("owner",), "pw": True, "signed": True},
    "test":    {"roles": ("owner",), "pw": True, "signed": True},
    "set":     {"roles": ("owner",), "pw": False, "signed": True},
    "clear":   {"roles": ("owner",), "pw": False, "signed": True},
    # Owner's choice during a forced entry: one tap = one burst. Off unless owner_water_controls is true in
    # app/config.yaml, and the turret has its own two locks (fire/statemachine.py HUMAN_WATER_BUILD + config).
    "approve": {"roles": ("owner",), "pw": True, "signed": True},
}
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; media-src 'self'; "
                               "frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


# ---------------------------------------------------------------- event history
def read_records(log_dir: Path, limit: int = 2000) -> list[dict]:
    """Newest-last list of up to `limit` log records across the monthly files."""
    out: list[dict] = []
    for f in sorted(Path(log_dir).glob("events-*.jsonl"), reverse=True):
        lines = f.read_text().splitlines()
        recs = []
        for line in lines:
            try:
                recs.append(json.loads(line))
            except ValueError:
                continue
        out = recs + out
        if len(out) >= limit:
            break
    return out[-limit:]


def summarize(records: list[dict], clips_dir: Path, limit: int = 50) -> dict:
    """Group records into incidents (one per event_id) plus a flat activity list."""
    incidents: dict[str, dict] = {}
    activity = []
    for r in records:
        d = r.get("data") or {}
        eid = d.get("event_id")
        k = r.get("kind")
        if eid:
            inc = incidents.setdefault(eid, {"event_id": eid, "t": r["t"], "kind": eid.rsplit("-", 1)[-1],
                                             "bursts": 0, "steps": [], "outcome": None})
            if k == "state":
                inc["steps"].append({"t": r["t"], "to": d.get("to"), "reason": d.get("reason")})
                inc["outcome"] = d.get("reason")
            elif k in ("burst", "test_fire"):
                inc["bursts"] += 1
            elif k == "refused":
                inc["outcome"] = "refused: " + str(d.get("why"))
            elif k == "test_requested":
                inc["outcome"] = "requested"
            if k == "test_fire":
                inc["outcome"] = f"fired {d.get('ms')} ms"
        if k in ("state", "burst", "test_fire", "refused", "command", "command_refused", "settings", "boot"):
            activity.append({"t": r["t"], "kind": k, "summary": _one_line(k, d)})
    inc_list = sorted(incidents.values(), key=lambda x: x["t"], reverse=True)[:limit]
    for inc in inc_list:
        inc["clip"] = f"/clips/{inc['event_id']}.mp4" if (Path(clips_dir) / f"{inc['event_id']}.mp4").exists() \
            else None
    return {"incidents": inc_list, "activity": list(reversed(activity))[:150]}


def _one_line(kind, d):
    if kind == "state":
        return f"{d.get('from')} → {d.get('to')} ({d.get('reason')})"
    if kind == "burst":
        return f"water {d.get('ms')} ms, {d.get('mode')}, {d.get('category')}"
    if kind == "test_fire":
        return f"test fire {d.get('ms')} ms"
    if kind in ("command", "command_refused"):
        ok = "" if kind == "command" else f" REFUSED ({d.get('auth')})"
        return f"{d.get('cmd')} by {d.get('user')}{ok}"
    if kind == "settings":
        return "settings " + json.dumps(d.get("request"))
    if kind == "refused":
        return f"{d.get('what')} refused: {d.get('why')}"
    return kind


# ---------------------------------------------------------------- app state
class App:
    def __init__(self, cfg: dict, publish=None):
        self.cfg = cfg
        self.users = Users(cfg["users_file"])
        self.sessions = Sessions(cfg.get("session_ttl_h", 12) * 3600, cfg.get("session_idle_min", 60) * 60)
        self.limiter = Limiter()
        self.cmd_key = load_key(os.environ.get(cfg.get("cmd_key_env", "TURRET_CMD_KEY")))
        self.publish = publish or (lambda topic, payload: None)
        self.cond = threading.Condition()
        self.state: dict | None = None
        self.state_rx = 0.0
        self.events: deque = deque(maxlen=100)
        self.event_seq = 0
        self.streams = threading.BoundedSemaphore(cfg.get("max_streams", 6))

    # MQTT -> app
    def on_mqtt(self, topic: str, payload: bytes):
        T = self.cfg["mqtt"]["topics"]
        try:
            msg = json.loads(payload)
        except ValueError:
            return
        with self.cond:
            if topic == T["state"]:
                self.state, self.state_rx = msg, time.time()
            elif topic == T["event"]:
                self.event_seq += 1
                self.events.append((self.event_seq, msg))
            self.cond.notify_all()

    def state_view(self, now=None):
        now = now or time.time()
        with self.cond:
            st = self.state
            age = now - self.state_rx if st else None
        return {"turret": st, "age_s": None if age is None else round(age, 1),
                "online": age is not None and age < self.cfg.get("offline_after_s", 5),
                "cmd_key": self.cmd_key is not None,
                "owner_water": bool(self.cfg.get("owner_water_controls", False))}

    # app -> turret
    def command(self, sess: dict, body: dict) -> tuple[int, dict]:
        cmd = body.get("cmd")
        rule = RULES.get(cmd)
        if cmd == "approve":
            if not self.cfg.get("owner_water_controls", False):
                return 403, {"error": "Water controls are turned off (owner_water_controls in app/config.yaml)."}
            if body.get("mode") not in ("ground", "soak"):
                return 400, {"error": "mode must be ground or soak"}
        if rule is None:
            return 400, {"error": "unknown command"}
        if sess["role"] not in rule["roles"]:
            return 403, {"error": f"{sess['role']} accounts cannot {cmd}"}
        if rule["pw"]:
            key = "user:" + sess["user"]
            if self.limiter.locked(key):
                return 429, {"error": "too many wrong passwords, try again later"}
            if self.users.verify(sess["user"], str(body.get("password", ""))) is None:
                self.limiter.fail(key)
                log.warning("command %s: wrong password for %s", cmd, sess["user"])
                return 403, {"error": "wrong password"}
            self.limiter.ok(key)
        msg = {"cmd": cmd, "user": sess["user"]}
        if cmd == "approve":
            msg["mode"] = body["mode"]
        if cmd == "set":
            for k, allowed in (("engage_mode", ("stream", "pulse")), ("animal_mode", (True, False))):
                if k in body:
                    if body[k] not in allowed:
                        return 400, {"error": f"bad {k}"}
                    msg[k] = body[k]
            if len(msg) == 2:
                return 400, {"error": "nothing to set"}
        if rule["signed"]:
            if self.cmd_key is None:
                return 503, {"error": "TURRET_CMD_KEY is not set on the app"}
            msg = sign(self.cmd_key, msg)
        self.publish(self.cfg["mqtt"]["topics"]["cmd"], json.dumps(msg))
        log.info("command %s by %s", cmd, sess["user"])
        return 200, {"ok": True, "sent": cmd}


# ---------------------------------------------------------------- HTTP
def make_handler(app: App):
    cfg = app.cfg
    static_dir = HERE / "static"
    secure = cfg.get("secure_cookie", True)

    class H(BaseHTTPRequestHandler):
        server_version = "turret-app"
        sys_version = ""
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *a):
            log.debug("%s " + fmt, self.client(), *a)

        # ---- helpers
        def client(self):
            if cfg.get("trust_proxy", True):
                fwd = self.headers.get("X-Forwarded-For")
                if fwd:
                    return fwd.split(",")[-1].strip()
            return self.client_address[0]

        def send(self, code, body=b"", ctype="application/json", headers=None):
            if isinstance(body, (dict, list)):
                body = json.dumps(body).encode()
            elif isinstance(body, str):
                body = body.encode()
            self.send_response(code)
            for k, v in SECURITY_HEADERS.items():
                self.send_header(k, v)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            if ctype == "application/json":
                self.send_header("Cache-Control", "no-store")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def token(self):
            c = cookies.SimpleCookie()
            try:
                c.load(self.headers.get("Cookie", ""))
            except cookies.CookieError:
                return None
            return c[COOKIE].value if COOKIE in c else None

        def session(self):
            return app.sessions.get(self.token())

        def body(self):
            """Read the whole request body first, even if we will reject it: leftover bytes would be read as
            the next request on a kept-alive connection."""
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if n < 0 or n > 8192:
                self.close_connection = True
                raise ValueError("bad length")
            raw = self.rfile.read(n) if n else b""
            data = json.loads(raw or b"{}")
            if not isinstance(data, dict):
                raise ValueError("not an object")
            return data

        def same_origin(self):
            """CSRF guard: our own JS always sends X-Turret: 1, which other sites can't add without CORS."""
            if self.headers.get("X-Turret") != "1":
                return False
            origin = self.headers.get("Origin")
            host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host", "")
            return origin is None or urlparse(origin).netloc == host

        def cookie(self, value, max_age):
            attrs = f"{COOKIE}={value}; Path=/; HttpOnly; SameSite=Strict; Max-Age={max_age}"
            return attrs + ("; Secure" if secure else "")

        # ---- routes
        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            path = urlparse(self.path).path
            if path in STATIC:
                f = static_dir / STATIC[path]
                if not f.exists():
                    return self.send(404, {"error": "not found"})
                ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
                if f.suffix == ".webmanifest":
                    ctype = "application/manifest+json"
                return self.send(200, f.read_bytes(), ctype, {"Cache-Control": "no-cache"})
            sess = self.session()
            if sess is None:
                return self.send(401, {"error": "sign in"})
            if path == "/api/me":
                return self.send(200, {"user": sess["user"], "role": sess["role"]})
            if path == "/api/state":
                return self.send(200, app.state_view())
            if path == "/api/events":
                q = parse_qs(urlparse(self.path).query)
                limit = max(1, min(200, int((q.get("limit") or ["50"])[0])))
                return self.send(200, summarize(read_records(Path(cfg["log_dir"])), Path(cfg["clips_dir"]),
                                                limit))
            if path == "/api/stream":
                return self.sse()
            if path == "/live.jpg":
                return self.snapshot()
            if path == "/live.mjpg":
                return self.mjpeg()
            m = CLIP_RE.match(path)
            if m:
                return self.clip(Path(cfg["clips_dir"]) / f"{m.group(1)}.mp4")
            return self.send(404, {"error": "not found"})

        def do_POST(self):
            path = urlparse(self.path).path
            try:
                body = self.body()
            except (ValueError, json.JSONDecodeError):
                return self.send(400, {"error": "bad request"})
            if not self.same_origin():
                return self.send(403, {"error": "bad origin"})
            if path == "/api/login":
                return self.login(body)
            if path == "/api/logout":
                app.sessions.drop(self.token())
                return self.send(200, {"ok": True}, headers={"Set-Cookie": self.cookie("", 0)})
            sess = self.session()
            if sess is None:
                return self.send(401, {"error": "sign in"})
            if path == "/api/cmd":
                code, out = app.command(sess, body)
                return self.send(code, out)
            return self.send(404, {"error": "not found"})

        def login(self, body):
            user, pw = str(body.get("user", ""))[:64], str(body.get("password", ""))[:256]
            keys = ("user:" + user, "ip:" + self.client())
            wait = max(app.limiter.locked(k) for k in keys)
            if wait:
                return self.send(429, {"error": f"locked, try again in {int(wait // 60) + 1} min"})
            role = app.users.verify(user, pw)
            if role is None:
                for k in keys:
                    app.limiter.fail(k)
                log.warning("failed sign-in for %r from %s", user, self.client())
                return self.send(401, {"error": "wrong user or password"})
            for k in keys:
                app.limiter.ok(k)
            tok = app.sessions.create(user, role)
            log.info("sign-in %s (%s) from %s", user, role, self.client())
            return self.send(200, {"user": user, "role": role},
                             headers={"Set-Cookie": self.cookie(tok, int(app.sessions.ttl))})

        # ---- long-lived responses (bounded so they can't eat every thread)
        def sse(self):
            if not app.streams.acquire(blocking=False):
                return self.send(503, {"error": "too many open views"})
            try:
                self.send_response(200)
                for k, v in SECURITY_HEADERS.items():
                    self.send_header(k, v)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = True
                with app.cond:
                    seq = app.event_seq
                end = time.time() + cfg.get("stream_max_s", 300)       # browser reconnects by itself
                last_state = 0.0
                while time.time() < end and self.session() is not None:
                    with app.cond:
                        app.cond.wait(timeout=1.0)
                        new = [m for s, m in app.events if s > seq]
                        seq = app.event_seq
                    out = ""
                    for m in new:
                        out += "event: log\ndata: " + json.dumps(m, default=str) + "\n\n"
                    if time.time() - last_state >= 1.0:
                        out += "event: state\ndata: " + json.dumps(app.state_view(), default=str) + "\n\n"
                        last_state = time.time()
                    if out:
                        self.wfile.write(out.encode())
                        self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                app.streams.release()

        def snapshot(self):
            p = Path(cfg["live_path"])
            try:
                if time.time() - p.stat().st_mtime > 5:
                    return self.send(503, {"error": "camera not updating"})
                return self.send(200, p.read_bytes(), "image/jpeg", {"Cache-Control": "no-store"})
            except OSError:
                return self.send(503, {"error": "no live view"})

        def mjpeg(self):
            if not app.streams.acquire(blocking=False):
                return self.send(503, {"error": "too many open views"})
            p = Path(cfg["live_path"])
            try:
                self.send_response(200)
                for k, v in SECURITY_HEADERS.items():
                    self.send_header(k, v)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = True
                end = time.time() + cfg.get("live_max_s", 600)        # 10 min, then the app asks again
                last = 0.0
                while time.time() < end and self.session() is not None:
                    try:
                        mt = p.stat().st_mtime
                        if mt != last and time.time() - mt < 5:
                            jpg = p.read_bytes()
                            self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                             + str(len(jpg)).encode() + b"\r\n\r\n" + jpg + b"\r\n")
                            self.wfile.flush()
                            last = mt
                    except OSError:
                        pass
                    time.sleep(0.1)
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                app.streams.release()

        def clip(self, f: Path):
            """MP4 with HTTP Range support (iPhone Safari won't play video without it)."""
            if not f.is_file():
                return self.send(404, {"error": "no clip"})
            size = f.stat().st_size
            rng = self.headers.get("Range")
            start, end = 0, size - 1
            m = re.match(r"bytes=(\d*)-(\d*)$", rng or "")
            if rng and m and (m.group(1) or m.group(2)):
                if m.group(1):
                    start = int(m.group(1))
                    end = int(m.group(2)) if m.group(2) else size - 1
                else:
                    start = max(0, size - int(m.group(2)))
                end = min(end, size - 1)
                if start > end:
                    return self.send(416, b"", "video/mp4", {"Content-Range": f"bytes */{size}"})
            elif rng:
                return self.send(416, b"", "video/mp4", {"Content-Range": f"bytes */{size}"})
            length = end - start + 1
            self.send_response(206 if rng else 200)
            for k, v in SECURITY_HEADERS.items():
                self.send_header(k, v)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "private, max-age=3600")
            if rng:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            if self.command == "HEAD":
                return
            with open(f, "rb") as fh:
                fh.seek(start)
                left = length
                while left > 0:
                    chunk = fh.read(min(65536, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)

    return H


def start_mqtt(cfg, app: App):
    import paho.mqtt.client as mqtt
    m, T = cfg["mqtt"], cfg["mqtt"]["topics"]
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="turret-app")
    if m.get("username"):
        client.username_pw_set(m["username"], os.environ.get(m.get("password_env", ""), ""))
    client.on_connect = lambda c, u, f, rc, p=None: [c.subscribe(T[k], qos=1) for k in ("state", "event")]
    client.on_message = lambda c, u, msg: app.on_mqtt(msg.topic, msg.payload)
    client.connect_async(m["host"], m["port"])
    client.loop_start()
    return client


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(HERE / "config.yaml"))
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    cfg = yaml.safe_load(open(args.config))
    app = App(cfg)
    if not app.users.load():
        log.error("no users yet: run  python3 manage.py adduser <name> --role owner")
    if app.cmd_key is None:
        log.warning("TURRET_CMD_KEY missing: arm / test / settings disabled in the app")
    client = start_mqtt(cfg, app)
    app.publish = lambda topic, payload: client.publish(topic, payload, qos=1, retain=False)
    srv = ThreadingHTTPServer((cfg.get("host", "127.0.0.1"), cfg.get("port", 8080)), make_handler(app))
    srv.daemon_threads = True
    log.info("listening on http://%s:%s", *srv.server_address[:2])
    srv.serve_forever()


if __name__ == "__main__":
    main()
