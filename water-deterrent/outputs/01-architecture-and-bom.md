# Prompt 1: Bench Prototype Architecture and Final Parts List

**Status:** Draft v0.1, 2026-12-20. Written **without** Spec v0.1 or the Hark parts list (neither was
available). Rerun against them once they're in `knowledge/` and reconcile line by line.
**Revisions:** Prompt 2 changed the mount height, tilt stop and parts 11, 28, 31, 32, 34 (see `02-hydraulics.md` Part G).
**Prices:** all CAD, **estimates**, pre-tax, from typical Canadian retail in late 2026. Verify before buying.

---

## Part A: The plain-English version

1. **Two brains, not one.** A Raspberry Pi 5 does the smart work: sees, identifies, tracks, records video,
   and runs the phone app. A small, separate Raspberry Pi Pico chip does the safety work: it alone controls
   the motors and the water valve, and it enforces the hard limits (how high it can aim, how long a burst
   lasts, the cooldown, the kill switch). If the Pi crashes or gets hacked, the Pico still won't break the
   rules. This is the most important design decision in the build.
2. **The kill switch is a physical switch.** Hitting the red mushroom button cuts power to the motors and
   the valve through a relay. No software can override it. The Pi stays on so the video keeps recording.
3. **Two cameras, two jobs.** Your Ring camera watches the whole yard and gives the first "a person is
   here" signal. A second, narrower camera rides on the turret and does the aiming. A narrow lens matters:
   at 10 m, a wide lens turns a raccoon into a 15-pixel smudge.
4. **The water path is plain plumbing.** Hose bib, backflow preventer, filter, pressure regulator, gauge,
   flow meter, shock absorber (water-hammer arrestor), then a fast 12 V valve, then a flexible loop up to
   the nozzle.
5. **The aim is capped mechanically as well as in software.** A physical stop on the tilt bracket means
   the nozzle can't point above a fixed angle, even if every chip fails.
6. **Use a fast valve, not a sprinkler valve.** Irrigation valves take half a second to two seconds to open
   and close, so they can't pulse. The bench prototype needs a direct-acting solenoid. The product version
   (on the irrigation mainline) has to solve this differently. That goes to Prompts 2 and 11.

---

## Part B: Block diagram

```
 HOUSE SIDE
 ┌───────────────┐     ┌────────────┐     ┌──────────────────────┐
 │ Ring camera   │────►│ Ring cloud │────►│ Home Assistant (HA)  │
 └───────────────┘     └────────────┘     │ • person event       │
 ┌───────────────┐                        │ • family phones home?│
 │ Family phones │──── HA companion app ─►│ • arm schedule       │
 └───────────────┘                        └──────────┬───────────┘
                                                     │ MQTT over home Wi-Fi/Ethernet
 TURRET ENCLOSURE (IP66, on post)                    ▼
 ┌──────────────────────────────────────────────────────────────────────────────┐
 │  Camera Module 3 NoIR ──CSI──► RASPBERRY PI 5  ◄──PCIe── AI HAT+ (Hailo-8L)  │
 │  (on turret, narrow FOV)       "the smart brain"                             │
 │  850 nm IR illuminator         • detect + classify (person/animal/dog)       │
 │                                • track target, compute aim angles            │
 │                                • state machine (armed/warning/engage...)     │
 │                                • 30 s rolling video buffer, saves clips      │
 │                                • phone web app                               │
 │                                │ GPIO ──► strobe (via relay), I2S ──► speaker│
 │                                │                                             │
 │                                │ UART: aim angles, fire request, heartbeat   │
 │                                ▼                                             │
 │                    RASPBERRY PI PICO 2  "the safety brain"                   │
 │                    • generates pan + tilt servo signals, clamps tilt         │
 │                    • only thing that can open the valve                      │
 │                    • enforces max burst + cooldown + daily cap               │
 │                    • reads key switch and E-stop state                       │
 │                    • no heartbeat from Pi for 500 ms → valve shut, hold aim  │
 │                       │ PWM          │ PWM          │ gate                   │
 │                       ▼              ▼              ▼                        │
 │                   Pan servo      Tilt servo     MOSFET ──► 12 V solenoid     │
 │                                  (hard stop)    (flyback diode on coil)      │
 │                                                                              │
 │  POWER: 12 V PSU ─► fuse block ─┬─► E-STOP RELAY ─┬─► 6.8 V buck ─► servos   │
 │         (GFCI outlet)           │                 └─► 12 V ─► valve, strobe  │
 │                                 └─► 5 V buck ─► Pi 5 (+ Pico via Pi USB)     │
 │                                     (Pi stays on during E-stop: keeps video) │
 └──────────────────────────────────────────────────────────────────────────────┘

 WATER PATH (left to right)
 Hose bib ► vacuum breaker ► filter ► pressure regulator ► gauge ► flow meter ►
 water-hammer arrestor ► 12 V NC solenoid ► braided flex loop + brass swivel ► nozzle
```

