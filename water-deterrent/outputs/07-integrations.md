# Prompt 7: Camera and irrigation integrations (Ring, Rachio, RTSP/ONVIF via Home Assistant)

Status: draft v0.1. Code in `integrations/` (Ring webhook receiver, Rachio client, Home Assistant package,
Frigate example, nightly backup). Small change to `fire/` (irrigation flag, stale-event rejection).
7 integration tests and 24 fire tests pass.

> **Verification note.** This session could not open Ring's or Rachio's official documentation pages
> (blocked by the network). API details below come from search results and community sources. Each one is
> marked **verify at setup** and is configurable, not hard-coded. Sources are listed at the end.

---

## Part A. Plain English

1. **What the house cameras are for.** They supply the **second confirmation** from Prompt 6. The turret
   still needs its own camera to agree, plus the arming key, the app arm and the Pico's water rules. A
   house camera on its own can never start water.
2. **Best to worst source for "a person is in the back yard":**
   1. **A local camera (RTSP/ONVIF) with Frigate:** detection on your own network, about 1 second, no cloud.
      **Recommended.**
   2. **Ring through Ring's official Partner API:** Ring's cloud tells you "motion, human". It's official,
      but it goes through the internet (seconds of delay) and needs a public web address.
   3. **Ring through Home Assistant's built-in Ring integration:** easy, but it only reports "motion", not
      person vs animal, and it uses an unofficial library. Good enough to confirm an animal, not a person.
3. **Rachio** is used three ways:
   1. **Mainly as a "do not fire" signal:** while a sprinkler zone runs, mainline pressure drops, the stream
      falls short and the aim model is wrong. So the turret blocks water.
   2. **Optional "sprinkler scare"** for animals when the turret is off: one lawn zone for 1 minute at
      night. It's off by default and never triggered by people.
   3. **Never** to fire the deterrent itself. Rachio goes through the cloud, takes seconds, and can't
      enforce a 2-second burst cap or an instant cut-off.
4. **Eufy and myQ have no official API.** Eufy works only through unofficial community add-ons. Chamberlain
   blocked third-party myQ access in late 2023, and Home Assistant removed its myQ integration. Neither
   belongs in a safety chain.
5. **Home Assistant is the hub.** It tells the turret who is home, whether guests are over and whether
   sprinklers are running. It sends you phone alerts with a **STOP** button, and it backs up clips every
   night.

---

## Part B. Architecture

```
 Ring cloud ──signed webhook──► ring_webhook.py ─┐                 ┌──► house/person   (not retained, has "t")
 RTSP/ONVIF cam ─► Frigate ─► frigate/events ────┤                 ├──► house/animal
 Ring (HA integration) ─► event entity ──────────┼─► MQTT broker ──┼──► house/motion
 Phones (Companion app, BLE) ─► HA presence ─────┤   (Mosquitto)   ├──► house/family_home, family_in_yard,
 Rachio ─► HA Rachio integration (zone switches) ┘                 │    guest_mode, irrigation_running (retained)
                                                                   └──► turret (fire/main.py)
 turret ─► turret/state, turret/event ─► HA ─► phone notification [STOP] [Disarm] ─► turret/cmd
```

### B1. Confirmation sources

| Source | What it reports | Typical delay | Counts as | Official API? |
|---|---|---|---|---|
| Frigate on an RTSP camera | person / cat / dog / bird | ~0.5–1 s (estimate) | person, animal | Open standards (RTSP/ONVIF) |
| ONVIF camera's own AI | person (if the camera supports it) | ~1 s | person | ONVIF Profile S/T events |
| Ring Partner API webhook | `motion_detected`, `sub_type` human / animal / … | Seconds (cloud) | person, animal, motion | Yes (Ring Partner API) |
| Ring via HA integration | motion / ding | Seconds (cloud) | motion only | No (community library) |
| PIR on the post | movement | Instant | motion (animals) | n/a |

**Safety rules built into the turret (fire/main.py):**
1. A house event only counts if it happened in the last 15 s. The confirmation window is 10 s.
2. A **retained** MQTT message (a broker replay) never counts.
3. Only the cameras you list count. A person at the front door must never confirm a detection in the back
   yard.

---

## Part C. Exact Home Assistant setup

