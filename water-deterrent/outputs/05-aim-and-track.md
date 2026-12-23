# Prompt 5: Aim and track (pan-tilt controller, lead, shoulder clamp, calibration)

Status: draft v0.1. Code in `aim/` (Pi) and `pico/` (safety controller). 15/15 simulation tests pass.

---

## Part A. Plain English

1. **What it does.** The camera says "raccoon at this spot in the picture." The aim program turns that into
   "turn the turret 14° right and tilt 1° up," and sends it to the Pico 50 times a second. The Pico moves the
   servos.
2. **Keeping it centred.** The program works out where the target is in the yard, not just in the picture.
   It adds the turret's current angle to where the target sits in the frame. That makes it stable: the
   turret doesn't chase its own movement.
3. **Leading a moving target.** Water takes time to arrive: camera delay (~0.06 s), servo travel (~0.08 s),
   valve opening (~0.08 s) and the flight of the stream (~0.4 s at 10 m). A raccoon walking at 1 m/s moves
   ~60 cm in that time. So the program estimates speed and aims where the target **will be**, like leading
   a pass in football.
4. **The shoulder rule, three layers deep.**
   1. **Hardware:** the nozzle sits 0.6 m off the ground and a metal stop blocks tilt past +6°. The stream
      physically cannot climb above ~0.88 m anywhere. That is below the shoulder of any adult or teen.
   2. **Pico firmware:** refuses any tilt above +5.5°, whatever the Pi asks for.
   3. **Pi software:** estimates each person's height and limits the stream to 15 cm below their shoulder
      over the whole path to them. Anyone estimated under 1.40 m is treated as a child and gets **no water,
      ever**.
5. **People are not tracked in v0.1.** The turret follows animals only. For people it calculates the numbers
   and logs them, but doesn't move. This matches the Prompt 4 decision (warning only for people until a
   lawyer signs off).
6. **Calibration** is three short routines: teach the servos their angles, teach the camera where the
   nozzle points, then fine-tune the stream with real test bursts.

---

## Part B. Technical design

### B1. Data flow

```
vision (Prompt 4) --MQTT turret/vision (15-30 Hz)--> aim/main.py --UART A,pan,tilt,seq (50 Hz)--> Pico 2 --PWM--> servos
                                                        |                                         |
                                                        +--MQTT turret/aim (50 Hz)--> Prompt 6     +--S,status (10 Hz)--> Pi
                                                        +--CSV log (every step, for tuning)
```

### B2. Control law (`aim/controller.py`)

1. **World bearing** of the target = pan the turret was at **when the frame was taken** + camera angle
   of the target's centre. The Pi keeps a 4-second history of its own commands to look that up
   (`pointing_at(t - servo_lag)`).
2. **Alpha-beta filter** (a lightweight cousin of a Kalman filter; it plays the PID role here) smooths bearing
   and estimates angular rate:
   `pred = b + w·dt`; `b = pred + α·(meas − pred)`; `w = w + β/dt·(meas − pred)`.
3. **Lead:** each 50 Hz step aims at
   `bearing + rate × (frame age + servo_lag + valve_delay + time_of_flight + extra_lead)`.
   Frame age is capped at 0.5 s. With `lead: false` it only compensates its own lag.
4. **Slew limit** 120°/s on the Pi, 150°/s on the Pico. Smooth moves, no servo slam.
5. **Lost target:** holds for 1.5 s, then returns home (0°, 0°).
6. **On target** when the commanded angle is within 1.5° of the desired angle. Prompt 6 uses this as one
   of the fire conditions.

### B3. Distance, height, shoulder (`aim/geometry.py`)

1. **Distance** from where the feet touch the ground: camera height 0.70 m and the angle down to the bottom
   of the box. Needs the box bottom at least 0.5° below the horizon. Falls back to apparent size
   (person 1.7 m, raccoon 0.35 m, dog 0.6 m) when the feet are hidden. Smoothed with an EMA.
2. **Height** = distance × (tan of angle to box top − tan of angle to box bottom) + correction.
   **Shoulder = 0.82 × height.**
3. **Aim point:** animal at half its height (0.10–0.40 m). Person (only if ever enabled) at
   min(0.55 × height, shoulder − 0.25 m), which works out to the torso or below.
4. **Tilt ceiling:** `max_angle_below(x, min(0.88, shoulder − 0.15))` is the highest launch angle where the
   **peak of the stream all the way out to the target** stays under the ceiling. This catches the arc
   cresting mid-flight, not only the height at the target.
5. **Water blocked** (`water_ok = false`) for any of: `small_person`, `height_unknown`, `no_distance`,
   `too_close` (< 3 m), `out_of_range` (> 12 m), `cannot_reach`, `ceiling_unreachable`.