---

## Part C: How data flows from detection to water

| Step | What happens | Who does it | Target time |
|------|--------------|-------------|-------------|
| 1 | Owner arms the system (phone app **and** physical key switch both in ARMED) | Owner, Pi, Pico | — |
| 2 | Ring sees a person, sends `motion.human` to HA, HA publishes MQTT `house/person` | Ring, HA | 2–10 s (cloud lag, estimate) |
| 3 | HA checks family phones. Any family phone home and unknown status → publish `suppress` | HA | <1 s |
| 4 | Pi wakes the turret pipeline (it runs continuously; this raises its priority) | Pi | — |
| 5 | Turret camera + Hailo detects and classifies. Needs N consecutive frames (e.g. 8 of 10) | Pi + Hailo | 0.5 s at 15–30 fps |
| 6 | **Double confirmation check:** house event (step 2) **AND** turret detection (step 5) within a 20 s window | Pi | — |
| 7 | Do-not-fire check: face/appearance match to family, dog re-ID, `suppress` flag | Pi | <0.1 s |
| 8 | WARNING: strobe + voice "You are on camera. Leave now." Clip recording starts | Pi | ≥3 s, owner-set |
| 9 | Target still present → Pi sends `FIRE_REQUEST(mode, duration)` + aim angles to Pico | Pi | — |
| 10 | Pico checks key switch, E-stop relay, heartbeat, burst budget, cooldown, tilt limit. Any fail → refuse and report | Pico | <10 ms |
| 11 | Pico opens the valve (stream or pulse pattern) for at most the burst cap (e.g. 3 s) | Pico | valve opens in ~50 ms |
| 12 | Pi keeps tracking and streams new angles. Pico slews the servos within limits | Pi → Pico | 30–50 Hz updates |
| 13 | Burst ends → COOLDOWN (e.g. 10 s). Re-engage only if target still present and budget left | Pico + Pi | — |
| 14 | Event logged: timestamp, classes, confidences, both confirmations, burst lengths, clip file | Pi | — |
| 15 | Animal path: Ring confirmation not required for **animals only**. Short gentle bursts, no voice | Pi + Pico | — |

The rule the Pico enforces no matter what the Pi says: **no armed key, no E-stop power, or no heartbeat
means no water.**

---

## Part D: Final bill of materials