**C1. Base** (one time, ~30 min). Assumes Home Assistant OS on a Pi, a mini PC or a VM.
1. Settings → Add-ons → Add-on store → **Mosquitto broker** → Install → Start → enable *Start on boot*.
2. Settings → People → Users → add users `turret`, `ring` and `frigate` (MQTT logins). Use long random
   passwords.
3. Settings → Devices & services → Add integration → **MQTT** → accept the discovered Mosquitto broker.
4. On the turret Pi, put the `turret` password in `/etc/turret/secrets.env` as
   `TURRET_MQTT_PASSWORD=...` (`sudo chmod 600`). Set `mqtt.host` to the Home Assistant IP in
   `vision/config.yaml`, `fire/config.yaml` and `integrations/ring_webhook.yaml`.
5. Install the **Home Assistant Companion app** on each family phone and turn on location. Each person
   then appears as `person.<name>`.
6. Optional, for "family in yard": install **Bermuda BLE Trilateration** through HACS. Place one or two
   ESPHome BLE proxies (≈ C$15 each, estimate) near the yard. Each phone or tag gets an area sensor.

**C2. The turret package**
1. In `/config/configuration.yaml` add:
   ```yaml
   homeassistant:
     packages: !include_dir_named packages
   ```
2. Copy `integrations/homeassistant/turret.yaml` to `/config/packages/turret.yaml`.
3. Replace every `REPLACE_…` entity id with yours (Settings → Entities, search "backyard", "rachio",
   "area").
4. Developer tools → YAML → *Check configuration* → *Restart*.
5. Check: Developer tools → MQTT → listen to `house/#`. Walk into the yard: `house/person` (Frigate) or
   `house/motion` (Ring) appears within seconds.

**C3. What the package creates**

| Item | Purpose |
|---|---|
| `binary_sensor.turret_family_home` | Any `person.*` home → retained `house/family_home` (unknown counts as home) |
| `binary_sensor.turret_family_in_yard` | BLE area = Backyard → `house/family_in_yard` |
| `binary_sensor.irrigation_running` | Any Rachio zone on the mainline running → `house/irrigation_running` |
| `input_boolean.turret_guest_mode` | Party / guests: no water, no warnings |
| `sensor.turret_state` | Live state, why water is blocked, budget left. Goes "unavailable" if the turret is silent for 10 s |
| `script.turret_disarm / stop` | Buttons for dashboards. Arming is phone-app only (signed, Prompt 8) |
| Automation: Ring motion → `house/motion` | Ring HA integration event entity |
| Automation: Frigate → `house/person` / `house/animal` | Local RTSP camera detection |
| Automation: ONVIF person → `house/person` | Camera's own AI |
| Automation: flags every 5 min + on change | Retained presence/guest/irrigation flags |
| Automation: alerts | WARNING / ANIMAL / FAULT → phone with **STOP** and **Disarm** buttons |
| Automation: sprinkler scare | Optional, off by default, animals only, 22:00–05:30, once per 15 min |

**C4. Lock down the broker.** Add an ACL so each login can only do its own job. Mosquitto add-on →
Configuration → `customize: active: true, folder: mosquitto`, then create `/share/mosquitto/acl.conf`:
```
user turret
topic readwrite turret/#
topic read house/#

user turret_app
topic read turret/state
topic read turret/event
topic write turret/cmd

user ring
topic write house/person
topic write house/animal
topic write house/motion

user frigate
topic readwrite frigate/#

user homeassistant
topic readwrite #
```
Without this, any device on your network with the MQTT password could send `{"cmd":"arm"}`. Prompt 8 adds
signed commands from the phone app.

---

## Part D. Ring

**D1. Option 1: Home Assistant Ring integration** (easiest; motion only)
1. Settings → Devices & services → Add integration → **Ring** → sign in (2-factor code).
2. Each camera gets an **event** entity (for example `event.backyard_motion`). Put that id in the
   package's Ring automation.
3. Limits: it reports motion, not person vs animal, so the turret uses it as `house/motion`. That's enough
   for animal events and never enough for a person WARNING. The integration uses a community library, not
   an official API, so it can break when Ring changes things.

**D2. Option 2: Ring Partner API** (official; person classification)
1. Ring publishes an official developer program (developer.ring.com, documentation on
   developer.amazon.com/docs/ring). **Verify at setup:** whether an individual homeowner can get access, or
   only approved partners/apps, and the current terms on automated responses.
2. Reported behaviour: webhooks carry a `motion_detected` event with a `sub_type` such as `human` or
   `animal` (the history filter is written `motion.human`). Payloads are signed with HMAC-SHA256 in an
   `X-Signature` header and carry a `meta.request_id` for de-duplicating retries.
