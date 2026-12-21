# Prompt 2: Water and Hydraulics

**Status:** Draft v0.1, 2026-12-21. All numbers come from the model in `tools/hydraulics.py`.
**Every range and flow figure is an estimate (±15% at flat angles, wider at steep angles) until the
backyard test in Part F replaces it.** Prices are CAD estimates, pre-tax.

---

## Part A: Plain-English summary

1. **Pick the 3/16" nozzle, not a bigger one.** On a normal 3/4" house supply, bigger nozzles pull so much
   water that the house pressure sags, and the stream goes *shorter*, not longer. The 3/16" tip
   (4.8 mm) gives the longest flat reach, the tightest stream, half the water and half the pipe shock of
   the 1/4" tip.
2. **Cap the pressure at 50 psi.** Set the regulator to 50 psi. That gives about 43 psi at the nozzle, a
   flat reach of 10–14 m, and a push on the target like a firm garden-hose jet. Going to 80 psi adds only
   about 2–3 m of reach and raises eye-injury risk. Not worth it.
3. **The aim limit sets the range, not the pressure.** Because we never aim up, the stream falls to the
   ground long before it runs out of push. Pressure is a minor lever. Mount height and tilt angle are
   the big ones.
4. **Mount the nozzle low: 0.6 m, not 1.2 m.** This is a change from Prompt 1. From 1.2 m, even a slight
   upward tilt sends the stream through 1.3–1.4 m high, which is a child's face. From 0.6 m with a +6°
   physical stop, the stream **never rises above 0.88 m anywhere along its path** and still reaches about
   13 m. That also matches the product, which is a pop-up head at ground level.
5. **Make pulses with a spinning chopper disc, not the valve.** Clicking a solenoid on and off 3–10
   times a second slams the pipes (water hammer) thousands of times an hour and is faster than this class
   of valve can reliably switch. Instead, keep the valve open and spin a slotted disc in front of the
   nozzle. It slices the jet into pulses at any rate, with zero pipe shock. Cost is about C$50. It's also
   a patent angle (Prompt 11).
6. **A 3-second burst uses about 1.25 L of water.** The water bill is a non-issue.

---

## Part B: Stream range and flow by nozzle and pressure

Assumptions (edit them in `tools/hydraulics.py`):

1. 3/4" service. Supply losses (service line, ~15 m hose, regulator droop, valve) are modelled as
   0.15 psi per gpm² (**estimate**; Part F calibrates it).
2. Smooth-bore tip, discharge coefficient 0.96.
3. Nozzle 1.2 m above ground for this table (so it compares with Prompt 1). The low-mount numbers are in
   Part C.
4. Reach = where the stream lands. "Max" is the steepest-angle reach, shown only for reference. **We will
   never aim that high.**

| Nozzle | Static psi | Psi at nozzle | Flow gpm | Flow L/min | Jet m/s | Reach 0° | Reach +5° | Reach +10° | Max (angle) |
|-------:|-----------:|--------------:|---------:|-----------:|--------:|---------:|----------:|-----------:|------------:|
| 1/8"   | 40 | 39 | 2.8 | 10.6 | 22.7 | 9.4 | 12.1 | 14.6 | 20 m (36°) |
| 1/8"   | 60 | 58 | 3.4 | 12.9 | 27.8 | 11.1 | 14.7 | 17.8 | 24 m (35°) |
| 1/8"   | 80 | 78 | 3.9 | 14.9 | 32.1 | 12.4 | 16.7 | 20.3 | 27 m (34°) |
| **3/16"** | 40 | 35 | 5.9 | 22.5 | 21.4 | 9.4 | 12.5 | 15.5 | 24 m (38°) |
| **3/16"** | **50** | **43** | **6.6** | **25.1** | **24.0** | **10.4** | **14.0** | **17.6** | 26 m (37°) |
| **3/16"** | 60 | 52 | 7.3 | 27.5 | 26.3 | 11.3 | 15.5 | 19.4 | 29 m (37°) |
| **3/16"** | 80 | 69 | 8.4 | 31.8 | 30.3 | 12.8 | 18.0 | 22.7 | 33 m (36°) |
| 1/4"   | 40 | 27 | 9.3 | 35.2 | 18.9 | 8.6 | 11.3 | 14.2 | 23 m (40°) |
| 1/4"   | 60 | 41 | 11.4 | 43.1 | 23.2 | 10.4 | 14.3 | 18.2 | 29 m (39°) |
| 1/4"   | 80 | 54 | 13.2 | 49.8 | 26.8 | 11.8 | 16.8 | 21.6 | 34 m (38°) |
| 5/16"  | 40 | 18 | 12.0 | 45.4 | 15.6 | 7.3 | 9.3 | 11.5 | 19 m (41°) |
| 5/16"  | 60 | 28 | 14.7 | 55.6 | 19.1 | 8.9 | 11.8 | 14.9 | 25 m (41°) |
| 5/16"  | 80 | 37 | 17.0 | 64.2 | 22.1 | 10.1 | 13.9 | 17.9 | 30 m (40°) |
| 3/8"   | 40 | 12 | 13.7 | 52.0 | 12.4 | 5.9 | 7.2 | 8.7 | 14 m (41°) |
| 3/8"   | 60 | 18 | 16.8 | 63.7 | 15.2 | 7.2 | 9.2 | 11.3 | 19 m (41°) |
| 3/8"   | 80 | 23 | 19.4 | 73.6 | 17.6 | 8.3 | 10.8 | 13.6 | 24 m (41°) |

