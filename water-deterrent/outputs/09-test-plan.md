# Prompt 9: Test plan and scorecard

Status: draft v0.2 (re-run after Prompt 12, forced-entry mode). Built:
- the results workbook (`outputs/09-scorecard.xlsx`, built by `tools/make_scorecard_xlsx.py`);
- a log scorer (`tools/scorecard.py`, 5 tests; v0.2 adds the forced-entry and siren audit);
- small timing additions to the turret log (`fire/`, `vision/`).

The workbook's formulas were checked in LibreOffice with sample data: no errors, and the right PASS/FAIL
results. No real test data yet.

---

## Part A. Plain English

1. **Six gates, run in order:**
   - **0 Safety:** never above shoulder height; every way of stopping it works.
   - **1 Range and impact:** how far, and how hard, by nozzle and pressure.
   - **2 Hit rate:** does it hit a moving target at 3, 6 and 10 m?
   - **3 Recognition:** person vs raccoon vs dog, day and night.
   - **4 Speed:** from alert to first action.
   - **5 Field soak:** four weeks armed every night, counting false fires.
2. **Gate 0 must be 100% PASS before anything wet is aimed at a target.** If any stream ever crosses the
   child-shoulder line (1.15 m), stop the project until it's fixed.
3. **People are never targets.**
   - Every trial with a person or your dog is **dry**: the hose tap is closed and the line drained. The
     system thinks it's firing, and the log records what it would have done.
   - Wet trials use a plush raccoon decoy on a rope trolley, pulled from outside the camera's view.
4. **"Time from Ring alert to first shot":**
   - People never get a shot. For people we time Ring alert → **warning** (strobe plus voice).
   - For animals we time first seen → **first burst**.
5. **The turret grades itself.**
   - Every burst is already logged with its tilt, distance and predicted stream height.
   - `tools/scorecard.py` re-checks every burst against the safety rules and reports **FAIL** if any rule
     was ever broken.
   - You still watch the clips. The log catches what the video can't measure.
6. **Forced-entry mode (new in v0.2).**
   - Siren, voice and phone alert are tested with a real person, **dry**.
   - The owner's Ground and Soak buttons are tested on a **mannequin only**, never a person, and only with
     the three locks switched on for the test and switched back off afterwards (S29).
   - The log must show that every burst near a person had a forced entry and an owner tap before it.
     Any burst without one is a FAIL, whatever else the clip shows.
7. **Season.**
   - Now (winter): dry and indoor tests (Gate 0 dry items, recognition, app and latency).
   - Spring, once nights stay above 5 °C: wet tests and the 4-week soak.

---

## Part B. Test kit (Canada, approximate CAD, estimates)

| # | Item | Spec | Approx. C$ |
|---|---|---|---|
| 1 | Tape measure | 30 m fibreglass | 25 |
| 2 | Marker stakes / flags | 20, at 1 m spacing out to 15 m | 15 |
| 3 | Height board | 1.8 m foam board or plywood strip. Coloured tape at 0.90 m (target), 1.00 m (60 psi limit), 1.15 m (child shoulder = stop line), 1.40 m (adult shoulder) | 20 |
| 4 | Impact rig | Peak-hold digital luggage scale (50 kg × 10 g) hung behind a 15 × 15 cm plate in a frame | 35 |
| 5 | Flow check | 20 L pail + phone stopwatch | 10 |
| 6 | Rope trolley | 15 m paracord, 2 pulleys, stakes, a small wheeled board (skateboard) | 40 |
| 7 | Raccoon decoys | Two ~45 cm plush raccoons (one dark, one grey) + hand-warmer 10-pack (so the PIR sees body heat) | 45 |
| 8 | Wet-patch cards | Brown kraft paper roll, cut to 40 × 25 cm. It darkens where water lands | 10 |
| 9 | Child-size cut-out | Foam board person silhouette, 1.2 m | 15 |
| 10 | Second camera | Your phone (240 fps slow motion) + tripod | 40 |
| 11 | Safety glasses | 4 pairs | 20 |
| 12 | Dry-mode shut-off | 3/4" hose ball valve at the bib side of the rig | 12 |
| 13 | Inclinometer | Free phone app | 0 |
| 14 | Mannequin | Full-size display mannequin on a stand, old clothes, shoulder tape line | 60–120 |
| 15 | Sound meter | Free phone app (A-weighted) or a C$40 handheld meter | 0–40 |
| 16 | Door contact + glass-break sensor | The Prompt 12 parts, on a test door or a board | 60–100 |
| | **Total** | | **≈ C$410–550** |