3. Run `integrations/ring_webhook.py` on the Home Assistant box or the turret Pi. It listens on
   localhost only.
4. Publish it to the internet through **Cloudflare Tunnel** (free) or **Nabu Casa** (≈ US$65/yr, estimate),
   giving a URL like `https://ring.example.com/ring`. Register that URL in the Ring developer console.
5. Put the signing secret and the `ring` MQTT password in `/etc/turret/secrets.env` as
   `RING_WEBHOOK_SECRET=...` and `RING_MQTT_PASSWORD=...`.
6. **First run:** `python3 ring_webhook.py --log-raw`. Walk past the camera, compare the logged payload
   with the `fields:` paths in `ring_webhook.yaml`, fix any that differ, then remove `--log-raw`.
7. Put the back-yard camera's device id under `devices:`. Every other camera is ignored.
8. Install the service: `sudo cp integrations/turret-ring.service /etc/systemd/system/ && sudo systemctl
   enable --now turret-ring`.

What the receiver does (tested): rejects bad signatures (401) and oversize bodies, ignores duplicate retries
and events older than 15 s, ignores cameras not on the list, and never publishes retained messages.

**D3. Ring has no RTSP stream.** Ring cameras can't feed Frigate directly. If you want local person
detection, add one RTSP camera (Part F).

---

## Part E. Rachio

**E1. Home Assistant (day to day)**
1. Rachio app → Account settings → **Get API key** (copy it).
2. Settings → Devices & services → Add integration → **Rachio** → paste the key. Each zone becomes a
   `switch.*`. Status updates arrive by webhook through Home Assistant Cloud or a public URL. Without one
   it can only poll, and Rachio's daily call limit (~1,700 reported) makes polling slow.
3. List the zones on the turret's mainline in the package's `binary_sensor.irrigation_running`.

**E2. Command line (setup and tests)**, `integrations/rachio.py`:
```
export RACHIO_API_KEY=...
python3 rachio.py info                # controllers, zones and ids
python3 rachio.py start <ZONE_ID> 60  # one zone for 60 s
python3 rachio.py stop <DEVICE_ID>    # stops ALL zones on that controller (no per-zone stop)
```
**Verify at setup** (community-sourced): base `https://api.rach.io/1/public`, `Authorization: Bearer
<key>`, `PUT /zone/start {"id","duration"}`, `PUT /device/stop_water {"id"}`. Webhooks are limited to about
10 per resource, and re-registering from another tool can wipe existing ones. Let Home Assistant own them.

**E3. Product version (pop-up head on the mainline).** The deterrent valve is **not** a Rachio zone. It's
wired to the Pico, after the backflow preventer and its own arrestor. If your system has a Rachio-controlled
master valve or pump-start relay, the deterrent can't open it. Either leave the master valve open (normally
open) or add a second relay the Pico controls. That's a Prompt 9 test item.

The `rachio.start_watering` action used by the optional sprinkler scare is from the current Home Assistant
Rachio integration. **Verify** the action name and the minutes unit in Developer tools → Actions before
enabling it.

---

## Part F. Generic RTSP / ONVIF camera (recommended for person confirmation)

1. **Camera:** any PoE camera with RTSP and ONVIF, mounted to see the whole yard the turret covers. Look
   for a 4 MP class with good night IR. ≈ C$80–150 (estimate). Reolink, Amcrest, Hikvision and Dahua all
   offer RTSP. Check the specific model.
2. **Frigate:** Home Assistant add-on store → add the Frigate repository → install **Frigate**. Detection
   runs on an Intel GPU (OpenVINO) or a Coral USB stick (≈ C$90, estimate). Copy
   `integrations/frigate/config.example.yml` and set the camera's RTSP URLs. Use the sub-stream for
   detection.
3. **Masks:** in the Frigate UI, draw motion masks over the street and the neighbours' yards. Also set
   recording retention (14 days in the example).
4. **ONVIF only** (camera has its own person detection): Settings → Add integration → **ONVIF**. Its person
   binary sensor goes into the package's ONVIF automation.
5. The Frigate automation publishes `house/person` and `house/animal` with a timestamp. It only counts the
   `backyard` camera.

---

## Part G. Off-device backup