How to read it:

1. Look at the "psi at nozzle" column. The 3/8" tip at 60 psi static only sees 18 psi at the nozzle
   because the house can't supply 17 gpm. Big tips starve.
2. At flat angles, 1/8" and 3/16" tie for reach, but 3/16" carries twice the water. That means a heavier
   hit and a stream that holds together better in wind. **3/16" is the sweet spot.**
3. If your measured supply is stiffer than assumed (calibrated K well below 0.15), 1/4" becomes
   competitive. Part F tells you.

### Solid stream vs pulsing (3/16" at 50 psi static)

Pulses come from the chopper disc at 50% duty, so half the jet passes and half is blocked.

| Mode | Slug length in flight | Est. reach vs solid | Water per 3 s burst | Feel on target |
|------|----------------------:|--------------------:|--------------------:|----------------|
| Solid stream | continuous | 100% | 1.25 L | Steady push |
| 3 Hz | ~4.0 m | ~90–95% | 0.63 L | Distinct thumps |
| 5 Hz | ~2.4 m | ~85–95% | 0.63 L | Rapid thumps. Best for animals (estimate) |
| 10 Hz | ~1.2 m | ~80–90% | 0.63 L | Buzzing spray. Less startling than 3–5 Hz |

Pulsed reach is shorter because each slug's front and back ends break up faster. **The pulse reach
numbers are rough estimates. Measure them in Part F.**

---

## Part C: Low mount and the aim ceiling (the important table)

Nozzle 3/16" at 50 psi static. "Highest point" = the highest the stream rises **anywhere between the
nozzle and where it lands**. That's the number that matters for the "never above shoulder height" rule.

| Nozzle height | Tilt 0° | +2° | +4° | +6° | +8° |
|--------------:|---------|-----|-----|-----|-----|
| 0.4 m | 6.3 m / 0.40 m | 8.1 / 0.43 | 10.0 / 0.53 | 11.9 / 0.68 | 13.7 / 0.88 |
| **0.6 m** | 7.6 / 0.60 | 9.3 / 0.63 | 11.0 / 0.73 | **12.8 / 0.88** | 14.5 / 1.08 |
| 0.8 m | 8.7 / 0.80 | 10.2 / 0.83 | 11.9 / 0.93 | 13.5 / 1.08 | 15.1 / 1.28 |
| 1.0 m | 9.6 / 1.00 | 11.1 / 1.03 | 12.6 / 1.13 | 14.2 / 1.28 | 15.7 / 1.48 |
| 1.2 m (Prompt 1) | — | — | — | — | +5°: peaks 1.40 m at 4 m out ✗ |

Format: reach / highest point.

**Decision:** nozzle at **0.6 m**, mechanical tilt stop at **+6°**. Reach is about 12.8 m and the stream
peaks at 0.88 m. For reference, shoulder height is roughly 0.9 m for a 6-year-old and 1.3–1.5 m for an
adult (approximate). The ceiling holds **even if all software fails**. Prompt 5 still clamps tilt per
target, but the hardware stop is the backstop that keeps every possible stream below a small child's
shoulder.