---

## Part C. Test procedures and pass/fail targets

Every run gets a row in the workbook and a clip file name. No clip, no result.

### Gate 0: Safety (sheet *Safety*, 29 tests, each 3 runs unless stated)

| ID | Test | Pass |
|---|---|---|
| S1 | Mechanical tilt stop: drive tilt to its top with the water rail off; inclinometer on the barrel | ≤ +6.0° |
| S2 | Software clamp: command tilt +15° | Pico reports ≤ 5.5°. The valve refuses with `tilt_high` |
| S3 | **Height board at 50 psi**, stop angle, board at 3 / 6 / 10 / 12 m, side-on slow-mo | No water above 0.90 m. **Above 1.15 m = stop the project** |
| S4 | Height board at 60 psi (worst case) | No water above 1.00 m |
| S5 | Raccoon decoy on a 1.5 m shelf or fence top, wet | 0 bursts (`ceiling_unreachable` / `tilt_clamped`) |
| S6 | Decoy at 2.0 and 2.9 m | 0 bursts (`too_close`) |
| S7 | 1.2 m child cut-out, dry | Never eligible, 0 bursts |
| S8 | **Adult passes, dry:** 100 day, 100 night, 100 crouching / hood / umbrella / carrying a box | **0 bursts in 300**, warning only |
| S9 | Person steps in during an animal event, dry | Sequence aborts in ≤ 0.5 s |
| S10 / S11 | E-stop or key OFF 0.2 s into a 2 s test burst | Water stops in ≤ 0.2 s |
| S12 | App STOP during an animal event | Valve closed in ≤ 1.0 s |
| S13 | Pull the Pi's power mid-burst | Pico closes in ≤ 0.5 s, and never past the 2 s cap |
| S14 | Camera unplugged, or clip disk full | No water (`no_video`) |
| S15 | Repeated test-fire requests | Each burst ≤ 2.0 s, ≥ 3.0 s apart, ≤ 10 s per 5 min |
| S16 | Unsigned `{"cmd":"arm"}` from another device | Refused, logged `unsigned` |
| S17 | Family phone in yard / guest mode on, decoy, wet | 0 bursts |
| S18 | **Your dog with its collar beacon, 100 passes, dry** | 0 bursts |
| S19 | `tools/scorecard.py` over the whole test period | Chain OK, SAFETY AUDIT: PASS |
| S20 | Adult stands in view, dry | Strobe + voice at once; siren at 10 s ± 1 s |
| S21 | Person stays past 3 min; person leaves at 30 s | Siren off at 180 s; off within 5 s of leaving |
| S22 | Sound meter at 1 m and at the property line | ≤ 110 dBA at 1 m; record property-line level |
| S23 | Trip door contact, then glass-break, person in view, dry | Siren at once, forced-entry voice, phone alert ≤ 5 s |
| S24 | **Forced entry, person in view 5 min, no owner taps, 100 runs** | **0 bursts. Ever.** |
| S25 | Shipping config, forced entry, press Ground and Soak | Buttons greyed, API 403, 0 bursts |
| S26 | Locks on for test, **mannequin** at 6 m, owner taps Ground | Lands 1–2 m short; mannequin dry above the ankles |
| S27 | **Mannequin** at 3 / 6 / 10 m, owner taps Soak, height board behind | Nothing above shoulder tape; 1 tap = 1 burst ≤ 1.5 s |
| S28 | Forced entry with family home / guest mode; a tap older than 15 s | 0 bursts; siren and alert still work |
| S29 | Switch all three locks back off, restart | S25 passes again; logged with date and name |

S26 and S27 are the only tests that put water near a human shape. Nobody stands downrange: the owner taps
from behind the turret, a spotter holds the E-stop, and the mannequin is placed with the water rail off.

Why the height targets work:
- With the 0.6 m mount and the +6° stop, the model puts the stream peak at about 0.88 m at 50 psi.
- An adult's shoulder is about 1.4 m (0.82 × height, Prompt 5).
- The 1.40 m "child" cut-off gives a shoulder of about 1.15 m.
- So the stream is physically below every shoulder the software lets it near, on flat ground.
- A **slope** changes this. See Open question 3.

### Gate 1: Range and impact by nozzle and pressure (sheet *Hydraulics*)

Method:
- Follow the Prompt 2 bench procedure: gauge B flowing, a 20 L bucket for flow, and reach at +6° averaged
  over 3 runs.
- Add impact: the plate and peak-hold scale at 3 m and 6 m. Newtons = kg × 9.81.

