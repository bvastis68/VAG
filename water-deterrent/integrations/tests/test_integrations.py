"""Tests: Ring webhook verification/classification, and HA package <-> turret topic consistency."""
import hashlib
import hmac
import io
import json
import re
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ring_webhook as rw  # noqa: E402

CFG = yaml.safe_load(open(ROOT / "ring_webhook.yaml"))
CFG["devices"] = {"cam-back": "backyard"}
SECRET = b"s3cret"


def payload(sub="human", device="cam-back", t=None, etype="motion_detected", rid="r1"):
    t = time.time() if t is None else t
    return {"meta": {"request_id": rid},
            "data": {"type": etype, "attributes": {"sub_type": sub, "device_id": device,
                                                   "created_at": t}}}


# ---------------------------------------------------------------- signature
def test_signature_hex_prefixed_base64_and_bad():
    body = b'{"x":1}'
    mac = hmac.new(SECRET, body, hashlib.sha256)
    import base64
    assert rw.verify_signature(SECRET, body, mac.hexdigest())
    assert rw.verify_signature(SECRET, body, "sha256=" + mac.hexdigest())
    assert rw.verify_signature(SECRET, body, base64.b64encode(mac.digest()).decode())
    assert not rw.verify_signature(SECRET, body, "deadbeef")
    assert not rw.verify_signature(SECRET, body + b" ", mac.hexdigest())
    assert not rw.verify_signature(b"", body, mac.hexdigest())
    assert not rw.verify_signature(SECRET, body, None)


# ---------------------------------------------------------------- classification
def test_human_animal_other():
    assert rw.classify(CFG, payload("human"))[0] == "house_person"
    assert rw.classify(CFG, payload("animal"))[0] == "house_animal"
    assert rw.classify(CFG, payload("vehicle"))[0] == "house_motion"
    assert rw.classify(CFG, payload(None))[0] == "house_motion"


def test_other_cameras_and_stale_events_ignored():
    assert rw.classify(CFG, payload(device="cam-front"))[2] == "device_not_watching_yard"
    assert rw.classify(CFG, payload(t=time.time() - 120))[2] == "stale"
    assert rw.classify(CFG, payload(t=(time.time() - 3) * 1000))[0] == "house_person"   # ms timestamps
    assert rw.classify(CFG, payload(etype="doorbell_pressed"))[2] == "ignored_event_type"


def test_dedup():
    d = rw.Dedup(size=3)
    assert d.check("a") and not d.check("a")
    for k in "bcd":
        d.check(k)
    assert d.check("a")                    # evicted after 3 newer ids


def test_http_handler_end_to_end():
    sent = []
    H = rw.make_handler(dict(CFG, path="/ring"), lambda t, p: sent.append((t, json.loads(p))),
                        rw.Dedup(), SECRET)

    def post(body, sig):
        h = H.__new__(H)
        h.path = "/ring"
        h.headers = {"Content-Length": str(len(body)), "X-Signature": sig}
        h.rfile = io.BytesIO(body)
        h.client_address = ("127.0.0.1", 0)
        codes = []
        h.send_response = codes.append
        h.send_header = lambda *a: None
        h.end_headers = lambda: None
        h.do_POST()
        return codes[0]

    body = json.dumps(payload("human", rid="x1")).encode()
    good = hmac.new(SECRET, body, hashlib.sha256).hexdigest()
    assert post(body, "bad") == 401 and not sent
    assert post(body, good) == 200 and sent[-1][0] == "house/person"
    assert post(body, good) == 200 and len(sent) == 1          # retry dropped


# ---------------------------------------------------------------- HA package consistency
class Loader(yaml.SafeLoader):
    pass


Loader.add_constructor("!secret", lambda l, n: "secret")
Loader.add_constructor("!include_dir_named", lambda l, n: {})


def test_ha_package_topics_match_turret():
    pkg = yaml.load(open(ROOT / "homeassistant" / "turret.yaml"), Loader=Loader)
    fire = yaml.safe_load(open(ROOT.parent / "fire" / "config.yaml"))["mqtt"]["topics"]
    text = (ROOT / "homeassistant" / "turret.yaml").read_text()
    published = set(re.findall(r"topic:\s*(house/[a-z_]+|turret/[a-z_]+)", text))
    turret_listens = set(fire.values())
    assert published - {"turret/state", "turret/event"} <= turret_listens, published - turret_listens
    for key in ("house_person", "house_motion", "house_animal", "family_home", "family_in_yard",
                "guest_mode", "irrigation_running", "cmd"):
        assert fire[key] in published, key
    autos = {a["id"]: a for a in pkg["automation"]}
    assert all(a["actions"][0]["data"].get("retain") is not True
               for k, a in autos.items() if k.startswith("turret_ring") or k == "turret_onvif_person")
    flags = autos["turret_publish_flags"]["actions"]
    assert all(a["data"]["retain"] is True for a in flags)


def test_ring_topics_match_turret():
    fire = yaml.safe_load(open(ROOT.parent / "fire" / "config.yaml"))["mqtt"]["topics"]
    for k, v in CFG["topics"].items():
        assert fire[k] == v