1. Make an SSH key on the Pi (`ssh-keygen -t ed25519`) and copy it to the NAS or HA box
   (`ssh-copy-id turret@nas.local`).
2. `/etc/turret/backup.env` → `BACKUP_TARGET=turret@nas.local:/volume1/turret`.
3. `sudo cp integrations/backup/turret-backup.{service,timer} /etc/systemd/system/ && sudo systemctl
   enable --now turret-backup.timer`.
4. Every night at ~03:17 it checks each event log's hash chain (logs a warning if broken), then copies
   clips and logs. It never deletes on the far side.

---

## Part H. Decisions made in this prompt (binding)

1. House cameras confirm. They never trigger water on their own.
2. Person confirmation needs a source that classifies people: Frigate/ONVIF or the Ring Partner API.
   Ring through the HA integration counts as motion only.
3. House events are timestamped, never retained, and ignored if older than 15 s or from unlisted cameras.
4. Water is blocked while any Rachio zone on the mainline runs.
5. Rachio never actuates the deterrent. The sprinkler scare is optional, animals only, and off by default.
6. Eufy and myQ are not used.
7. MQTT logins are split by role with an ACL.
8. Clips and logs are copied off the device nightly.

---

## Open questions

1. **Cameras.** Which Ring models do you have, and do any cover the back yard? Will you add one local RTSP
   camera for person confirmation? I recommend it.
2. **Home Assistant.** Do you already run it? On what hardware? Nabu Casa subscription?
3. **Ring Partner API access.** Can you register as an individual? Check developer.ring.com and tell me what
   it asks for.
4. **Rachio.** Which zones share the turret's supply? Is there a master valve or pump relay?
5. **Backup target.** A NAS, the HA box, or a cloud bucket?
6. **Family-in-yard detection.** Phones only, or BLE tags for the kids and the dog?

## Risks

1. **Cloud dependence.** Ring and Rachio outages or API changes make the turret lose a confirmation source.
   That fails safe (no water), but deterrence stops. A local camera with Frigate avoids this.
2. **Unverified API details.** Ring and Rachio field names and endpoints come from secondary sources. Run
   the `--log-raw` step and `rachio.py info` before relying on them.
3. **Terms of service.** The Ring Partner API and Rachio API terms may restrict personal, automated or
   security-response use. Read them before connecting. The unofficial Ring library may also breach Ring's
   terms.
4. **Exposed endpoint.** The Ring receiver needs a public URL. It verifies signatures, but keep it behind a
   tunnel, on localhost only, and up to date.
5. **Broker as the weak point.** Anyone with MQTT access could fake presence or arm commands. Apply the ACL
   (C4) and strong passwords. Prompt 8 adds signed app commands.
6. **Privacy.** Frigate and Ring record neighbours and the street unless masked. Canadian privacy law
   (PIPEDA and provincial equivalents) expects proportionate home surveillance. Mask public areas, keep
   retention short, and post a sign.
7. **Sprinkler scare.** Low risk, but it can hit a person who wasn't detected (for example a delivery at
   night). It stays off unless you turn it on.

## Next prompt to run

**Prompt 8: Phone control web app.** Arm and disarm with sign-in, a live view with the crosshair and why
water is blocked, the STOP button, event history with clips, owner approval (locked for people in v0.1),
and signed commands so the MQTT broker isn't the only lock.

## Sources (searched; official pages could not be opened from this session)

- [Ring Partner API Documentation (Amazon)](https://developer.amazon.com/docs/ring/api-documentation.html)
- [Ring Developer](https://developer.ring.com/)
- [ringpartner on PyPI (community client; signature, request_id, event_types notes)](https://pypi.org/project/ringpartner/)
- [ring-webhook-kit (community; webhook signing)](https://github.com/mikey92/ring-webhook-kit)
- [Home Assistant Ring integration](https://www.home-assistant.io/integrations/ring)
- [HA community: Ring person vs motion events](https://community.home-assistant.io/t/ring-camera-exposing-event-type-e-g-vehicle-detected-person-detected-etc/862274)
- [Rachio public API documentation (support)](https://support.rachio.com/en_us/public-api-documentation-S1UydL1Fv)
- [Rachio API reference: webhooks](https://rachio.readme.io/reference/webhooks)
- [Rachio community: zone stop from the API](https://community.rachio.com/t/zone-stop-from-api/29906)
- [Rachio community: IFTTT / zone start example](https://community.rachio.com/t/ifttt-actions/27193)
