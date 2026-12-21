"""Minimal Rachio public-API client (personal use) for setup and manual tests.

Day to day, Home Assistant's built-in Rachio integration handles zone status and webhooks; this script is
for finding ids and testing a zone from the command line.

    export RACHIO_API_KEY=...            # Rachio app -> Account settings -> Get API key
    python3 rachio.py info               # lists controllers and zones with their ids
    python3 rachio.py start ZONE_ID 60   # run one zone for 60 s
    python3 rachio.py stop DEVICE_ID     # stop ALL watering on that controller (no per-zone stop exists)

VERIFY AT SETUP: endpoints below are the v1 public API as reported in Rachio community posts and search
results (base https://api.rach.io/1/public, Bearer key); the official reference (rachio.readme.io) could not
be opened when this was written. The API allows roughly 1,700 calls per day: never poll it in a loop.

This script never touches the deterrent valve. The turret's water is controlled only by the Pico.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request

BASE = "https://api.rach.io/1/public"


def call(method, path, body=None):
    key = os.environ.get("RACHIO_API_KEY")
    if not key:
        raise SystemExit("set RACHIO_API_KEY")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        raw = r.read()
        return json.loads(raw) if raw else {}


def info():
    pid = call("GET", "/person/info")["id"]
    person = call("GET", f"/person/{pid}")
    for d in person.get("devices", []):
        print(f"controller {d.get('name')}  id={d.get('id')}  status={d.get('status')}")
        for z in sorted(d.get("zones", []), key=lambda z: z.get("zoneNumber", 0)):
            print(f"   zone {z.get('zoneNumber'):>2} {z.get('name', ''):<24} id={z.get('id')}  "
                  f"enabled={z.get('enabled')}")


def start(zone_id, secs):
    secs = int(secs)
    if not 1 <= secs <= 3 * 3600:
        raise SystemExit("duration must be 1..10800 s")
    call("PUT", "/zone/start", {"id": zone_id, "duration": secs})
    print(f"zone {zone_id} started for {secs} s")


def stop(device_id):
    call("PUT", "/device/stop_water", {"id": device_id})
    print(f"watering stopped on controller {device_id}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["info"]:
        info()
    elif a[:1] == ["start"] and len(a) == 3:
        start(a[1], a[2])
    elif a[:1] == ["stop"] and len(a) == 2:
        stop(a[1])
    else:
        print(__doc__)