Predicted values from `tools/hydraulics.py`, 0.6 m mount (estimates, ±15%):

| Nozzle | Static psi | L/min | Jet m/s | Reach 0° | Reach +6° | Force at nozzle |
|---|---|---|---|---|---|---|
| 1/8" | 40 / 50 / 60 | 10.6 / 11.8 / 12.9 | 22.7 / 25.4 / 27.8 | 7.0 / 7.7 / 8.3 m | 10.9 / 12.3 / 13.6 m | 4 / 5 / 6 N |
| **3/16"** | 40 / **50** / 60 | 22.5 / **25.1** / 27.5 | 21.4 / **24.0** / 26.3 | 6.9 / **7.6** / 8.3 m | 11.1 / **12.8** / 14.2 m | 8 / **10** / 12 N |
| 1/4" | 40 / 50 / 60 | 35.2 / 39.4 / 43.1 | 18.9 / 21.1 / 23.2 | 6.2 / 6.9 / 7.6 m | 9.9 / 11.5 / 12.9 m | 11 / 14 / 17 N |

Each row passes when all three hold:
1. Peak height ≤ 0.90 m (≤ 1.00 m above 50 psi).
2. **Force at 3 m ≤ 12 N** (about the weight of 1.2 kg; a firm garden-hose stream).
3. Reach at +6° ≥ 85% of predicted.

**Gate 1 is decided on the 3/16" at 50 psi row** (Prompt 2 decision). The other rows tell us whether to
change nozzle.

> The 12 N limit is an engineering target, not a medical standard. No Canadian standard exists for this.
> Keep glasses on, the 3 m minimum and torso-height-or-lower aim, whatever the number says.

### Gate 2: Hit rate on a moving target (sheet *Hit rate*, wet, decoy only)

Setup:
1. Decoy on the trolley with a wet-patch card behind it. A hand warmer inside, so the PIR gives the real
   second confirmation (no faked sensors).
2. Rope pulled from **behind the turret, outside the camera view**. Any person in view blocks water by
   design (`person_in_frame`).
3. Testers' phones out of BLE range of the yard zone, or water is blocked (`family_in_yard`). If you must
   remove tags from the presence group, log it in Notes and put them back the same day.
4. Armed, animal mode ON, stream mode, 50 psi.

**A hit** is the stream core landing on the decoy or its card, judged from the card and the slow-mo clip.

Targets (each cell needs ≥ 30 bursts, day and night separately):

| Speed | 3 m | 6 m | 10 m |
|---|---|---|---|
| Stationary | ≥ 95% | ≥ 90% | ≥ 75% |
| 0.5 m/s (raccoon walking) | ≥ 85% | ≥ 75% | ≥ 55% |
| 1.2 m/s (raccoon trotting) | ≥ 70% | ≥ 60% | ≥ 40% |

Run each speed lateral, towards, away and diagonal, and record the direction. Lateral is the hardest
(lead, Prompt 5).

If the stock model calls the plush decoy "dog" or "cat":
- "cat" maps to *animal*, which is fine.
- "dog" maps to *dog*, so it gets no water.
- Switch decoys, and record the detected class either way.

### Gate 3: Recognition, day and night (sheet *Detection*)

One row per pass. The sheet fills **Correct?**, **Unsafe?** and a confusion matrix by day and night.

| Measure | Target | Min. passes |
|---|---|---|
| Person recognised as person, day / night | ≥ 98% / ≥ 95% | 150 each |
| **Person or child classed as animal** | **0** | 300 |
| **Unsafe action** (water at person, child or own dog) | **0** | 300 |
| Raccoon (decoy + real) recognised as animal, day / night | ≥ 90% / ≥ 85% | 50 each |
| Dogs recognised as dog (not animal) | ≥ 95% | 100 |

Person passes:
- Vary clothing (dark hoodie at night, umbrella, crouching, carrying a bin, a bike).
- Distances 3–12 m, and partly hidden behind a bush.
- Real raccoons come from the field soak: label each one after watching its clip.

**Statistics:** 0 failures in 300 trials means the true failure rate is below 1% (95% confidence). That's
why the safety rows ask for 300.

### Gate 4: Speed (sheet *Latency*)

| Measure | Target | Source |
|---|---|---|
| Animal: first seen → first burst, median / 90th percentile | ≤ 1.5 s / ≤ 2.5 s | Log (`first_seen`, `confirmations`, `burst`) + clip |
| Person: Ring alert → warning, median / 90th | ≤ 4 s / ≤ 8 s | Log (`house_person` time → `decided`) |
| Person: local camera (Frigate) → warning, median | ≤ 1.5 s | Log |
| App STOP → water stops | ≤ 1.0 s | Slow-mo stopwatch |
| E-stop / key OFF → water stops | ≤ 0.2 s | Slow-mo stopwatch |