| # | Part | Exact spec | Qty | Canadian supplier type | Est. CAD | Why |
|---|------|-----------|-----|------------------------|---------:|-----|
| **Compute and vision** |||||||
| 1 | Raspberry Pi 5 | 8 GB RAM | 1 | Authorized Pi reseller (PiShop.ca, CanaKit, Elmwood) | 115 | Main brain. Runs detection, tracking, video, web app |
| 2 | Raspberry Pi AI HAT+ | 13 TOPS (Hailo-8L), PCIe | 1 | Authorized Pi reseller | 100 | Runs YOLO-class detection at 30+ fps; the Pi CPU alone manages ~3–5 fps |
| 3 | Pi 5 Active Cooler | Official | 1 | Authorized Pi reseller | 7 | Pi + HAT throttle in a sealed box without it |
| 4 | microSD | 64 GB, A2, U3 (SanDisk Extreme) | 1 | Amazon.ca, Best Buy, Staples | 20 | OS + video clips. Move to NVMe later if clips pile up |
| 5 | Camera Module 3 NoIR | 12 MP IMX708, standard lens (~66° horiz.), autofocus, no IR filter | 1 | Authorized Pi reseller | 38 | Turret aiming camera. NoIR sees the IR light at night. Standard lens, not wide (see Part A, step 3) |
| 6 | Pi 5 camera cable | 22-pin to 15-pin, 500 mm | 1 | Authorized Pi reseller | 6 | Pi 5 uses the small connector. Extra length for turret movement |
| 7 | IR illuminator | 850 nm, 12 V DC, ~30 m, photocell, IP66 | 1 | Amazon.ca, security camera shops | 30 | Night vision. 850 nm shows a faint red glow. 940 nm is invisible but halves the range |
| 8 | Raspberry Pi Pico 2 | RP2350, with headers | 1 | Authorized Pi reseller | 9 | Safety controller. Owns valve + servos, enforces limits |
| **Motion** |||||||
| 9 | High-torque servo | 35 kg·cm, metal gear, 180°, 6.8 V (e.g. DS3235SG class) | 2 | RobotShop (Montreal), Amazon.ca | 64 | Pan + tilt. Nozzle reaction force at 60 psi is ~2 kg. Gear sized with margin |
| 10 | Pan-tilt bracket | Aluminum, standard-servo, with pan thrust bearing | 1 | RobotShop, Amazon.ca | 35 | The bearing carries hose weight so the servo shaft doesn't |
| **Valve and safety** |||||||
| 11 | Solenoid valve | 12 V DC, normally closed, **direct-acting**, 3/4" NPT brass, rated ≥100 psi, 0 psi minimum | 1 | Amazon.ca (U.S. Solid class), industrial supply | 55 | Opens in ~50 ms, works at any pressure. Final size confirmed in Prompt 2 |
| 12 | MOSFET driver module | Logic-level N-channel, ≥10 A (IRLZ44N class), 3.3 V gate OK | 1 | Amazon.ca, Digi-Key Canada | 8 | Lets the Pico switch the valve coil |
| 13 | Flyback diodes | 1N5408 (3 A) or SS54 Schottky, pack | 1 | Digi-Key Canada, Amazon.ca | 2 | Absorbs the coil kick when the valve closes. Without it the MOSFET dies |
| 14 | Automotive relay + socket | 12 V coil, 30/40 A SPST (Bosch-style) | 1 | Canadian Tire, Princess Auto | 12 | E-stop relay. Coil wired through the E-stop. Fails safe if a wire breaks |
| 15 | E-stop button | 22 mm, red mushroom, twist-release, 1 NC contact | 1 | Princess Auto, Amazon.ca, Digi-Key | 20 | The manual kill switch. NC = a cut wire also stops it |
| 16 | Key switch | 22 mm, 2-position, key removable in OFF | 1 | Amazon.ca, Digi-Key | 15 | Physical arm-enable. Phone alone can't arm it |
| 17 | Strobe | 12 V LED, amber or white, IP65 | 1 | Princess Auto, Amazon.ca | 20 | Warning stage |
| 18 | Speaker + amp | MAX98357A I2S amp + 3–5 W weatherproof speaker | 1 set | Elmwood, Amazon.ca | 30 | "You are on camera, leave now" |
| **Power** |||||||
| 19 | 12 V power supply | Mean Well LRS-150-12 (12 V, 12.5 A) | 1 | Digi-Key Canada, Mouser | 45 | Main supply. Indoor-rated, so it lives inside the box, on a GFCI outlet |
| 20 | 5 V buck converter | 12 V → 5.1 V, 5 A, USB-C output | 1 | Amazon.ca, Pololu via RobotShop | 25 | Powers the Pi. 5 A avoids Pi 5 under-voltage warnings |
| 21 | Servo buck converter | 12 V → 6.8 V adjustable, ≥10 A | 1 | Amazon.ca | 25 | Servos stall-spike to 3+ A each. Separate rail keeps the Pi from browning out |
| 22 | Fuse block + fuses | 6-way blade, ATO fuses 1–15 A | 1 | Canadian Tire, Princess Auto | 20 | One fuse per branch |
| **Enclosure and wiring** |||||||
| 23 | Enclosure | IP66 ABS/PC, ~300×200×150 mm, with backplate | 1 | Princess Auto, Amazon.ca, Digi-Key | 45 | Weatherproof home for the electronics |
| 24 | Cable glands | Nylon IP68, M16/M20 assortment | 1 kit | Amazon.ca | 15 | Every cable entry sealed |
| 25 | Wiring kit | 18 AWG + 22 AWG silicone wire, WAGO 221 lever nuts, ferrules, heat-shrink, JST connectors | 1 lot | Home Depot, Amazon.ca, Princess Auto | 45 | Reliable connections without a soldering marathon |
| **Plumbing** |||||||
| 26 | Hose bib vacuum breaker | 3/4" GHT, ASSE 1011 | 1 | Home Depot, RONA, Lowe's | 12 | Backflow protection. Required by plumbing code on potable supply |
| 27 | Inline filter | 3/4" GHT, mesh screen | 1 | Home Depot, Amazon.ca | 15 | Grit jams solenoids and scars nozzles |
| 28 | Pressure regulator | Adjustable 25–75 psi, 3/4", with gauge port | 1 | Plumbing supply, Amazon.ca | 35 | Lets you test 40/60/80 psi and cap output pressure |
| 29 | Pressure gauge | 0–100 psi, glycerin-filled, 1/4" NPT | 1 | Princess Auto, Home Depot | 20 | Know your real pressure under flow |
| 30 | Flow meter | Digital inline garden-hose meter, L/min | 1 | Amazon.ca, Canadian Tire | 30 | Measures real flow per nozzle (Prompt 2) |
| 31 | Water-hammer arrestor | 3/4", ASSE 1010-rated, piston type | 1 | Home Depot, plumbing supply | 25 | Fast valve closing slams the pipes. This absorbs it. Spec confirmed in Prompt 2 |
| 32 | Nozzles | Smooth-bore brass tips, 1/8", 3/16", 1/4", 5/16", 3/8" | 1 set | Fire/irrigation supply, Amazon.ca (estimate; may need machining) | 25 | Test range vs tightness |
| 33 | Hose and fittings | 5/8" or 3/4" hose, 600 mm braided flex connector, brass swivel, adapters, PTFE tape | 1 lot | Home Depot, RONA | 55 | Flex loop lets the turret move freely |
| **Mount** |||||||
| 34 | Post | 4×4 pressure-treated + post anchor, or heavy tripod | 1 | Home Depot, RONA | 40 | Bench prototype mount at ~1.2 m |
| | **Subtotal (pre-tax, estimate)** | | | | **1,063** | |
| | Shipping, mixed suppliers (estimate) | | | | ~40 | |
| | **Total before tax** | | | | **~1,103** | Under C$1,200 |
| | With 13% HST (Ontario) | | | | ~1,246 | Over C$1,200 with tax. Swaps below fix that |

