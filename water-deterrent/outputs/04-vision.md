# Prompt 4: Vision Software (Detect and Classify)

**Status:** Draft v0.1, 2026-12-21. Code is in `vision/`.
**What was tested:** the tracker, the do-not-fire rules and the AI-output parser all pass hardware-free
tests (`python3 vision/tests/test_logic.py`, 13/13). The camera and Hailo parts **haven't been run on a
Pi yet**. That happens in Part C. Package names and model filenames match Raspberry Pi OS as of late 2025;
**check them on your SD card**, since newer OS releases sometimes rename things.

---

## Part A: Plain-English summary

1. **The turret camera finds people, dogs and other animals about 30 times a second.** The AI HAT+ does
   the heavy lifting. Each frame, the software publishes where the target is in the picture. The aiming
   code (Prompt 5) and the firing logic (Prompt 6) listen for that.
2. **It doesn't trust a single frame.** Something has to appear in 8 of the last 10 frames before it
   counts, which kills most false alarms from shadows, leaves and rain. A "target" that hasn't moved for
   20 seconds is treated as a garden ornament and ignored.
3. **Stock AI doesn't know what a raccoon is.** The standard model knows people, cats, dogs, birds and
   bears. A raccoon usually shows up as "cat", "dog" or "bear". So, in two phases:
   - **Phase A (now):** anything animal-like counts as "animal". Every animal sighting is quietly saved as
     a photo, building a raccoon training set from **your own yard**.
   - **Phase B (after 2–4 weeks of photos):** train a custom model that knows raccoon, skunk, cat and dog
     apart. Then raccoons can get a different response from the neighbour's cat.
4. **The do-not-fire list works on signals, not faces.** Recognizing faces at 10 m at night isn't
   reliable, and it's legally sensitive. Instead:
   - **Your dog** wears a C$15 Bluetooth tag on its collar. If the tag is in range, no dog gets sprayed.
   - **Your family:** phones tell Home Assistant who's home (Prompt 7). In v0.1, **people never get water
     anyway**, only the light and voice warning (the legal recommendation from Prompt 1).
   - **No-fire zones:** you draw areas of the picture that never get water (neighbour's fence, sidewalk,
     windows).
   - **Guest mode:** one switch turns all water off when you have people over.
5. **One golden rule in the code: recognition can only block water, never allow it.** If the software
   is unsure about anything, the answer is no water.

---

## Part B: Install from a blank SD card

You'll need a 64 GB microSD, a computer with an SD reader, the Pi 5 with the AI HAT+ and camera attached,
and the home Wi-Fi password.

1. On your computer, install **Raspberry Pi Imager** (free, from raspberrypi.com).
2. Imager → Device: **Raspberry Pi 5** → OS: **Raspberry Pi OS (64-bit)**. "Lite" (no desktop) is enough
   and runs cooler. → Storage: your SD card.
3. Click **Edit settings** (OS customisation):
   1. Hostname: `turret`
   2. Username `pi` and a strong password (store it in your password manager)
   3. Wi-Fi name and password, country **CA**
   4. Services tab → **Enable SSH** → "Allow public-key authentication only" if you have a key; otherwise
      use the password.
4. Write the card, put it in the Pi, power on, and wait 2–3 minutes.
5. From your computer's terminal: `ssh pi@turret.local`
6. Copy this project's `vision/` folder to the Pi. Easiest: `git clone` the repo on the Pi, or run
   `scp -r water-deterrent/vision pi@turret.local:~/` from your computer.
7. Run the installer:
   ```bash
   cd ~/vision      # or ~/VAG/water-deterrent/vision if you cloned
   bash install.sh
   sudo reboot
   ```
   It updates the OS, switches the AI HAT+ link to PCIe Gen 3 (faster), installs the Hailo runtime, the
   camera library, MQTT and Bluetooth, creates a Python environment, and registers the auto-start service.
8. Store the MQTT password outside the code:
   ```bash
   sudo mkdir -p /etc/turret
   echo 'TURRET_MQTT_PASSWORD=choose-a-long-password' | sudo tee /etc/turret/secrets.env
   sudo chmod 600 /etc/turret/secrets.env
   ```
   Set up the same user and password on the MQTT broker. Mosquitto on the Pi is installed by the script;
   Prompt 7 points Home Assistant at it.

---

## Part C: First-run checks (pass/fail)

1. **AI HAT+ is seen:** `hailortcli fw-control identify` shows a Hailo-8L device. ✗ → reseat the PCIe
   ribbon, then check `dtparam=pciex1_gen=3` in `/boot/firmware/config.txt`.
