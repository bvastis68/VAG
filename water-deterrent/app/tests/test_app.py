"""Phone app tests: sign-in, lock-out, roles, CSRF guard, signed commands, history, clips, headers."""
import http.client
import json
import os
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "fire"))
import server  # noqa: E402
from auth import Limiter, Sessions, Users  # noqa: E402
from cmdsign import Nonces, verify  # noqa: E402
from eventlog import EventLog  # noqa: E402

KEY_HEX = "11" * 32
PW = "correct horse 1"


@pytest.fixture()
def srv(tmp_path, monkeypatch):
    monkeypatch.setenv("TURRET_CMD_KEY", KEY_HEX)
    (tmp_path / "events").mkdir()
    (tmp_path / "clips").mkdir()
    cfg = {"users_file": str(tmp_path / "users.json"), "log_dir": str(tmp_path / "events"),
           "clips_dir": str(tmp_path / "clips"), "live_path": str(tmp_path / "live.jpg"),
           "secure_cookie": True, "trust_proxy": False, "cmd_key_env": "TURRET_CMD_KEY",
           "mqtt": {"topics": {"state": "turret/state", "event": "turret/event", "cmd": "turret/cmd"}}}
    u = Users(cfg["users_file"])
    u.set("billy", PW, "owner")
    u.set("kathy", PW, "family")
    sent = []
    app = server.App(cfg, publish=lambda t, p: sent.append((t, json.loads(p))))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app))
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield app, httpd.server_address[1], sent, tmp_path
    httpd.shutdown()


