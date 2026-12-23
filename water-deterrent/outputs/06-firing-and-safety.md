# Prompt 6: Firing logic and safety state machine

Status: draft v0.1. Code: `fire/` (Pi state machine, event log, outputs), `pico/main.py` (hard water rules),
`vision/recorder.py` (event video). 22 state-machine tests and 11 Pico-rule tests pass in simulation.

---

## Part A. Plain English

1. **Two brains, one veto.** The Pi decides *whether* water is a good idea. The Pico chip decides whether it is
   *allowed*. The Pi can only ask. The Pico caps every burst, enforces the cool-down and the water budget, and
   shuts the valve the moment anything is off. A crashed or hacked Pi cannot change those rules.
2. **Arming takes two keys.** The physical key on the post powers the water circuit. The phone app sends
   "arm". You need both. Then there is a 30-second exit delay so you can walk away. It always starts
   **disarmed** after a power cut or reboot.
3. **Nothing happens on one sensor's word.** Every event needs **two independent confirmations**:
   - **Person:** the turret camera sees a person (8 of 10 frames) **and** the house camera (Ring or RTSP
     via Home Assistant, Prompt 7) reports a person within 10 seconds.
   - **Animal:** the turret camera sees an animal **and** a second sensor agrees: the PIR on the post, or the
     house camera's motion/animal event.
4. **People get a warning, not water.** Strobe plus a voice: "You are on camera. This property is monitored.
   Please leave now." It repeats every 8 s and goes quiet after 60 s. Water at people stays switched off in
   two places (code and config) until a lawyer signs off. Even then, it needs a fresh tap from you on the
   phone for **each** burst.
5. **Animals get short, gentle bursts.** A chirp, then up to three 0.6-second bursts, 3.5 s apart, then
   20 s of cool-down. If a person walks into view, it stops instantly.
6. **Family whitelist.** When Home Assistant says a family phone is home, person warnings are off. When
   someone from the family is in the yard (phone, BLE tag or dog collar), all water is off.
7. **Kill switches, fastest first.**
   1. Red E-stop button: cuts power to the servos and the valve in hardware. No software involved.
   2. Arming key OFF: cuts the valve's power in hardware.
   3. STOP on the phone: disarms the software and closes the valve.
8. **No video, no water.** Every event starts a clip that includes the 5 seconds *before* the trigger. If the
   recorder isn't running for this event, the valve request is never sent. Every state change and burst goes
   into a tamper-evident log with a timestamp and the clip's name.

---

## Part B. The state machine

```
                key ON + app ARM                 exit delay 30 s
 DISARMED ───────────────────────────► ARMED ◄──────────────────────── COOLDOWN (20 s, no water)
    ▲   ▲                              │   │                               ▲   ▲
    │   │ key OFF / E-stop / app STOP  │   │ animal: turret + PIR/house    │   │
    │   └──────────── from any state ──┘   ▼                               │   │
    │                                    ANIMAL ── chirp, ≤3 × 0.6 s ──────┘   │
    │                                      │ person appears → COOLDOWN at once │
    │                                      │                                   │
    │                          person: turret + house camera                   │
    │                                    WARNING ── strobe + voice ────────────┘
    │                                      │  (left / 60 s / family home)
    │                                      ▼  only if human water is cleared by counsel
    │                                    ENGAGE ── 1 burst per owner tap, max 2
    │
  FAULT ◄── Pico fault, or Pico silent > 0.5 s (from any armed state)
    └── leaves only on app "clear" WITH THE KEY OFF → DISARMED
```

| State | Water? | Strobe/voice | Leaves when |
|---|---|---|---|
| DISARMED | Never | Off | Key ON + app arm (+ no E-stop) |
| ARMED | No | Off | Two confirmations on a target. Blind during the exit delay |
| WARNING | No (v0.1) | Strobe 2 Hz, voice every 8 s | Person gone 3 s, 60 s elapsed, family home, or key/STOP |
| ENGAGE | 1.5 s per owner tap, max 2 | Strobe | Locked out in v0.1. See B3 |
| ANIMAL | 0.6 s bursts, max 3, gap 3.5 s | Chirp before first burst | Animal gone 3 s, max bursts, person appears |
| COOLDOWN | No | Off | 20 s |
| FAULT | No (valve forced shut) | Off | App "clear" + key OFF |

### B1. Prompt requirements and where each one is enforced