2. **Camera is seen:** `rpicam-hello --list-cameras` lists **imx708_noir**. ✗ → reseat the camera ribbon
   (contacts face the right way at both ends).
3. **Model file exists:** `ls /usr/share/hailo-models/` shows `yolov8s_h8l.hef`. If the name differs, put
   the real name in `config.yaml` → `model.hef`.
4. **Dry run with a debug image:**
   ```bash
   cd ~/vision && ~/turret-venv/bin/python main.py --debug-dir /tmp/dbg
   ```
   Walk in front of the camera. From your computer, fetch the picture with
   `scp pi@turret.local:/tmp/dbg/latest.jpg .`. A box should be drawn around you, labelled
   `person ... human_warning_only` (green = blocked).
5. **Frame rate:** the log should show no "fps below target" warnings. **Target: ≥ 15 fps, expected about
   30.**
6. **MQTT output:** in a second SSH window, run `mosquitto_sub -t turret/vision -u turret -P '<password>'`.
   You should see one JSON line per frame.
7. **Dog beacon:** with the collar tag nearby, run `bluetoothctl scan on` and note its address (it looks
   like `AA:BB:...`). Put it into `config.yaml` → `own_dog_beacons`. Walk the dog past: the log shows
   `own_dog_out`.
8. **Start the service:** `sudo systemctl enable --now turret-vision`, then
   `journalctl -u turret-vision -f` to watch it.

---

## Part D: How the code works

| File | Job |
|------|-----|
| `config.yaml` | Every setting: model, thresholds, class groups, zones, beacons, MQTT topics |
| `detector.py` | Camera + AI HAT+. Captures each frame, runs the model, handles day/night |
| `tracker.py` | Gives each target an ID, requires 8-of-10 frames to confirm, flags stationary "targets", estimates speed (for aim-ahead in Prompt 5) |
| `policy.py` | The do-not-fire rules. Returns eligible / not eligible + the reasons for every target |
| `main.py` | Wires it together, listens to Home Assistant and Bluetooth, publishes to `turret/vision`, saves animal photos for training |
| `eval_clips.py` | Accuracy test over recorded clips (Part G) |
| `tests/test_logic.py` | Hardware-free tests for tracker and policy |
| `install.sh`, `turret-vision.service` | Install and auto-start |

### Data flow per frame (about every 33 ms)

1. Camera produces two images: a 1536×864 "main" (for recording and photos) and a small 640×640
   "lores" (for the AI).
2. **Day/night:** the camera reports an estimated light level (lux). Below 8 lux it switches to night
   mode and feeds the AI a clean grey image, since the NoIR picture under IR light is near-monochrome
   anyway. Above 15 lux it switches back. The gap stops flickering at dusk.
3. **Frame rate is locked at 30 fps.** At night the camera boosts gain instead of slowing the shutter, so
   moving targets stay sharp enough to track.
4. The AI returns boxes with a class and a confidence (0–1). Anything under 0.45 is dropped.
5. Classes are grouped: `person`, `dog`, and `animal` (cat, bird, bear, sheep, cow, horse, teddy bear).
   Everything else (cars, chairs) is ignored.
6. The tracker matches boxes to existing targets, confirms them, and computes speed.
7. The policy checks each target against the do-not-fire rules.
8. A JSON message goes out on `turret/vision`:
   ```json
   {"t": 1782345600.12, "fps": 29.8, "night": true, "lux": 2.1, "primary": 7,
    "targets": [{"id": 7, "cat": "animal", "raw": "cat", "score": 0.81,
                 "bbox": [0.41, 0.55, 0.52, 0.71], "cx": 0.465, "cy": 0.63, "vx": 0.12, "vy": 0.0,
                 "confirmed": true, "eligible": true, "reasons": []}]}
   ```
   `cx`, `cy` = target centre as a fraction of the frame (0.5, 0.5 = dead centre). `vx`, `vy` =
   frame-widths per second. `primary` = the target the turret should follow.

### Primary target choice

Eligible targets come first. Among them, people outrank animals, and bigger boxes (usually closer) outrank
smaller ones. If nothing is eligible, the best confirmed moving target is still reported, so the **warning**
stage can run on a person even though water is blocked.

---

## Part E: The do-not-fire list