def req(port, method, path, body=None, cookie=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    h = {"X-Turret": "1"} if method == "POST" else {}
    if body is not None:
        h["Content-Type"] = "application/json"
    if cookie:
        h["Cookie"] = cookie
    h.update(headers or {})
    c.request(method, path, json.dumps(body) if body is not None else None, h)
    r = c.getresponse()
    data = r.read()
    return r.status, dict(r.getheaders()), data


def login(port, user="billy", pw=PW):
    code, h, _ = req(port, "POST", "/api/login", {"user": user, "password": pw})
    assert code == 200, code
    return h["Set-Cookie"].split(";")[0]


def test_static_public_api_private_and_headers(srv):
    _, port, _, _ = srv
    code, h, body = req(port, "GET", "/")
    assert code == 200 and b"Yard Deterrent" in body
    assert "default-src 'self'" in h["Content-Security-Policy"] and h["X-Frame-Options"] == "DENY"
    for p in ("/api/state", "/api/events", "/live.jpg", "/clips/x.mp4", "/api/stream"):
        assert req(port, "GET", p)[0] == 401, p


def test_login_cookie_flags_and_lockout(srv):
    _, port, _, _ = srv
    code, h, _ = req(port, "POST", "/api/login", {"user": "billy", "password": PW})
    ck = h["Set-Cookie"]
    assert code == 200 and "HttpOnly" in ck and "Secure" in ck and "SameSite=Strict" in ck
    for _ in range(5):
        assert req(port, "POST", "/api/login", {"user": "billy", "password": "nope"})[0] == 401
    assert req(port, "POST", "/api/login", {"user": "billy", "password": PW})[0] == 429   # locked now


def test_csrf_guard(srv):
    _, port, sent, _ = srv
    ck = login(port)
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request("POST", "/api/cmd", json.dumps({"cmd": "stop"}), {"Cookie": ck, "Content-Type": "application/json"})
    assert c.getresponse().status == 403                     # no X-Turret header
    code = req(port, "POST", "/api/cmd", {"cmd": "stop"}, ck, {"Origin": "https://evil.example"})[0]
    assert code == 403 and not sent


def test_stop_unsigned_arm_signed_with_password(srv):
    _, port, sent, _ = srv
    ck = login(port)
    assert req(port, "POST", "/api/cmd", {"cmd": "stop"}, ck)[0] == 200
    assert sent[-1] == ("turret/cmd", {"cmd": "stop", "user": "billy"})        # unsigned on purpose
    assert req(port, "POST", "/api/cmd", {"cmd": "arm", "password": "wrong"}, ck)[0] == 403
    assert req(port, "POST", "/api/cmd", {"cmd": "arm", "password": PW}, ck)[0] == 200
    msg = sent[-1][1]
    ok, why = verify(bytes.fromhex(KEY_HEX), msg, time.time(), Nonces())
    assert ok and why == "signed" and msg["user"] == "billy"


def test_family_role_limits(srv):
    _, port, sent, _ = srv
    ck = login(port, "kathy")
    assert req(port, "POST", "/api/cmd", {"cmd": "stop"}, ck)[0] == 200
    assert req(port, "POST", "/api/cmd", {"cmd": "disarm"}, ck)[0] == 200
    for c in ({"cmd": "arm", "password": PW}, {"cmd": "test", "password": PW}, {"cmd": "set", "animal_mode": False},
              {"cmd": "clear"}):
        assert req(port, "POST", "/api/cmd", c, ck)[0] == 403, c
    assert [m["cmd"] for _, m in sent] == ["stop", "disarm"]


def test_set_validation_and_approve_locked(srv):
    _, port, sent, _ = srv
    ck = login(port)
    assert req(port, "POST", "/api/cmd", {"cmd": "set", "engage_mode": "firehose"}, ck)[0] == 400
    assert req(port, "POST", "/api/cmd", {"cmd": "set"}, ck)[0] == 400
    assert req(port, "POST", "/api/cmd", {"cmd": "set", "animal_mode": False}, ck)[0] == 200
    assert sent[-1][1]["animal_mode"] is False and "sig" in sent[-1][1]
    assert req(port, "POST", "/api/cmd", {"cmd": "approve"}, ck)[0] == 403


def test_no_key_blocks_privileged_but_not_stop(srv, monkeypatch):
    app, port, sent, _ = srv
    app.cmd_key = None
    ck = login(port)
    assert req(port, "POST", "/api/cmd", {"cmd": "arm", "password": PW}, ck)[0] == 503
    assert req(port, "POST", "/api/cmd", {"cmd": "stop"}, ck)[0] == 200


def test_state_from_mqtt_and_offline(srv):
    app, port, _, _ = srv
    ck = login(port)
    view = json.loads(req(port, "GET", "/api/state", cookie=ck)[2])
    assert view["online"] is False and view["turret"] is None
    app.on_mqtt("turret/state", json.dumps({"state": "ARMED", "water_blocked_by": []}).encode())
    view = json.loads(req(port, "GET", "/api/state", cookie=ck)[2])
    assert view["online"] and view["turret"]["state"] == "ARMED" and view["cmd_key"]


def test_history_groups_events_and_serves_clip_with_range(srv):
    _, port, _, tmp = srv
    log = EventLog(tmp / "events")
    t = time.time()
    eid = "20261222-030001-animal"
    log.write("state", {"from": "ARMED", "to": "ANIMAL", "reason": "animal_confirmed:turret+pir", "event_id": eid}, t)
    log.write("burst", {"event_id": eid, "ms": 600, "mode": "stream", "category": "animal"}, t + 1)
    log.write("state", {"from": "ANIMAL", "to": "COOLDOWN", "reason": "animal_left", "event_id": eid}, t + 5)
    log.write("command", {"cmd": "arm", "user": "billy", "auth": "signed"}, t + 6)
    (tmp / "clips" / f"{eid}.mp4").write_bytes(bytes(range(256)) * 4)
    ck = login(port)
    d = json.loads(req(port, "GET", "/api/events", cookie=ck)[2])
    inc = d["incidents"][0]
    assert inc["event_id"] == eid and inc["bursts"] == 1 and inc["outcome"] == "animal_left"
    assert inc["clip"] == f"/clips/{eid}.mp4"
    assert d["activity"][0]["summary"] == "arm by billy"
    code, h, body = req(port, "GET", inc["clip"], cookie=ck, headers={"Range": "bytes=0-99"})
    assert code == 206 and len(body) == 100 and h["Content-Range"] == "bytes 0-99/1024"
    code, _, body = req(port, "GET", inc["clip"], cookie=ck)
    assert code == 200 and len(body) == 1024
    assert req(port, "GET", "/clips/..%2Fusers.json", cookie=ck)[0] == 404
    assert req(port, "GET", "/clips/../users.json", cookie=ck)[0] == 404


def test_live_snapshot(srv):
    _, port, _, tmp = srv
    ck = login(port)
    assert req(port, "GET", "/live.jpg", cookie=ck)[0] == 503
    (tmp / "live.jpg").write_bytes(b"\xff\xd8fakejpeg")
    code, h, body = req(port, "GET", "/live.jpg", cookie=ck)
    assert code == 200 and h["Content-Type"] == "image/jpeg"


def test_logout_and_session_expiry(srv):
    _, port, _, _ = srv
    ck = login(port)
    assert req(port, "POST", "/api/logout", {}, ck)[0] == 200
    assert req(port, "GET", "/api/me", cookie=ck)[0] == 401
    s = Sessions(ttl_s=100, idle_s=10)
    tok = s.create("a", "owner", now=0)
    assert s.get(tok, now=5) and s.get(tok, now=14) and s.get(tok, now=30) is None


def test_users_file_and_limiter(tmp_path):
    u = Users(tmp_path / "u.json")
    with pytest.raises(ValueError):
        u.set("x", "short", "owner")
    with pytest.raises(ValueError):
        u.set("x", PW, "admin")
    u.set("x", PW, "family")
    assert oct(os.stat(tmp_path / "u.json").st_mode & 0o777) == "0o600"
    assert PW not in (tmp_path / "u.json").read_text()
    assert u.verify("x", PW) == "family" and u.verify("x", "nope") is None and u.verify("nobody", PW) is None
    lim = Limiter(max_fail=3, window_s=60, lock_s=60)
    for t in (0, 1, 2):
        lim.fail("k", now=t)
    assert lim.locked("k", now=3) > 0 and lim.locked("k", now=63) == 0


def test_owner_water_controls_when_enabled(srv):
    app, port, sent, _ = srv
    app.cfg["owner_water_controls"] = True
    ck = login(port)
    assert req(port, "POST", "/api/cmd", {"cmd": "approve", "mode": "hose", "password": PW}, ck)[0] == 400
    assert req(port, "POST", "/api/cmd", {"cmd": "approve", "mode": "soak", "password": "wrong"}, ck)[0] == 403
    assert req(port, "POST", "/api/cmd", {"cmd": "approve", "mode": "ground", "password": PW}, ck)[0] == 200
    m = sent[-1][1]
    assert m["cmd"] == "approve" and m["mode"] == "ground" and "sig" in m