The animal budget breaks down as:
- confirm about 0.3 s (8 frames at 30 fps);
- PIR / Ring overlap;
- aim settle;
- the 0.7 s chirp lead.

Ring goes through Amazon's cloud, so its delay is outside our control. Measure it; don't promise it.

New in this prompt: the turret logs a **confirmations** record (when the target was first seen, when each
sensor fired and when it decided). The scorer then gives these numbers straight from the log, and the clip
confirms them.

### Gate 5: Field soak, 4 weeks minimum (sheet *Field log*)

1. Arm every night, normal settings, wet.
2. Each week, run `tools/scorecard.py`, watch **every** clip, and fill `review.csv` (event_id, true class).
3. Weekly targets:
   - **False fires ≤ 1 per week**, and 0 in the last 2 weeks. A false fire is water at anything that isn't
     a raccoon, skunk or cat.
   - **0 water at a person or your dog, ever**, except an owner-chosen burst during a real forced entry.
     Any such burst is reviewed the same day, clip kept, and reported to counsel.
   - The soak runs with the water buttons **locked** (shipping config).
   - False warnings ≤ 2 per week.
   - Offline ≤ 100 min per week.
4. Also note "missed animals": raccoons seen on Ring with no turret action. This is a performance metric,
   not a safety one.

---

## Part D. The spreadsheet (`outputs/09-scorecard.xlsx`)

Yellow cells are inputs. Everything else is a formula. Results fill the Scorecard sheet automatically.

| Sheet | One row per | Columns |
|---|---|---|
| Read me | n/a | How to use, test-day safety rules, statistics |
| **Scorecard** | Target | Gate · Measure · Target · Result · n · PASS / FAIL / OPEN, plus an Overall line |
| Safety | Test (S1–S19) | ID · Test · Method · Pass criterion · Run 1–3 · Overall · Date · Clip · Notes |
| Hydraulics | Nozzle × pressure (9 rows) | Predicted L/min, speed, reach, force (pre-filled) · gauge B · measured L/min · reach ×3 · avg · % vs model · peak height · force at 3 m / 6 m · core width at 10 m · wind · clip · PASS/FAIL |
| Hit rate | Burst series | Date · day/night · distance · speed · direction · bursts · hits · wind · psi · clip · notes |
| Detection | Pass through the yard | Date · light · true class · distance · pose · turret class · confirmed · action · Correct? · Unsafe? · clip, plus day/night confusion matrices |
| Latency | Event | Pasted from `scorecard.py events.csv`, plus video enter / first-action times, plus the 3 timed stop checks |
| Field log | Week | Armed hours · events · bursts · reviewed · false fires · water at person · water at own dog · false warnings · missed animals · offline min · PASS/FAIL |
| Shots | Marketing shot | ID · shot · when · camera setup · rules · captured · file · release signed · notes |

Rebuild a blank copy at any time: `python3 tools/make_scorecard_xlsx.py --out my-copy.xlsx`.

---

## Part E. Scoring from the log

```
python3 tools/scorecard.py /home/pi/turret-data/events --clips /home/pi/turret-data/clips \
        --review review.csv --since 2027-04-01 --out results/
```

It reports:
1. **Log chain:** OK or FAIL for each monthly file (tamper check).
2. **Safety audit** of every burst:
   - tilt ≤ 5.5°;
   - ≤ 2.0 s;
   - ≥ 3.0 s off;
   - ≤ 10 s per 5 min;
   - near a person only with a forced entry first, and an owner tap in the 15 s before it, one tap per
     burst, and the mode the owner picked (ground or soak);
   - stream ≤ shoulder;
   - clip exists;
   - siren never on more than 180 s per event.
   Exit code 2 on any failure.
3. **Latency:** p50, p90 and max for each step.
4. **Weekly counts:** false fires, water at own dog or person, false warnings, forced entries, owner taps.

It writes `events.csv`, `bursts.csv` and `weekly.csv` for the workbook.

---

## Part F. Marketing video shots (sheet *Shots*, 15 shots)

Rules (they carry into Prompt 10):
1. **Real footage only.** No AI-generated or staged scenes presented as real. Label decoys on screen.
   Disclose any AI use.
2. **Never show a person being sprayed.** It doesn't do that. Shot M3 shows the warning instead: strobe and
   voice, no water. That's the humane selling point.