What this changes from Prompt 1:

1. Decision F4 changes. The tilt stop goes from +5° to +6°, and the nozzle mount drops to 0.6 m. The
   camera can stay on the turret at 0.6 m; Ring covers the high, wide view.
2. The post (part 34) gets shorter, or becomes a ground stake. This saves money.

---

## Part D: Recommended nozzle and valve

### Nozzle

1. **Spec:** solid-stream (straight-jet) nozzle, **3/16" (4.8 mm) orifice**, smooth tapered bore, 1/4"
   male NPT, brass or stainless.
2. **Where to buy:** industrial spray-nozzle distributors (Spraying Systems Co. and BETE both sell
   solid-stream series through Canadian distributors), or a machine shop drilling and reaming a brass 1/4"
   NPT plug. **Estimate C$20–30 each.** Confirm the part number with the distributor.
3. **Also buy 1/8" and 1/4" tips** of the same series for the comparison test.
4. Don't use a garden-hose "jet" setting nozzle. Its bore isn't smooth, and the stream fans out early.

### Solenoid valve (tightens part 11 from Prompt 1)

1. **Spec:** 12 V DC, normally closed, brass, 3/4" NPT, **zero-pressure-differential** (semi-direct /
   assisted-lift) type, **Cv ≥ 4**, rated ≥ 150 psi, NBR or EPDM seat, continuous-duty coil, published
   response ≤ 100 ms open. Estimate C$55 (Amazon.ca, industrial suppliers).
