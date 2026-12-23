# Prompt 3: Wiring and Power

**Status:** Draft v0.1, 2026-12-21. Builds on `01-architecture-and-bom.md` and `02-hydraulics.md`.
**Prices:** CAD estimates, pre-tax. **Power figures:** estimates from typical datasheet values. Measure them
with a USB-C meter and a clamp meter during bench bring-up (Part H).

> ⚠️ **Mains safety:** this design only touches 120 V AC at the plug of a factory-built power supply. Don't
> open the PSU, don't hard-wire a new outdoor circuit yourself, and use a GFCI outlet. A permanent outdoor
> circuit needs a licensed electrician and a permit (ESA in Ontario).

---

## Part A: Plain-English summary

1. **Three power zones, controlled by two relays.**
   - **Always on:** the Pi, the night light (IR) and the strobe/speaker. They stay on so the camera
     keeps recording, even after an emergency stop.
   - **Motion zone:** the aiming motors. The **emergency stop** cuts this zone.
   - **Water zone:** the valve and the pulse chopper. Both the emergency stop **and** the arming key cut
     this zone.
   Turning the key off means no water, but the turret can still move for testing. Hitting the red button
   means nothing moves and nothing sprays.
2. **The buttons work through relays, not software.** If a wire breaks or a relay fails, the power drops
   out. It fails safe, never "on".
3. **The safety chip (Pico) watches the power zones.** It can see whether the motion and water zones are
   live, and it refuses to "fire" if they're in the wrong state. That catches a stuck relay.
4. **You can wire a second red button inside the house.** Both buttons sit on one loop of thin cable, and
   pressing either stops everything. A kill switch you can only reach by walking up to the device isn't
   much of a kill switch.
5. **One 150 W supply is plenty.** Normal use is about 8 W in daytime and 20 W at night. A full burst
   while tracking peaks around 75 W.
6. **Solar works for the season, not year-round.** The water side can't run below freezing anyway, so
   this is an April–October product in Canada. About 200 W of panel and a 100 Ah lithium (LiFePO4) battery
   run it all summer, for roughly C$900. In winter it drops to warning-only (light and voice) or gets
   unplugged.

---

## Part B: Power zones and block wiring diagram

```
                     120 V AC (GFCI outlet, in-use cover)
                                   │
                     ┌─────────────▼─────────────┐
                     │ PSU  Mean Well LRS-150-12 │  12 V / 12.5 A
                     └─────┬───────────────┬─────┘
                       +12V│               │GND ──► GROUND BUS (star point)
                           │
                     [F0 15 A main]
                           │
          ═════════ +12V_ALWAYS (red) ═════════════════════════════════════════
          │            │             │                  │
       [F1 3A]      [F2 2A]       [F3 2A]            [F4 10A]
          │            │             │                  │
     5 V buck       IR illum.    Strobe (via Q3)        │  K1 contact 30
     (5.1 V 5 A)    (12 V)       + speaker amp*         │
          │                                             ▼
     Pi 5 + HAT+                               ┌── K1 relay "MOTION" ──┐
     Pico VSYS (via D5)                        │ coil fed through:     │
                                               │ +12V_ALWAYS → E-STOP  │
                                               │ (post) → E-STOP       │
                                               │ (indoor, optional)    │
                                               │ → K1 coil → GND       │
                                               └──────────┬────────────┘
                                                          │ K1 contact 87
          ═════════ +12V_MOTION (orange) ═══════════════════════════════════
          │                         │                         │
     [F5 7.5A]                  sense ► Pico ADC0        K2 contact 30
          │                                                   │
     Servo buck (6.8 V, 10 A)                    ┌── K2 relay "WATER" ──┐
     + 2200 µF cap                               │ coil fed through:    │
          │                                      │ +12V_MOTION → KEY SW │
     Pan servo, tilt servo                       │ → K2 coil → GND      │
     (signals from Pico)                         └──────────┬───────────┘
                                                            │ K2 contact 87
          ═════════ +12V_WATER (yellow) ═════════════════════════════════════
          │                         │                         │
     [F6 5A]                    sense ► Pico ADC1        [F7 3A]
          │                                                   │
     Valve coil (+)                                      Chopper motor (+)
     Valve coil (−) ─► Q1 drain                          Motor (−) ─► Q2 drain
     D1 across coil                                      D2 across motor
     Q1 source ─► GND                                    Q2 source ─► GND
     Q1 gate ◄── Pico GP6                                Q2 gate ◄── Pico GP7 (PWM)

 * Speaker amp runs from the Pi's 5 V pin (tiny load).
 D3, D4 = diodes across the K1 and K2 relay coils.
```