| Requirement | Pi (`fire/statemachine.py`) | Pico (`pico/main.py`) | Hardware |
|---|---|---|---|
| Fire only when armed | Key + app + exit delay | Water rail must be live | Key cuts the valve's 12 V |
| Two independent confirmations | Turret track + house/PIR event ≤ 10 s | n/a | n/a |
| Max burst length | 0.6 s animal / 1.5 s person | **2.0 s hard cap** | n/a |
| Cooldown | 3.5 s between bursts, 20 s after an event | **3.0 s minimum off** + **10 s per 5 min budget** | n/a |
| Family whitelist | Family home: no warnings. Family in yard: no water | n/a | n/a |
| Kill switch | App STOP | Valve shuts in 5 ms when a rail drops | **E-stop cuts both rails** |
| Never above shoulder | Aim clamp (Prompt 5) | Tilt ≤ +5.5°, refuses water while slewing | **+6° stop, 0.6 m mount** |
| Video + timestamp | No clip, no request. Hash-chained log | n/a | n/a |
| Link loss | FAULT | Valve shut after 0.5 s of silence; watchdog 2 s | n/a |

### B2. Stream or pulse (owner's choice)

`engage_mode: stream` (default) or `pulse`. Pulse runs the chopper disc (Prompt 2) at 60% duty, and only
if `chopper_fitted: true`. Otherwise it falls back to a steady stream. The Pico watches the chopper's Hall
sensor: chopper on but no pulses for 1 s shuts the valve and latches `chopper_stall`. The valve itself is
never pulsed, because rapid on/off causes water hammer.

### B3. Water at people: locked three ways

1. `HUMAN_WATER_BUILD = False` in the code.
2. `human_water: false` in both `fire/config.yaml` and `vision/config.yaml`.
3. If both were ever changed: a minimum 8 s warning first, a confirmed person from **both** cameras, no
   family or guest flags, and an owner tap on the phone **after** the warning, good for **one** burst.
   A tap made early does not carry over. A test proves this path, so if counsel ever clears it, it already
   works the strict way.

### B4. Pi ↔ Pico additions

| Message | Meaning | Pico rule |
|---|---|---|
| `F,<ms>,<seq>` | Request a burst | Refused unless: no faults, link OK, both rails live, tilt ≤ 5.5°, servos settled (≤ 1°), 3 s since the last burst, budget left. Capped at 2 s and at the budget remaining |
| `X` | Close the valve now | Always obeyed |
| `P,<duty>` | Chopper duty for pulse mode | Runs only while the valve is open and the key is ON |
| `S,…,valve,budget_ms,cool_ms,chop_hz,refusal` | Status at 10 Hz | `refusal` says why the last request was denied |

---

## Part C. Logging and video

1. **Clip:** `vision/recorder.py` keeps a rolling 5 s buffer. On an event, the fire controller sends
   `turret/record {event_id, hold_s}` every 2 s. The clip runs until 15 s after the last request, then
   becomes `/home/pi/turret-data/clips/<event_id>.mp4`. Maximum 5 minutes per clip.
2. **Log:** `/home/pi/turret-data/events/events-YYYY-MM.jsonl`. One line per boot, command, state change
   and burst, with UTC time, event id, target, category, confirmation sources, aim numbers (distance,
   height, shoulder, stream height) and the reason.
3. **Tamper check:** each line contains the fingerprint of the line before it. Run
   `python3 fire/eventlog.py verify <file>` and it reports the first changed or deleted line.
4. **Off-device copy:** Prompt 7 sends clips and logs to Home Assistant or a NAS nightly. A log on the
   device alone can be destroyed with the device.

---

## Part D. Install and first test (bench, then water)

**D1. Install** (after Prompts 4 and 5):
1. Copy `fire/` to `/home/pi/turret/fire/`. Run `bash /home/pi/turret/fire/install.sh`. Reboot.
2. Flash the new `pico/main.py` from the laptop. Keep the servo numbers from Prompt 5 calibration.
3. `sudo systemctl disable turret-aim` if you set one up. `turret-fire` now owns the Pico link.
4. Optional: replace `sounds/warning.wav` with your own voice. A calm adult voice works better than robot
   speech.

**D2. Dry test: valve hose disconnected, a 12 V lamp wired in place of the valve coil** (~45 min):
1. Boot. The phone (or `mosquitto_sub -t turret/state`) shows DISARMED.
2. Key ON, no app arm: stays DISARMED. Send `{"cmd":"arm"}`: ARMED after 30 s.
3. Walk in front with `house/person` published by hand: WARNING, strobe and voice. The lamp must
   **never** light.