**Shoulder clamp, worked numbers** (3/16" nozzle, 50 psi, 0.6 m mount):

| Person height | Shoulder | Ceiling used | Max tilt allowed at 3/5/8/10/12 m |
|---|---|---|---|
| 1.40 m | 1.15 m | 0.88 m (hardware) | +5.5° at every distance |
| 1.60 m | 1.31 m | 0.88 m | +5.5° |
| 1.80 m | 1.48 m | 0.88 m | +5.5° |
| < 1.40 m | (blocked) | (blocked) | no water |

Plain reading: with the low mount, the hardware ceiling already sits below every shoulder the system will
ever water. The software clamp is a backup that comes into play if someone raises the mount or swaps the
nozzle.

### B4. Pi ↔ Pico protocol (`aim/link.py`, `pico/main.py`)

| Direction | Message | Rule |
|---|---|---|
| Pi → Pico | `A,<pan>,<tilt>,<seq>` at 50 Hz | Pico clamps to its own limits; also the heartbeat |
| Pi → Pico | `R,<pan_us>,<tilt_us>` | Calibration only. **Refused if the water rail is live** |
| Pi → Pico | `C` | Clear faults. Refused if the water rail is live |
| Pico → Pi | `S,mode,pan,tilt,V_motion,V_water,stop,faults` at 10 Hz | mode = OK / NOLINK / FAULT / RAW |

Pico safety behaviour in this version:
1. No message for 500 ms: NOLINK, holds position. Valve pin forced low every loop.
2. Watchdog 2 s: a firmware hang resets the Pico, and all outputs default to off.
3. Tilt-stop microswitch closed while not commanded near the top: latched `tilt_stop_hit` fault, tilt
   forced ≤ 0°.
4. Water rail live while the motion rail is dead: latched fault (welded or miswired relay).
5. Servos are only driven when the motion rail is live (E-stop not pressed).
6. Limits and calibration live only in `pico/main.py`, edited by hand and flashed from a laptop. The
   Pi has no USB link to the Pico, so it cannot change them.

---

## Part C. Install on the Pi

1. Enable the UART: `sudo raspi-config` → Interface Options → Serial Port → login shell **No**, hardware
   **Yes**. Reboot. Check that `/dev/ttyAMA0` exists.
2. `sudo apt install -y python3-serial python3-yaml python3-opencv` (paho-mqtt is already installed from Prompt 4).
3. Copy `aim/` to `/home/pi/turret/aim/`.
4. Flash `pico/main.py` from a laptop (Thonny → MicroPython (Raspberry Pi Pico) → save as `main.py` on the
   device). Unplug the USB and wire it per the Prompt 3 pin map.
5. Run: `cd ~/turret/aim && python3 main.py`. A systemd unit comes in Prompt 6 together with the fire logic.

---

## Part D. Calibration (do once, then after any knock or remount)

**Arming key OFF for all of D1–D2.** Water stays off; the Pico enforces this.

### D1. Servo angles: `python3 calibrate.py servo` (~15 min)

1. Run a string straight out from the post and mark it as 0°. Use a protractor or a phone compass to mark
   30° right.
2. Nudge with `p+10` / `p-10` until the nozzle lines up with the 0° string. Level the nozzle with a phone
   level app (`t+5` / `t-5`). Type `c`.
3. Nudge pan until the nozzle points at the 30° mark. Type `r`.
4. Go back to centre, then tilt down until the level app reads −10°. Type `d`.
5. Type `q`. Copy the four printed numbers into the top of `pico/main.py` and re-flash from the laptop.
6. Check: send `A,0,0` (run `main.py` with no targets) and confirm the nozzle sits on the 0° string, level.

### D2. Camera-to-nozzle map: `python3 calibrate.py camera` (~5 min, at dusk)

1. Stand a phone torch or bright LED **exactly where the nozzle points at 0°/0°**: sight along the
   nozzle, 5 m out, at nozzle height (0.6 m).
2. Run the routine. Enter the distance, marker height and camera lens height.
3. The turret sweeps pan −20° to +20° and tilt −10° to +5°, finds the bright spot in each frame and fits the
   lens numbers (fx, fy) and the image point the nozzle aims at (cu, cv).
4. Pass: the field of view comes out at roughly 66° × 41°. Otherwise it warns. Repeat with nothing else
   bright in view.
5. Result is saved to `aim/calib.yaml`, which `main.py` loads automatically.

### D3. Stream fine-tune: `python3 calibrate.py water impacts.csv` (with Prompt 6, key ON)

1. Put up a cardboard target on a stake. Fire 0.3 s bursts at 4, 6, 8 and 9 m. Pick tilts where the water
   hits the board **before it reaches the ground**.
2. For each burst, record `distance_m, tilt_deg, impact_height_m, lateral_miss_m` (right = +).
3. The routine fits `speed_scale` (your real pressure vs the model) and `pan_offset_deg` (nozzle vs camera
   yaw). Tested on synthetic data: it recovers a 0.92 speed scale exactly.

---

## Part E. Tuning with a test dummy on a rope

**Setup:**
1. Use a life-size cardboard raccoon or dog cutout (about C$10–25 from a party store or print shop,
   estimate), or a stuffed animal on a small wheeled board.
2. Run a rope from it around a stake 12 m away and back to you, so you can drag it across the yard at a
   steady walk. A stuffed animal is detected as `teddy bear`, which `vision/config.yaml` already maps to the
   `animal` category. Check the debug frames show it boxed before you start.
3. **Water off (key OFF) for E1–E4.** No lasers near people. Use the debug crosshair (`vision/main.py
   --debug-dir`) and the CSV log.

**What to watch in the log** (`/home/pi/turret-data/aimlogs/aim_*.csv`): `pan_des − pan_cmd` (tracking
error). Target: under 1.5° RMS while static, under 3° while moving.

| Step | Do this | Look for | Adjust |
|---|---|---|---|
| E1 | Dummy still, 6 m, off-centre 15° | Turret swings to it, settles, no buzzing | Jitter at rest: lower `alpha` (0.5 → 0.3). Too slow: raise it |
| E2 | Measure latency: yank the dummy suddenly once and compare the CSV time of the yank with when `pan_des` moves | Gap ≈ camera_latency + servo_lag | Set `camera_latency_s` and `servo_lag_s` to the measured values |
| E3 | Drag across at a slow walk (0.5 m/s) | Crosshair stays on the body, no lag behind | Lags behind: raise `beta` (0.1 → 0.2). Overshoots when the dummy stops: lower it |
| E4 | Drag at a fast walk (1.5 m/s), change direction once | Recovers within ~1 s of the turn | Oscillates: lower `beta`. Slow recovery: raise `alpha` |
| E5 | **Key ON, Prompt 6 done.** 0.5 s bursts at the moving dummy | Water lands on the body | Lands behind: raise `extra_lead_s` by +0.05. Lands ahead: lower it |
| E6 | Repeat E5 at 4, 8 and 11 m | Hit rate ≥ 70% at a walk | Misses only far out: redo D3 (speed scale) |

Rules for E5–E6: nobody downrange, eye protection for the operator, and a clear backstop (fence or hedge).
Record video of every run.

---

## Part F. Decisions made in this prompt (binding)

1. **Control:** visual servo, world-bearing alpha-beta filter with lead. No full PID; servos already have an
   internal position loop.
2. **Limits:** pan ±60°, tilt −12° to +5.5° (software) and +6° (hardware stop). Slew 120°/s on the Pi,
   150°/s on the Pico.
3. **Water blocks:** under 3 m, over 12 m, child (< 1.40 m), height unknown, no distance, unreachable aim.
4. **`track_people: false`** in v0.1.
5. **Raw servo moves and fault clears are only possible with the water rail dead.**
6. **Calibration file** `aim/calib.yaml` is created per install and not committed to the repo.

---

## Open questions

1. What range do you actually need to cover? The 12 m cap could drop to 8–10 m, which improves the hit rate.
2. Is the post somewhere you can run a 12 m straight line for calibration and the rope test?
3. Do you want the phone app (Prompt 8) to show the live crosshair and tracking error? It makes tuning easier.
4. Still open from earlier prompts: Spec v0.1 and Hark parts list, province, water pressure, outdoor GFCI
   outlet, Home Assistant setup.

## Risks

1. **Height estimate errors.** A crouching adult can read as a child (safe direction: no water). A child on
   a step or on a parent's shoulders can read as taller (unsafe direction). Mitigation: the hardware ceiling
   (0.88 m) holds regardless, and people get no water in v0.1.
2. **Pets mis-tagged as raccoons.** Lead and aim work just as well on the family dog. The BLE collar beacon
   and the "animal suppressed when a person is in frame" rule from Prompt 4 are the guards. Test them before
   arming.
3. **Wind.** Stream drift at 10 m can be 0.3–1 m in a 20 km/h crosswind. This isn't modelled. Treat windy
   nights as lower hit rate, not a safety issue: height only drops with drift.
4. **Servo failure under load.** A stripped tilt gear could droop or drift up. The +6° hard stop and the stop
   microswitch fault cover the upward case.
5. **Pico limits edited wrongly.** A typo in `TILT_MAX` would weaken layer 2. Mitigation: a two-person check
   when flashing, and the hardware stop stays the final guard.
6. **Legal.** Unchanged from earlier prompts: aiming any water at people carries s.265 (assault) risk, and an
   automated device raises s.247 (traps likely to cause bodily harm) questions. Keep people warning-only
   until a Canadian criminal lawyer gives a written opinion.

## Next prompt to run

**Prompt 6: Firing logic and safety state machine.** It adds the valve, chopper, burst cap, cooldowns,
double-confirm arming and the video log to `pico/main.py`, and adds a fire controller on the Pi that consumes
`turret/aim`.