A CSV copy of this table is in `01-bom.csv` for Excel.

### Cheaper swaps

| Swap | Saves | Trade-off | Verdict |
|------|------:|-----------|---------|
| Pi 5 **4 GB** instead of 8 GB | ~30 | Fine for detection + web app. Tight if you add heavy recording later | **Do it** |
| Skip the IR illuminator until night testing (Phase 2) | ~30 | Daytime only for the first weeks | **Do it**, buy later |
| Skip the flow meter. Use a bucket and stopwatch | ~30 | Slower, less precise | **Do it** |
| Reuse your own hose and fittings | ~30 | None | **Do it** |
| Use an existing fence post or deck rail | ~40 | Fixed location | **Do it** |
| 25 kg·cm servos instead of 35 | ~20 | Less margin against nozzle kick at 80 psi | Skip. Not worth it |
| Pi AI Camera (IMX500, ~C$100) replaces HAT+ and camera | ~38 | No NoIR version, weaker models, slower on custom classes | Skip |
| Drop the Pico and run safety on the Pi | ~9 | Safety then depends on Linux not crashing | **Never** |

Taking the five "Do it" swaps: **~C$943 before tax, ~C$1,065 with HST.** Under budget, with ~C$135 left
for the parts Prompt 2 will probably change (valve size, nozzles).

---

## Part E: Build steps (bench order)

1. Order Parts D 1–8 and 19–25. Flash the Pi and confirm the camera + HAT+ run a stock detector (Prompt 4).
2. Wire power on the bench: PSU → fuse block → E-stop relay → bucks. Test the E-stop cuts the servo and
   valve rails while the Pi stays on (Prompt 3).
3. Mount servos in the bracket. Fit the **mechanical tilt stop** at +6° above horizontal (nozzle at 0.6 m, per Prompt 2) before any water.
4. Flash the Pico safety firmware (Prompt 6). Prove with no water: no key = no valve, E-stop = no valve,
   unplug the Pi UART = valve closes within 500 ms.
5. Plumb the water path **dry**, then pressure-test with the valve closed. Check for leaks at 80 psi.
6. First water: fixed aim, manual test burst from the app, into an empty yard. Measure range (Prompt 2).
7. Only then enable tracking (Prompt 5), then the full state machine (Prompt 6).

---

## Part F: Decisions this draft locks in (later prompts inherit them)