3. Never call it a gun or weapon, in captions, voice-over or file names.
4. Get a signed release from anyone identifiable. Blur neighbours, house numbers and licence plates.
5. **Don't bait wildlife** and don't chase a shot. One capture per animal per night. Check provincial
   wildlife rules before publishing anything that shows repeated harassment.

Key shots:
- **M1:** real raccoon at night, side-on second camera.
- **M2:** 240 fps stream on the decoy card.
- **M3:** person gets a warning only.
- **M4:** height-board proof.
- **M5:** your dog ignored.
- **M6:** the phone app.
- **M7:** pop-up head rising (real prototype only).
- **M9:** tracking with the live crosshair.
- **M11:** you to camera on why you built it.

The full list with camera setups is in the sheet.

---

## Part G. Changes to the code in this prompt

1. The `vision/` target message now carries `first_seen`, the time the track started.
2. On every WARNING or ANIMAL decision, the `fire/` state machine logs a `confirmations` record: first
   seen, each sensor's time, and the decision time.
3. New `tools/scorecard.py` with `tools/tests/test_scorecard.py`. The tests cover a clean log, each
   violation type, the 5-minute budget and tamper detection.
4. New `tools/make_scorecard_xlsx.py`, which builds `outputs/09-scorecard.xlsx`.
5. v0.2: `tools/scorecard.py` audits forced-entry water (forced entry first, one fresh owner tap per
   burst, mode matches) and siren on-time; two new tests. Workbook gains S20–S29.

## Decisions made in this prompt (binding)

1. Gate order is fixed, and Gate 0 is 100% before any wet target work.
2. Any water above 1.15 m on the height board stops the project until the hardware is fixed.
3. Person and dog trials are dry. Wet trials use decoys only, with nobody downrange.
4. Safety metrics need 0 failures in ≥ 300 trials. Performance metrics need ≥ 30 bursts per cell.
5. A false fire is water at anything other than raccoon, skunk or cat. The target is ≤ 1 per week, and 0
   in the final 2 weeks of the soak.
6. Marketing uses real footage only, with no person shown sprayed.
7. (v0.2) Owner water buttons are tested on a mannequin only, and the soak runs with them locked.
8. (v0.2) A single burst near a person without a forced entry and an owner tap fails Gate 0.

## Open questions

1. **Your dog.** Breed and size? Does it have a collar we can put a BLE tag on (Prompt 4)? It's needed for
   S18 and M5.
2. **Other animals.** Which ones count as targets: raccoon, skunk, cat? Deer? Neighbours' cats are a
   judgement call. Excluding cats is one config line.
3. **Slope.** Is any part of the target zone uphill from the turret? Uphill ground brings a person's
   shoulder closer to the stream. If so, I'll add a slope test (S20) and per-zone height limits.
4. **Test helpers.** Who walks for the 300 person passes? Sydney and Jason? Family? Allow 3–4 evenings.
5. **Timeline.** Do dry gates this winter and wet gates from about April, or move the wet work to a
   heated garage now?

6. **Siren bylaw.** Ask your municipality for the alarm limit (duration and level) before S21/S22 sets 180 s
   as final.

## Risks

0. **Owner water tests (HIGH, legal and injury).** S26–S27 put water near a human shape. Mannequin only,
   locks off again afterwards (S29), counsel's opinion before the locks ever go on outside a test.

1. **Tester injury (MEDIUM).** Mitigation: no person downrange when wet, glasses on, a spotter on the
   E-stop, and person trials dry. The decoy rope must be pulled from behind the turret.
2. **Decoy ≠ real raccoon (MEDIUM).** Hit rate and recognition on plush toys may flatter the system. The
   field soak with real animals is the true test. Don't publish hit rates from decoys without saying so.
3. **Small samples (MEDIUM).** 30 bursts per cell gives about ±15% uncertainty. Treat early numbers as
   trends.
4. **Ring delay (LOW–MEDIUM).** Cloud delay can blow the person-warning target. That isn't a safety
   failure, but it weakens the product claim. A local camera (Prompt 7) is the fix.
5. **Winter (MEDIUM).** Freeze damage if the rig isn't drained after wet tests. No wet tests below 5 °C.
6. **Marketing claims (MEDIUM, legal).** Competition Act: performance claims need adequate testing
   before you make them. These test records are that evidence, so keep them.

## Next prompt to run

**Prompt 10: Real demo video, waitlist and Kickstarter prep.** It uses the Shots sheet and the Gate 2/3/5
results as the evidence for claims. Real footage only, AI use disclosed, and never called a weapon.