**What each control does:**

| Event | Pi | IR / strobe | Servos | Valve + chopper |
|-------|----|-------------|--------|-----------------|
| Normal, armed (key ON) | On | On | Powered | Powered (Pico decides when) |
| Key OFF | On | On | Powered (testing, tracking) | **No power** |
| Either E-stop pressed | On (recording) | On | **No power** | **No power** |
| Relay coil wire cut | On | On | **No power** | **No power** |
| Pi crashes | Off/hung | On | Hold last position (Pico stops pulses after 500 ms) | Pico closes valve within 500 ms |
| Pico crashes / resets | On | On | No servo pulses = servos go limp | Gate pull-down holds MOSFET off |

---

## Part C: Signal wiring (logic level)

```
 RASPBERRY PI 5 (40-pin header, passed through the AI HAT+ stacking header)
 ┌───────────────────────────────────────┐
 │ pin 8  GPIO14 TXD ────────────────────┼──► Pico GP1 (UART0 RX)
 │ pin 10 GPIO15 RXD ◄───────────────────┼─── Pico GP0 (UART0 TX)
 │ pin 6  GND ───────────────────────────┼─── Pico GND (pin 3)
 │ pin 12 GPIO18 (I2S BCLK) ─────────────┼──► MAX98357A BCLK
 │ pin 35 GPIO19 (I2S LRCLK) ────────────┼──► MAX98357A LRC
 │ pin 40 GPIO21 (I2S DOUT) ─────────────┼──► MAX98357A DIN
 │ pin 2  5V ────────────────────────────┼──► MAX98357A VIN
 │ pin 16 GPIO23 ──[100Ω]─┬──────────────┼──► Q3 gate (strobe MOSFET)
 │                        └[10kΩ]─ GND   │
 │ pin 11 GPIO17 ◄───────────────────────┼─── PIR sensor OUT (optional, Part G)
 │ CSI/DSI port ◄── camera (direct ribbon on bench; HDMI extender outdoors)
 │ PCIe FFC ◄──── AI HAT+
 └───────────────────────────────────────┘

 RASPBERRY PI PICO 2 ("safety brain")
 ┌───────────────────────────────────────┐
 │ GP0  pin 1  UART0 TX ─────────────────┼──► Pi GPIO15
 │ GP1  pin 2  UART0 RX ◄────────────────┼─── Pi GPIO14
 │ GP2  pin 4  PWM ──[330Ω]──────────────┼──► Pan servo signal (orange/white)
 │ GP3  pin 5  PWM ──[330Ω]──────────────┼──► Tilt servo signal
 │ GP6  pin 9  ──[100Ω]─┬────────────────┼──► Q1 gate (valve)
 │                      └[10kΩ]─ GND     │    ← pull-down: valve OFF when Pico is off/resetting
 │ GP7  pin 10 PWM 20 kHz ─[100Ω]─┬──────┼──► Q2 gate (chopper)
 │                                └[10kΩ]─ GND
 │ GP10 pin 14 ◄──┬─────────────────────┼─── Hall sensor OUT (open collector)
 │                └[10kΩ]─ 3V3          │
 │ GP11 pin 15 ◄──┬─────────────────────┼─── Tilt-stop microswitch (NO, closes at +6° stop)
 │                └[10kΩ]─ 3V3          │
 │ GP26 pin 31 ADC0 ◄── divider ─────────┼─── +12V_MOTION  (22kΩ top / 6.8kΩ bottom → ~2.9 V at 12.5 V)
 │ GP27 pin 32 ADC1 ◄── divider ─────────┼─── +12V_WATER   (same divider)
 │ GP15 pin 20 ──[330Ω]── status LED ────┼──► box-front LED (green = water rail live)
 │ VSYS pin 39 ◄── D5 (1N5819) ◄─────────┼─── 5.1 V from 5 V buck
 │ GND  pins 3, 38 ──────────────────────┼─── GROUND BUS
 │ USB port: NOT connected to the Pi (see Part C note 3)
 └───────────────────────────────────────┘
```