4. Drag the rope dummy (Prompt 5) with no PIR trigger: nothing. Wave at the PIR: ANIMAL, chirp, the lamp
   flashes 3 × 0.6 s, then COOLDOWN.
5. Repeat and step into frame mid-sequence: the lamp goes out at once.
6. Mid-burst, hit the E-stop: the lamp goes out (hardware). Release, then key OFF and ON again: DISARMED.
7. Unplug the Pi–Pico cable mid-burst: the lamp goes out within 0.5 s. The Pi shows FAULT. "clear" is
   refused until the key is OFF.
8. Stop the vision service: no water (no video). Check the log names `no_video`.
9. Run `eventlog.py verify` on the month's file: "chain intact". Open each clip: pre-roll is present.

**D3. Water test** (only after D2 passes completely): connect the valve, put a cardboard target at 6 m, and
repeat steps 4–6. Measure the valve delay on video (command time in the log vs first water in the clip) and
put it in `aim/config.yaml` as `valve_delay_s`. Then run the Prompt 5 water calibration (D3 there).

---

## Part E. Decisions made in this prompt (binding)

1. The Pico has the final say on water: 2.0 s cap, 3.0 s minimum off, 10 s per rolling 5 minutes, 0.5 s
   heartbeat.
2. Two confirmations from **independent** sensors for every event. The turret camera alone is never enough.
3. People: warning only (locked in code and config). Animals: chirp plus ≤ 3 × 0.6 s.
4. `dog` is not an animal target by default (neighbours' dogs, dog walkers).
5. No recording means no water.
6. Boot state is DISARMED. FAULT clears only by a person with the key OFF.
7. Strobe at 2 Hz (photosensitive-epilepsy guidance says 3 flashes per second or fewer).
8. `turret-fire` replaces `aim/main.py` in service. `aim/main.py` remains the water-free tuning tool.

---

## Open questions

1. **House camera.** Which camera feeds Home Assistant: Ring (cloud, delays of 2–10 s are common) or a local
   RTSP/ONVIF camera (near-instant)? This decides how wide the 10-second confirmation window must be.
   Answered in Prompt 7.
2. **PIR on the post** (≈ C$6)? Without it, animals depend on the house camera's motion events.
3. **Voice.** Robot voice or your own recording? English only, or English and French?
4. **Quiet hours.** Should the voice be softer or off at night (for example 23:00–07:00), relying on the
   strobe alone? Check your municipal noise bylaw.
5. **Clip retention.** How long to keep clips: 30 days, or until you delete them?

## Risks

1. **Legal: people.** Spraying a person can be assault (Criminal Code s.265). The force must be reasonable
   in the circumstances (s.35). An automatic device that can cause bodily harm raises s.247 questions. A
   voice warning and strobe are low risk. Water at people stays locked until a written opinion from a
   Canadian criminal lawyer.
2. **Legal: privacy.** The camera will capture the sidewalk, neighbours and visitors. Point it at your own
   property, mask public areas (no-fire zones are not recording masks; add privacy masks in Prompt 7), and
   post a "video surveillance" sign (≈ C$15, estimate). The sign also strengthens the "warned" record. Don't
   share clips publicly.
3. **Nuisance and noise.** Voice repeats and a strobe at night can trigger neighbour complaints and bylaw
   issues. The 60-second limit helps; quiet hours (question 4) would help more.
4. **Photosensitive seizures.** Keep the strobe at or below 3 Hz. Don't swap in a faster strobe.
5. **Confirmation lag.** If the Ring event arrives late, a real person may get no warning. That's the
   safe direction. If a stale Ring event pairs with an unrelated detection, someone gets a spurious
   warning: annoying, not harmful. Water at animals needs PIR or house motion within 10 s.
6. **Pets.** The family dog is protected by the collar beacon and by the `dog` category being excluded. A
   cat isn't. If you have an outdoor cat, give it a BLE tag or accept the risk.
7. **Single-point failures checked in simulation only.** Every rule passes in code, but nothing has run on
   real hardware. D2 (lamp in place of the valve) is mandatory before any water.
8. **Freezing.** A valve that ices open or shut is outside this logic. Winter mode (drain plus disarm) is in
   Prompt 9.

## Next prompt to run

**Prompt 7: Ring, Rachio and RTSP/ONVIF integrations via Home Assistant.** It supplies the house-camera
person and motion events this state machine needs, the family-presence flags, irrigation-valve
coordination for the product version, and nightly off-device backup of clips and logs.