| Rule | Applies to | Signal | Config |
|------|-----------|--------|--------|
| Warning only (v0.1) | People | Always on until counsel signs off | `policy.human_water: false` |
| Family in the yard | People | HA `house/family_in_yard`, or a family BLE tag near the turret | `family_beacons` |
| Family hours | People | HA `house/family_home` = on, and the time is inside `family_hours` | `family_hours` |
| Own dog | Dogs | Collar beacon seen in the last 120 s | `own_dog_beacons`, `beacon_grace_secs` |
| Person nearby | Animals | Any confirmed person in frame, so no spraying a raccoon next to your kid | `suppress_animals_near_person` |
| No-fire zones | Everything | Target centre inside a drawn polygon | `no_fire_zones` |
| Guest mode | Everything | HA `house/guest_mode` = on | — |
| Ornament | Everything | Not moved for 20 s | `tracker.stationary_*` |
| Unconfirmed | Everything | Fewer than 8 of the last 10 frames | `tracker.confirm_*` |

Design choices:

1. **Fail-safe default:** until Home Assistant says otherwise, the software assumes the family is home.
2. **Why a collar beacon instead of recognizing your dog's face:** a beacon is about 99% reliable,
   costs C$15 and works in the dark. Visual "is that *my* dog" matching from 10 m at night isn't reliable.
   Any BLE beacon that broadcasts a fixed address works (iBeacon/Eddystone tags sold on Amazon.ca).
   **Note:** Apple AirTags and Tiles rotate their addresses for privacy, so they **won't** work.
3. **Why no face recognition:** it's unreliable at this range and in IR, and for a commercial product
   it's biometric data. That brings consent and disclosure duties under Canadian privacy law (Quebec's
   Law 25 specifically regulates biometrics). Keep it out of the product.
4. **Drawing zones:** run with `--debug-dir`, open `latest.jpg`, and read off the corners as fractions
   of the width and height (for example, the left 15% of the image = `[[0,0],[0.15,0],[0.15,1],[0,1]]`).
   Zones assume the turret is at its home position. Prompt 5 converts them to turret angles, so they hold
   while the turret moves.
5. **Children:** a small-person rule (never water, warning only) needs a distance estimate. Prompt 5 adds
   it, since that's where the camera geometry lives.

---

## Part F: Raccoons, the custom model (Phase B)

1. **Collect (2–4 weeks, automatic):** with `dataset.save_crops: true`, every animal track saves a photo
   every 2 s into `~/turret-data/crops/<date>/<class>_<day|night>/`. Also put out a cheap trail camera for
   more night footage if raccoons are rare.
2. **Target:** 300–500 raccoon photos (half of them at night), plus at least 200 each of cats, your dog,
   other dogs, skunks (if you have them) and empty scenes with false triggers.
3. **Label locally** with Label Studio (free, runs on your laptop). Don't upload family images to a cloud
   labelling service.
4. **Train** a small detector on a laptop GPU or a rented cloud GPU (a few hours, about C$5–20,
   estimate). Use classes `person, dog, cat, raccoon, skunk, other_animal`. Start from COCO weights and
   mix in COCO person/cat/dog images so the model doesn't forget people.
5. **Convert for the AI HAT+** with Hailo's Dataflow Compiler (free with a Hailo Developer Zone account;
   needs an x86 Linux PC). Use about 500 of your own yard images for calibration.
6. **Swap in:** set `model.hef`, point `model.labels` at a text file of the new class names, and add
   `raccoon` and `skunk` under a new `categories` group.
7. **Accept only if** it beats or matches Phase A on people (Part G) and hits the raccoon targets below.

> ⚠️ **Licensing (matters for the product, not the prototype):** the stock `yolov8s` model and the
> Ultralytics training tools are **AGPL-3.0**. Shipping them in a commercial product means either buying
> an Ultralytics commercial licence or switching to a permissively licensed detector (for example YOLOX,
> Apache-2.0). Decide before the Kickstarter. Retraining later is cheap; a licence dispute isn't.

---

## Part G: Testing accuracy

### Build the test set (one evening plus a week of passive capture)

1. Record short clips (10–20 s each) with `rpicam-vid` from the turret camera at its real mount height
   (0.6 m), for example:
   `rpicam-vid -t 15000 --width 1536 --height 864 --framerate 30 --codec libav -o ~/turret-data/clips/walk_3m_day.mp4`