Notes:

1. **All grounds meet at one point** (the ground bus next to the PSU's −V terminal): Pi, Pico, bucks,
   MOSFET sources, servo return, relay coils. This stops servo current from upsetting the signal wiring.
2. **The 3.3 V logic is fine.** The Pico's 3.3 V servo signals drive DS3235-class servos directly. The
   MOSFETs must be logic-level types that fully switch at 3.3 V (IRLZ44N works; plain IRF540 does not).
3. **Security:** the Pico talks to the Pi **only over UART**. Its USB port stays unplugged. If the Pi
   could reach the Pico by USB, compromised Pi software could reflash the safety rules. You flash the
   Pico from a laptop with BOOTSEL held, a physical act.
4. **Hall sensor:** an A3144 open-collector type powered from 5 V, with the output pulled up to 3.3 V, so
   it's safe for the Pico. One small magnet on the chopper disc gives one pulse per revolution.
5. **Rail-sense dividers:** with 22 kΩ / 6.8 kΩ, 12.5 V reads as about 2.95 V, and 14.6 V (LiFePO4
   charging) reads as about 3.45 V. **Add a 3.3 V Zener (or BAT54S clamp) on each ADC pin** if you run
   the solar option.

---

## Part D: Connection table

| # | From | To | Wire | Protection | Notes |
|---|------|----|------|-----------|-------|
| 1 | GFCI outlet | PSU L/N/⏚ | 3-wire SJOOW 16 AWG outdoor cord | GFCI, PSU internal fuse | Earth to PSU FG terminal and any metal plate |
| 2 | PSU +V | Fuse block input (F0) | 14 AWG red | F0 15 A | |
| 3 | PSU −V | Ground bus | 14 AWG black | — | Star point |
| 4 | F1 | 5 V buck IN+ | 18 AWG red | 3 A | Buck OUT → Pi USB-C |
| 5 | 5 V buck OUT+ | Pico VSYS via D5 | 22 AWG | D5 Schottky | D5 stops back-feed |
| 6 | F2 | IR illuminator + | 18 AWG red | 2 A | Has its own photocell |
| 7 | F3 | Strobe + | 18 AWG red | 2 A | Strobe − → Q3 drain |
| 8 | +12V_ALWAYS | Post E-stop NC (terminal 11) | 18 AWG | via F4 | Start of the E-stop loop |
| 9 | Post E-stop (12) | Indoor E-stop (11) | 18/2 outdoor cable, up to 30 m | — | Optional. Jumper 9↔10 if not fitted |
| 10 | Indoor E-stop (12) | K1 coil 86 | 18/2 return | — | Coil current ~150 mA |
| 11 | K1 coil 85 | Ground bus | 18 AWG | D3 across 85–86 | Diode stripe to 86 (+) |
| 12 | F4 | K1 contact 30 | 14 AWG | 10 A | |
| 13 | K1 contact 87 | +12V_MOTION bus | 14 AWG orange | — | |
| 14 | +12V_MOTION | Servo buck IN | 16 AWG | F5 7.5 A inline | Buck OUT 6.8 V → servo + (red), 2200 µF across output |
| 15 | Servo buck OUT− | Ground bus | 16 AWG | — | |
| 16 | +12V_MOTION | Key switch → K2 coil 86 | 18 AWG | — | Key removable only in OFF |
| 17 | K2 coil 85 | Ground bus | 18 AWG | D4 across coil | |
| 18 | +12V_MOTION | K2 contact 30 | 16 AWG | — | |
| 19 | K2 contact 87 | +12V_WATER bus | 16 AWG yellow | — | |
| 20 | +12V_WATER | Valve coil + (DIN 43650 plug) | 18 AWG | F6 5 A inline | D1 across coil, stripe to + |
| 21 | Valve coil − | Q1 drain | 18 AWG | — | Q1 source → ground bus |
| 22 | +12V_WATER | Chopper motor + | 18 AWG | F7 3 A inline | D2 across motor |
| 23 | Chopper motor − | Q2 drain | 18 AWG | — | Q2 source → ground bus |
| 24 | +12V_MOTION | Divider → Pico ADC0 | 24 AWG | 22k/6.8k (+ clamp) | |
| 25 | +12V_WATER | Divider → Pico ADC1 | 24 AWG | 22k/6.8k (+ clamp) | |
| 26 | Pico GP2 / GP3 | Pan / tilt signal | 22 AWG in servo lead | 330 Ω series | Servo ground to ground bus |
| 27 | Pico GP6 / GP7 | Q1 / Q2 gate | 22 AWG | 100 Ω + 10 kΩ pull-down | |
| 28 | Pi GPIO14 / 15 / GND | Pico GP1 / GP0 / GND | 22 AWG, twisted, <30 cm | — | 115200 baud |
| 29 | Pi GPIO18 / 19 / 21 / 5V / GND | MAX98357A | 22 AWG | — | Speaker on amp + / − terminals |
| 30 | Pi GPIO23 | Q3 gate | 22 AWG | 100 Ω + 10 kΩ pull-down | Strobe |
| 31 | Hall sensor | Pico GP10 + 5 V + GND | 3-core 24 AWG | 10 kΩ pull-up to 3V3 | |
| 32 | Tilt-stop switch | Pico GP11 + GND | 2-core 24 AWG | 10 kΩ pull-up | IP67 roller-lever microswitch |
| 33 | Camera | Pi CSI | 500 mm ribbon (bench) / HDMI extender (outdoor) | — | See Part F |

**Wire colours:** red = always-on 12 V, orange = motion rail, yellow = water rail, black = ground,
blue/white/green = signals. Label both ends of every wire.

---

## Part E: 12 V power budget and supply sizing

| Load | Idle (day) | Idle (night) | Engage (typical) | Worst-case peak | Source |
|------|-----------:|-------------:|-----------------:|----------------:|--------|
| Pi 5 + AI HAT+ + camera (continuous detection) | 8 W | 8 W | 12 W | 17 W | Est.: Pi 5 ~3–8 W, Hailo-8L ~1.5–2.5 W |
| Pico + Hall + logic | 0.3 W | 0.3 W | 0.3 W | 0.5 W | Est. |
| Servos (2 × 35 kg) | 1 W (hold) | 1 W | 8 W | 45 W (both stalled ~3 A each at 6.8 V) | Est. |
| Valve coil | — | — | 20 W | 30 W | Est. (15–30 W typical). **Check its label** |
| Chopper motor | — | — | 8 W | 24 W (stall) | Est. |
| IR illuminator | — | 10 W | 10 W | 12 W | Est. |
| Strobe | — | — | 4 W | 5 W | Est. |
| Speaker amp | — | — | 2 W | 3 W | Est. |
| Buck losses (~10%) | 1 W | 2 W | 6 W | 14 W | |
| **Total** | **~10 W** | **~21 W** | **~70 W (5.8 A)** | **~150 W** | |

1. **Normal peak** (full engagement, servos moving, not stalled) is about 70–80 W, or 6–7 A at 12 V.
2. **The worst case** assumes everything stalls at once (about 150 W). It's unlikely, but the PSU can
   hit it briefly. The LRS-150-12 (12.5 A, 150 W) covers it, and it shuts down safely if exceeded.
3. **Decision: keep the LRS-150-12.** If heat inside the box becomes a problem in summer (the LRS derates
   above about 50 °C), upgrade to the LRS-200-12 (about C$55, estimate) or move the PSU outside the box
   into a shaded IP67 supply (Mean Well HLG-150H-12A class, about C$90, estimate).
4. **Pi 5 power note:** with a non-PD 5 V buck, the Pi 5 caps its USB ports at 600 mA. That's fine,
   because nothing big plugs into USB. Don't force the 5 A mode unless the buck is truly rated 5 A
   continuous.
5. **Energy per day (mains):** 10 W × 14 h + 21 W × 10 h + events ≈ **0.36 kWh/day**, about C$0.04/day
   at Ontario rates (estimate).

---

## Part F: Fuses, connectors and weatherproofing

### Fuses (ATO/ATC blade, automotive)

| Fuse | Rating | Protects |
|------|-------:|----------|
| F0 main | 15 A | Everything downstream of the PSU (and the PSU) |
| F1 | 3 A | 5 V buck → Pi + Pico |
| F2 | 2 A | IR illuminator |
| F3 | 2 A | Strobe |
| F4 | 10 A | K1 → motion + water rails |
| F5 | 7.5 A | Servo buck |
| F6 | 5 A | Valve coil |
| F7 | 3 A | Chopper motor |
| Solar: battery fuse | 30 A MRBF or ANL | Battery-to-bus cable. **Mandatory with LiFePO4** |

F0–F4 go on the 6-way blade fuse block (Prompt 1, part 22). F5–F7 use inline waterproof blade holders.

### Connectors

1. **Inside the box:** WAGO 221 lever nuts for power splits, ferrules on every stranded wire going into a
   screw terminal, a screw-terminal board (or perfboard) for the Pico, resistors and dividers.
2. **Through the box wall (anything that leaves the box):** IP67 panel-mount circular connectors
   (M16-class, 2–5 pin), one per device. Servos, valve, chopper, strobe, speaker and E-stop loop each get
   their own, so any part unplugs for service. **Don't use GX16 "aviation" plugs outdoors; most aren't
   sealed.**
3. **Valve:** most 12 V brass solenoids take a **DIN 43650 (EN 175301-803) plug with gasket**, which is
   IP65. Use the gasket and screw it down.
4. **Moving cables (turret):** silicone-jacketed wire in spiral wrap, with a service loop and a drip loop,
   strain-relieved at both ends.

### Weatherproofing checklist

1. IP66 enclosure, **glands and connectors on the bottom face only.** Water runs down cables, not up.
2. **Drip loop** on every cable before it enters the box.
3. **Breather vent** (M12 ePTFE membrane plug, about C$8) on the bottom face, plus a **silica-gel
   desiccant pack** inside. A sealed box breathes as it heats and cools, and pulls in moisture without
   these.
4. **Box position:** above and beside the water fittings, never below them. A leaking fitting must drip
   away from the box.
5. **Servos:** buy versions rated IP66 / "waterproof" (about +C$10 each, estimate), and put a hood over
   the turret. The nozzle is spraying centimetres away.
6. **Camera:** inside a small housing with a clear window and a short hood. Mount it **above** the
   nozzle, angled so chopper splash can't reach the window.
7. **Camera cable:** a flat ribbon tolerates only limited flexing. **Bench:** direct 500 mm ribbon,
   inspect it weekly. **Outdoor:** a CSI-to-HDMI extender kit (about C$30, estimate) carries the camera
   signal over a round HDMI cable that survives turret movement and seals in a normal gland.
8. **Dielectric grease** on connector pins, **UV-resistant** (black) cable ties, and optional conformal
   coat on the Pico board.
9. **Pi temperature:** the active cooler only moves air inside the box. In a sealed box in direct sun,
   expect internal temps of 45–55 °C (estimate). Add a sun shield (a plywood or aluminum hood with an air
   gap) and log the Pi temperature (`vcgencmd measure_temp`).

---

## Part G: Solar + LiFePO4 option (seasonal)

### Plain English

The water can't run below freezing (Prompt 2), and Canadian hose bibs are shut off for winter. So size
solar for **April–October**, not December. Winter solar for an always-watching camera would need about
3–4× the hardware. It isn't worth it.

### Sizing (summer, southern Ontario)

| Item | Value | Note |
|------|------:|------|
| Daily load, continuous detection | ~0.31 kWh | 8 W × 24 h + 10 W IR × 9 h + events |
| Daily load, PIR-wake mode | ~0.15 kWh | Detection at 2 fps until the PIR or Ring wakes it to 30 fps (estimate) |
| Peak sun hours, May–Sept | ~4.5 | Estimate. Lower in April and October (~3) |
| System efficiency (MPPT, battery, wiring) | ~75% | Estimate |
| **Panel needed** | 0.31 ÷ (4.5 × 0.75) ≈ 92 W → **200 W** | 2× margin for cloud and spring/fall |
| Autonomy target | 3 cloudy days | |
| **Battery** | 0.31 × 3 ≈ 0.93 kWh → **12 V 100 Ah LiFePO4** (1.28 kWh) | ~73% depth of discharge over 3 days |

### Parts (all estimates)

| Part | Spec | Est. CAD |
|------|------|---------:|
| Solar panel | 200 W mono, ~22 V Vmp, MC4 leads | 220 |
| Charge controller | MPPT, 12 V, ≥15 A, low-temp charge cutoff support (Victron SmartSolar 75/15 class) | 150 |
| Battery | 12.8 V 100 Ah LiFePO4, BMS with **low-temperature charge cutoff (≤0 °C)**, Bluetooth monitor preferred | 400 |
| Battery fuse | 30 A MRBF terminal fuse or ANL + holder | 30 |
| PV cable + MC4 + panel breaker | 10 AWG, ~10 m, 20 A DC breaker | 60 |
| Panel mount | Ground or pole mount, facing south, ~45° tilt | 60 |
| Battery box | Vented, lockable | 40 |
| **Total** | | **~C$960** |

### Wiring changes for solar

1. Panel → PV breaker → MPPT PV input. Battery → 30 A fuse → MPPT battery terminals.
2. **MPPT load output (or the battery bus via a 15 A fuse) replaces the LRS-150-12** as the source of
   +12V_ALWAYS. Everything after F0 stays the same.
3. The system now sees 10.0–14.6 V instead of a steady 12 V. Both bucks take a wide input, so they're
   fine. The valve coil sees up to +20% during charging. That's fine for short bursts, but **confirm the
   coil is continuous-duty rated.**
4. Add the ADC clamps from Part C note 5.
5. **Low-voltage cutoff:** set the MPPT load output to disconnect at about 11.8 V. The Pi reads battery
   voltage (over Bluetooth/VE.Direct, or a third divider into the Pico) and shuts down cleanly first,
   at about 12.0 V.

### Hybrid option (best of both)

Keep the mains PSU **and** a small battery as a DC UPS. If someone cuts the power, the system keeps
recording and warning for several hours. A 12 V 20 Ah LiFePO4 with a DC-UPS module runs about C$200
(estimate). **Recommended over full solar** if an outdoor outlet is within reach.

---

## Part H: Bench bring-up order

1. **Power only, no loads.** PSU → F0 → fuse block. Check 12.0–12.4 V at the bus with a multimeter.
2. **Bucks:** set the 5 V buck to 5.1 V and the servo buck to 6.8 V **before** connecting anything.
3. **Pi + Pico:** connect the 5 V. Pi boots; Pico runs a "blink + UART echo" test.
4. **E-stop loop:** wire K1 with nothing on the motion rail. Press each E-stop and check the rail drops to
   0 V. Cut the loop wire with the rail live and check that it drops too. **Pass/fail.**
5. **Key switch:** wire K2. Key OFF → water rail 0 V. E-stop → water rail 0 V regardless of key.
   **Pass/fail.**
6. **Rail sense:** check Pico ADC0/ADC1 read about 2.9 V live and about 0 V dropped.
7. **Valve with no water:** connect the valve. Pico pulses GP6 for 1 s and you should hear the click.
   Check there's no click with key OFF. Check D1 is fitted (MOSFET stays cool).
8. **Servos:** connect with the bracket free and the tilt stop fitted. Sweep the tilt and confirm the
   microswitch on GP11 trips at +6°.
9. **Chopper:** spin up and confirm the Hall pulse count matches the target rpm.
10. **Current check:** clamp meter on the 12 V lead. Log idle and full engagement (dry), and compare
    against Part E.
11. Only now, connect water (Prompt 2, Part F).

---

## Part I: BOM changes from Prompts 1–2

| Item | Est. CAD | Phase |
|------|---------:|-------|
| Second relay + socket (K2) | +12 | Bench (must) |
| Inline waterproof blade fuse holders × 3 + fuses | +12 | Bench (must) |
| Logic parts: screw-terminal board, resistors, 1N5819, diodes, 2200 µF cap, A3144, Zener clamps | +15 | Bench (must) |
| IP67 roller-lever tilt-stop microswitch | +10 | Bench (must) |
| 3rd MOSFET module (Q3, strobe) | +8 | Bench (must) |
| **Bench subtotal** | **+57** | |
| IP67 circular connectors × 6 | +30 | Outdoor |
| IP66-rated servo upgrade (×2) | +20 | Outdoor |
| CSI-to-HDMI extender + camera housing | +50 | Outdoor |
| Breather vent + desiccant | +12 | Outdoor |
| **Outdoor hardening subtotal** | **+112** | |
| Indoor E-stop + 30 m 18/2 cable | +45 | Strongly recommended |
| PIR sensor (wake trigger) | +6 | Optional |
| Solar package (Part G) | ~960 | Optional, separate budget |
| DC UPS (hybrid) | ~200 | Optional, separate budget |

### Running budget

| List | Before tax | With 13% HST |
|------|-----------:|-------------:|
| Lean list after Prompt 2 | 1,044 | 1,180 |
| + bench must-haves | 1,101 | 1,244 ✗ |
| + bench, **chopper deferred to Phase 2** (−50) | **1,051** | **1,188 ✓** |

**Straight answer:** the bench prototype fits under C$1,200 with tax only if the chopper (pulse mode)
moves to Phase 2. Outdoor hardening (C$112), the indoor E-stop (C$45) and any solar or UPS are a
Phase 2 budget of about C$160–1,300 depending on the power choice.

---

## Decisions locked in

1. Three rails: ALWAYS (Pi, IR, strobe), MOTION (servos; cut by E-stop), WATER (valve, chopper; cut by
   E-stop and key switch).
2. E-stops wired as a series normally-closed loop driving relay K1's coil: fail-safe, expandable to an
   indoor button.
3. The Pico senses both switched rails and the tilt-stop switch. It reports a FAULT if a rail state
   doesn't match what it expects.
4. Pico ↔ Pi over UART only. The Pico's USB isn't connected in service.
5. PSU: Mean Well LRS-150-12 on a GFCI outlet. Solar is seasonal-only, with a mains + battery hybrid
   preferred.
6. Pi GPIO map: 14/15 UART, 18/19/21 I2S audio, 23 strobe, 17 PIR.
   Pico GPIO map: GP0/1 UART, GP2/3 servos, GP6 valve, GP7 chopper, GP10 Hall, GP11 tilt stop,
   GP26/27 rail sense, GP15 status LED.

## Open questions

1. **Is there an outdoor GFCI outlet within about 15 m of the test spot?** That decides mains vs hybrid
   vs solar.
2. **Indoor E-stop:** can a 2-wire cable run from the post to inside the house (through a basement rim
   joist or garage)? I recommend it.
3. **Winter behaviour:** should the unit run warning-only (light + voice) through winter, or come in?
4. **Valve coil wattage:** read it off the valve once it arrives. It's the biggest unknown in the power
   budget.
5. **Chopper in Phase 1 or Phase 2?** Phase 2 keeps the bench under C$1,200 with tax.

## Risks

1. **Mains near water (HIGH, mitigated).** GFCI outlet, in-use cover, factory PSU, no DIY mains wiring,
   box above the water fittings. Test the GFCI button monthly.
2. **E-stop out of reach (HIGH, mitigated).** A button on the post only helps someone standing at the
   post. The indoor E-stop on the same loop fixes that. The app "stop" is software only and is **not** a
   substitute.
3. **Stuck relay contact (MEDIUM, mitigated).** Relay contacts can weld after many cycles. The Pico's
   rail sensing detects "water rail live while key OFF" and goes to FAULT. Prompt 6 codes this.
4. **Compromised Pi (MEDIUM, mitigated).** The Pico's USB isn't connected, the Pico enforces limits
   independently, and the relays enforce the buttons in hardware. Prompt 8 still has to lock down
   remote access.
5. **Heat and condensation (MEDIUM).** A sealed box in sun gets hot and wet. Use the sun shield,
   breather vent, desiccant and temperature logging.
6. **LiFePO4 cold-charging (MEDIUM, solar only).** Charging below 0 °C damages cells. Buy a BMS with
   low-temperature cutoff and bring the battery in for winter.
7. **Camera ribbon fatigue (LOW–MEDIUM).** Flexing on the turret cracks ribbons. Inspect weekly on the
   bench, and use the HDMI extender outdoors.
8. **DIY electrical liability (LEGAL, LOW–MEDIUM).** Low-voltage DC wiring done yourself is fine. Any
   permanent 120 V work needs an electrician and an ESA permit. For the product, cUL/CSA certification of
   the power supply and device becomes a launch requirement.

## Next prompt to run

**Prompt 4: Vision Software.** It has to settle the raccoon question (custom-trained model vs "unknown
animal"), the do-not-fire list, and night performance with the IR illuminator.