2. **Why Cv ≥ 4:** the 3/16" nozzle flows 6.6 gpm. A Cv of 4 drops only about 2.7 psi across the valve.
   Smaller "direct-acting" valves often have tiny orifices (under 1/8") that would choke the nozzle.
3. **Why not an irrigation valve:** those are pilot-operated and take roughly 0.5–2 s to open or close.
   That's fine for on/off, but useless for timing a burst to a moving target.
4. **Valve job = on/off only.** Bursts of 0.5–3 s, at most 1 cycle per second. Pulsing is the chopper's
   job.

### Jet chopper (new part, for 3–10 Hz pulsing)

1. **What it is:** a 60–80 mm aluminum or 3D-printed disc with 3 evenly spaced slots, on a 12 V geared DC
   motor (~300 rpm), mounted 10–20 mm in front of the nozzle. A small shroud catches the blocked water
   and drips it straight down.
2. **Pulse rate** = rpm × slots ÷ 60. So 3 slots at 60 rpm = 3 Hz, at 100 rpm = 5 Hz, at 200 rpm = 10 Hz.
   The Pico sets rpm by PWM, and a Hall sensor confirms the speed.
3. **Fail-safe:** if the motor stalls, the jet is either blocked (safe) or passes as a solid stream
   (still under the burst cap). Neither outcome is worse than solid mode.

---

## Part E: Water hammer and where the instruments go

### Plain English

Water moving in a pipe is a heavy column. Stop it suddenly and it slams against the closed valve, the way
a train hits a buffer. That pressure spike (water hammer) bangs pipes, loosens fittings and fatigues the
valve.

### Numbers

| Case | Pipe water speed | Worst-case surge (instant close, rigid copper) |
|------|-----------------:|------------------------------------------------:|
| 3/16" at 50 psi | 1.2 m/s | ~210 psi on top of line pressure |
| 1/4" at 60 psi | 2.1 m/s | ~365 psi |
| 3/8" at 80 psi | 3.6 m/s | ~620 psi |

1. These come from the Joukowsky equation (surge = density × wave speed × velocity change). They're the
   ceiling for a rigid pipe. Hose sections stretch and soak up much of it, so real spikes are typically far
   lower. Plan for the ceiling anyway.
2. A solenoid closes in about 20–100 ms, which counts as "instant" for short runs. So every close is a
   full hammer event. That's why pulsing with the valve is a bad idea: at 5 Hz it's about 18,000 hammer
   events an hour.
3. The 3/16" choice cuts surge roughly in half compared with 1/4".

### Water-hammer arrestor spec (refines part 31)

1. **Type:** sealed piston arrestor, certified **ASSE 1010**, size **A** (the smallest size, suited to a
   single fixture).
2. **Connection:** 1/2" or 3/4" male NPT on a brass tee. Rated ≥ 150 psi working.
3. **Placement:** on a tee **within 1.8 m (6 ft) upstream of the solenoid**, mounted vertically, on the
   house side of the valve.
4. **Price:** about C$25 for the arrestor plus about C$8 for the tee (estimate). Plumbing aisle at Home
   Depot, RONA or Lowe's.

### Line order and instrument placement

```
Hose bib
 └► Vacuum breaker (backflow, code)
   └► Inline filter
     └► Pressure regulator (set 50 psi)
       └► Flow meter            ← measures steady flow (solid mode only; useless for pulses)
         └► Gauge A (tee)       ← supply pressure: static and while flowing
           └► Arrestor (tee, ≤1.8 m before valve, vertical)
             └► 12 V NC solenoid
               └► Braided flex loop + brass swivel (turret movement)
                 └► Gauge B (tee, right behind nozzle)  ← TRUE nozzle pressure. The one that matters.
                   └► 3/16" nozzle
                     └► Chopper disc + shroud
```

1. **Gauge A** tells you what the house plus regulator delivers.
2. **Gauge B** tells you what the nozzle actually sees. Range, impact and safety all follow gauge B. Add a
   second 0–100 psi glycerin gauge and a 1/4" brass tee: about C$28 (estimate).
3. The flow meter is optional (cheaper swap from Prompt 1). The bucket test in Part F is as good.

---

## Part F: Backyard range test

### Safety first (every session)

1. Nobody downrange. Mark the test lane with stakes and tape.
2. Safety glasses for everyone present.
3. A second person holds the E-stop.
4. Start every new nozzle at 40 psi and step up.
5. Mains PSU on a GFCI outlet. Electronics box closed.

### Setup

1. Lay a tape measure straight out from the nozzle. Put a stake every 1 m, out to 16 m.
2. Fix the nozzle at **0.6 m height** on the bench rig. Lock the turret (no tracking yet).
3. Make a target board: 60 × 60 cm plywood or cardboard, a 5 cm grid drawn on it, on a stand with its
   centre at 0.6 m.
4. Get a 20 L bucket with a marked level, a stopwatch, and a phone that can shoot slow-motion (240 fps)
   video on a tripod, side-on.
5. Make a 30 cm funnel or a cut-down jug for the "hit density" check, plus a measuring cup.

### Steps (repeat for each nozzle: 1/8", 3/16", 1/4")

1. **Static pressure:** valve closed, read gauge A. Record it.
2. **Set the regulator** to 40 psi static.
3. **Flow:** open the valve with the nozzle aimed into the bucket. Time how long 20 L takes.
   Flow (L/min) = 20 ÷ seconds × 60. Read gauges A and B **while flowing**.
4. **Calibrate the model:** run
   `python3 tools/hydraulics.py calibrate <static psi> <gauge B flowing psi> <flow L/min>`. Paste the K
   value into the script and rerun. Every table above updates to your house.
5. **Reach at 0°:** 3 s burst. Note the last stake with a solid splash (ignore mist). Repeat 3 times and
   average.
6. **Reach at +6°** (the hard stop): same as step 5.
7. **Tightness:** put the target board at 5 m, then 10 m. Film a burst in slow motion. Count how many grid
   squares the core of the stream covers. "Tight" = core under 10 cm across at 10 m (target, to be
   confirmed in Prompt 9).
8. **Hit density:** hold the funnel at 6 m and 10 m. Measure mL collected in a 3 s burst.
9. **Stream height check:** film side-on against the stakes at +6°. Confirm the stream never rises above
   0.9 m. **This check is pass/fail. If it fails, lower the stop before anything else.**
10. **Repeat** steps 3–9 at 50 psi and 60 psi.
11. **Pulsing (once the chopper is built):** repeat steps 5 and 8 at 3, 5 and 10 Hz.
12. **Wind:** note the wind (calm, light, gusty) on every row. Range drops a lot in a crosswind.

### Record sheet (columns)

`date | nozzle | static psi | regulator psi | gauge A flowing | gauge B flowing | 20 L time (s) | L/min | K |
reach 0° (avg of 3) | reach +6° | peak height OK (Y/N) | core width @5 m | core width @10 m | mL @6 m |
mL @10 m | mode (solid/3/5/10 Hz) | wind | notes`

---

## Part G: BOM changes from Prompt 1

| Prompt 1 part | Change | Est. CAD Δ |
|---------------|--------|-----------:|
| 11 Solenoid | Spec tightened: zero-differential, Cv ≥ 4, ≥150 psi, ≤100 ms open | 0 |
| 28 Regulator | Set to 50 psi. Must hold ≥ 7 gpm | 0 |
| 31 Arrestor | ASSE 1010 size A + brass tee, ≤1.8 m upstream of valve | +8 |
| 32 Nozzles | Replace generic set with 3 solid-stream tips (1/8", 3/16", 1/4") | +35 |
| new | Gauge B + 1/4" brass tee | +28 |
| new | Jet chopper: 12 V ~300 rpm gear motor, 3-slot disc, shroud, Hall sensor, 2nd MOSFET | +50 |
| 34 Post | Low mount (0.6 m) ground stake instead of 4×4 post | −20 |
| **Net** | | **+C$101** |

The lean list (Prompt 1 swaps applied) moves from about C$943 to **about C$1,044 before tax, roughly
C$1,180 with 13% HST.** That's still under C$1,200. If prices come in high, defer the chopper to Phase 2
and test solid stream first.

---

## Decisions locked in (later prompts inherit them)

1. Nozzle: 3/16" smooth-bore solid stream. Regulator: 50 psi static.
2. Nozzle mount: 0.6 m. Mechanical tilt stop: +6° (replaces Prompt 1, decision F4).
3. Valve does on/off only (bursts, at most 1 cycle per second). The jet chopper does 3–10 Hz pulsing.
4. Arrestor within 1.8 m upstream of the valve. Gauge B right behind the nozzle is the reference reading.
5. Minimum engagement distance: 3 m (carried from Prompt 1 risks; Prompt 6 enforces it).

## Open questions

1. **What's your real static pressure?** One gauge reading at the hose bib (C$20) calibrates everything.
   Many Canadian homes sit at 50–70 psi.
2. **Hose bib supply size:** is the bib fed by 3/4" or 1/2" pipe? A 1/2" feed roughly doubles supply loss
   and pushes the choice firmly to 3/16" or even 1/8".
3. **Yard shape:** is any target zone uphill of the nozzle? Uphill shortens reach and raises the stream
   relative to the ground where the person stands. Prompt 5 needs this.
4. **Chopper now or Phase 2?** It costs about C$50 and is the best route to a pulse mode, but solid
   stream can prove the concept first.
5. **Winter:** the bench rig must be drained before freezing. Is testing planned for spring, or indoors
   or garage only until then?

## Risks

1. **Child-height exposure (HIGH, mitigated).** A 1.2 m mount puts the stream at face height for kids.
   Fixed by the 0.6 m mount and +6° stop. **Must be verified in test step 9 before any target work.**
2. **Eye injury at close range (MEDIUM).** Jet stagnation pressure at the nozzle at 43 psi is about 42 psi
   (2.9 bar), the same as a firm garden-hose jet. Keep the 50 psi cap, the 3 m minimum distance, torso
   aim only, and glasses for all testing.
3. **Water hammer damage (MEDIUM).** Each burst close is a surge event. Mitigated by the 3/16" tip,
   arrestor, hose section and no valve pulsing. Listen for banging in the house during testing.
4. **Model error (MEDIUM).** Supply loss (K) and drag are estimates. Flat-angle reach is ±15%, pulse
   reach rougher. Calibrate with Part F before relying on any figure.
5. **Freeze damage (MEDIUM, December).** Water left in the valve, arrestor or gauges will crack them. Drain
   after every session, and store the valve indoors.
6. **Slip and fall on wet ground (LOW–MEDIUM, legal angle).** About 1.25 L per burst is small, but
   repeated bursts on pavement or ice can cause a fall. That's relevant to s.247 and occupiers' liability.
   Prompt 6 should cap bursts per event and disable water below a set outdoor temperature (e.g. 2 °C).
7. **Backflow (LOW, mitigated).** The vacuum breaker stays first in line. Don't remove it.

## Next prompt to run

**Prompt 3: Wiring and Power.** It now has to add the chopper motor (second MOSFET plus Hall sensor) and
size the valve coil (roughly 15–30 W, estimate) into the 12 V budget.