2. Clips to capture, **day and night each:**
   1. You walking across at 3, 6 and 10 m (straight across, diagonal, toward the camera)
   2. A child-height volunteer or a child-height dummy at 3 and 6 m
   3. Your dog with its collar tag, at 3 and 6 m
   4. Raccoon, cat or other animal (from crops/trail cam, or plush stand-ins pulled on a string as a
      stopgap, labelled as such)
   5. **Empty yard:** wind in trees, rain, headlights sweeping, the strobe flashing, the sprinkler
      running. These are your false-alarm tests.
3. Fill in `labels.csv` (template: `vision/labels_example.csv`): clip name, what's really there, distance,
   day/night.

### Run it

```bash
~/turret-venv/bin/python eval_clips.py --config config.yaml --clips ~/turret-data/clips --labels labels.csv
```

It prints recall (found ÷ present) per category, split by day and night, plus how many empty clips
produced a false confirmed target. Per-clip detail goes to `eval_results.csv` for your spreadsheet.

### Pass targets for v0.1 (Prompt 9 makes these the formal scorecard)

| Measure | Day | Night (IR) |
|---------|----:|-----------:|
| Person found, ≤10 m | ≥ 98% | ≥ 95% |
| Dog found, ≤6 m | ≥ 95% | ≥ 90% |
| Animal (raccoon/cat) found, ≤6 m | ≥ 90% | ≥ 80% |
| Empty-yard clips with a false confirmed target | ≤ 2% | ≤ 2% |
| Own dog blocked with beacon present | 100% | 100% |
| Frame rate | ≥ 15 fps (expect ~30) | ≥ 15 fps |

If night recall misses the target, the usual fixes in order are: a stronger or second IR illuminator,
lowering `score_threshold` to 0.35 (watch false alarms), then the Phase B custom model trained on your
own night images.

---

## Decisions locked in

1. Stock COCO YOLOv8s on the Hailo-8L for Phase A; custom model for Phase B. Camera locked at 30 fps.
2. Categories: `person`, `dog`, `animal`. Confirmation 8 of 10 frames. Stationary filter at 20 s.
3. Output contract: JSON on MQTT `turret/vision` every frame (format in Part D). Prompts 5–8 build on it.
4. Do-not-fire uses signals (HA presence, BLE beacons, zones, guest mode), not faces. Recognition can
   only suppress.
5. People: warning only (`human_water: false`) until a written legal opinion says otherwise.

## Open questions

1. **Raccoon traffic:** how often do they show up? Nightly means Phase B data in 2–3 weeks; occasionally
   means adding a trail camera.
2. **Your dog's collar:** OK to clip on a small BLE tag (about 10 g)? If not, the fallback is "dog in
   frame + any family phone in yard = no water", which is weaker.
3. **Neighbour sightlines:** does the camera see into a neighbour's yard, a sidewalk or a street? Every
   one of those should be a no-fire zone, and ideally masked from recording too (privacy).
4. **Product model licence:** pay for Ultralytics, or plan the switch to an Apache-licensed model now?
5. **Ring:** does your Ring plan include animal detection? If yes, it can act as the second confirmation
   for animal mode too (Prompt 7).

## Risks

1. **Child misclassified or not detected (HIGH).** Small, partially hidden or crouching people are the
   hardest case. Mitigations: people warning-only in v0.1, "person in frame blocks animal water", and the
   Prompt 2 hardware ceiling (stream never above 0.88 m). Prompt 5 adds the small-person rule.
2. **Raccoon labelled as "dog" while your dog is out (MEDIUM).** With the beacon active, all dogs are
   blocked, raccoon included. That's acceptable (fail-safe) until Phase B separates them.
3. **Night false alarms (MEDIUM).** Insects near the IR light, rain and spider webs on the window. The
   8-of-10 rule handles most. Mount the IR light **away from** the camera window and clean the window
   weekly.
4. **Model licence (MEDIUM, product only).** AGPL on the stock model. See Part F.
5. **Privacy (MEDIUM).** The saved photos and clips include people. Keep them on the Pi, auto-delete
   after 30 days (Prompt 6 adds retention), and never upload family images to cloud labelling.
6. **Untested on hardware (MEDIUM).** The camera and Hailo calls follow the Picamera2 Hailo examples, but
   this code hasn't run on a Pi yet. Expect small fixes during Part C. The logic layer is tested.
7. **OS drift (LOW).** Package names and model paths may change in newer Raspberry Pi OS releases.
   Part C step 3 catches it.

## Next prompt to run

**Prompt 5: Aim and Track.** It takes `turret/vision`, drives the pan/tilt through the Pico, adds the
pixel-to-angle calibration, the per-person tilt clamp, the small-person rule and lead on moving targets.