1. Pi 5 + AI HAT+ for vision. Pico 2 as the independent safety controller that owns the valve and servos.
2. Hardware E-stop through a fail-safe relay. Pi stays powered for logging.
3. Physical key switch + app both required to arm.
4. ~~Mechanical tilt stop at +5° above horizontal.~~ **Revised by Prompt 2:** nozzle mounted at 0.6 m, mechanical stop at +6° (stream never rises above 0.88 m). See `02-hydraulics.md` Part C.
5. Narrow-FOV NoIR camera on the turret. Ring is the wide-area camera.
6. Direct-acting 12 V NC solenoid for the bench. No irrigation valves until the product phase.

---

## Open questions

1. **Where are Spec v0.1 and the Hark parts list?** This draft is built without them. Drop them in
   `knowledge/` and I'll reconcile.
2. **Which province?** It affects tax, bylaws and the plumbing code details.
3. **Mount height and coverage zone.** How far is the farthest spot you want covered: 6 m? 10 m? It drives
   the camera lens and nozzle choice.
4. **Home Assistant:** do you have one running already, or does it go on this Pi or a separate box? I
   recommend a separate box (HA Green, ~C$170, not in this BOM).
5. **Ring developer API:** confirm your account can access it. Availability and event names get verified
   in Prompt 7. If it isn't available, the fallback is RTSP/ONVIF (option c).
6. **Raccoons:** stock detection models (COCO) know person, cat, dog, bird and bear. **They don't know
   raccoon.** Is a custom-trained model in scope (Prompt 4), or do we treat "unknown animal" as the
   raccoon class for v0.1?
7. **Human mode in v0.1:** warning-only (strobe + voice + video), or water too? See Risk 1.

## Risks

1. **Legal: spraying a person (HIGH).** This is the biggest risk in the product, bigger than any
   engineering problem.
   - **s.265 (assault):** intentionally applying force to someone without consent, directly or
     indirectly, can be assault. Water counts as force. "They were trespassing" isn't automatically a
     defence.
   - **s.35 (defence of property):** allows reasonable acts against someone who is on or taking your
     property, but reasonableness is judged on the circumstances. An automated device can't make that
     judgment, so the owner carries it.
   - **s.247 (traps):** it's an offence to set a device likely to cause death or bodily harm. A
     regulated soak arguably isn't, but a high-pressure jet to the eye at close range, or a slip-and-fall
     on wet ground, can bring it into play.
   - Civil exposure under provincial occupiers' liability law, plus privacy issues if the camera covers a
     sidewalk or a neighbour's yard.
   - **My recommendation:** ship v0.1 with **water on animals only, warning-only on people.** Get a
     written opinion from a Canadian criminal-defence lawyer before enabling water on humans, even for
     testing on anyone but consenting team members. Animal deterrent sprinklers are an established
     category, so that market carries far less legal friction. I'm not a lawyer, so treat this as a flag
     for counsel, not advice.
2. **Eye and face injury (HIGH).** A tight 1/8"–1/4" jet at 80 psi and 1–2 m can hurt an eye. Controls:
   cap the pressure at the regulator (Prompt 2 sets the number), set a **minimum engagement distance**
   (e.g. no water under 3 m), and aim at the torso centre, never the head.
3. **Children and crouching adults (HIGH).** "Below shoulder height" moves with the person. A child's
   face sits at an adult's chest height. Tilt clamping must use the detected person's own box, not a fixed
   angle, and must model that the stream arcs. Small detected persons should be treated as
   warning-only. Prompt 5 has to solve this properly.
4. **Mains power near water (MEDIUM).** The 120 V supply must plug into a GFCI outlet, with the PSU inside
   the sealed box or under cover. Prompt 3 covers the outdoor version.
5. **Backflow (MEDIUM).** Connecting to potable water requires backflow prevention. The vacuum breaker
   (part 26) handles the bench. The product version needs a proper irrigation backflow preventer, which
   most Canadian municipalities already require.
6. **Valve for the product version (MEDIUM).** Mainline irrigation valves are slow and can't pulse. The
   pop-up product needs a fast valve at the head or a different pulsing method. That's a design gap and a
   possible patent angle (Prompts 2 and 11).
7. **Ring latency (MEDIUM).** Cloud events can lag 2–10 s or drop. If Ring is down, the double
   confirmation fails safe (no water on humans), but you lose the human warning too. Decide whether
   the turret alone can trigger the **warning** stage.
8. **Prices (LOW).** All estimates. Servos, valves and nozzles vary widely by seller.

## Next prompt to run

**Prompt 2: Water and Hydraulics.** It sets the nozzle size, the regulator cap and the final solenoid
size, which may change parts 11, 28, 31 and 32 above.
