# 12. Forced-entry mode: siren, alerts and owner's-choice water

Added after Prompt 11, at the owner's request.

## Plain English

1. **Someone in the yard:** the strobe flashes and a voice warning plays. Everything is recorded.
2. **They stay:** after 10 seconds a loud siren starts.
3. **They try to break in** (a door is forced or glass breaks): the siren starts at once, the voice changes to
   "Forced entry detected. You are being recorded and the owner has been alerted." and your phone gets a **FORCED ENTRY** alert with live
   video and a Call 911 button.
4. **Your choice, on your phone:** during a forced entry you can send water, one burst per tap:
   - **Ground warning burst:** lands on the ground about 1.5 m in front of the person.
   - **Soak burst:** aimed below shoulder height, with the same height ceiling, burst cap and safety chip
     limits as always.
5. **What it never does:** spray a person on its own. Every burst near a person is a decision you make, on the
   live video, recorded under your name.

Siren and alerts work out of the box. The two water buttons ship **off** (see "Turning the water buttons on").

## Why the water is owner-only, never automatic

- Canada's self-defence and defence-of-property rules (Criminal Code s.34 and s.35) protect a **person** who
  decides, in the moment, that force is reasonable. A device that fires on its own is closer to s.247
  (traps set to cause bodily harm), and the liability falls on the owner.
- The camera can't reliably tell a burglar from you locked out, a family member without a key, or police and
  firefighters forcing a door in an emergency. You can, on the live view.
- So the device detects, warns, sounds the siren and alerts. **You** decide on water.

## How it works (technical)

| Step | Trigger | Action |
|---|---|---|
| WARNING | Turret sees a confirmed person + house camera person event, **or** a forced-entry sensor | strobe, voice, record |
| Siren | forced entry, or `siren_after_s` (10 s) of warning | siren on; off after `siren_max_s` (180 s) or when the event ends |
| Forced entry | `door_forced` or `glass_break` event within 30 s | voice `forced_entry`, alert on `turret/alert`, logged; family-home does **not** silence it |
| ENGAGE (owner) | app `approve` with `mode: ground|soak` + password + 1.5 s hold, signed | one burst, then back to WARNING to wait for the next tap |

Water near a person needs **all** of: the code lock (`HUMAN_WATER_BUILD`), `human_water: true` in
`fire/config.yaml`, `owner_water_controls: true` in `app/config.yaml`, an active forced-entry event, the 8 s
minimum warning, nobody in family/guest mode, video recording, the aim module's water checks (no small person,
3 m minimum distance, tilt ceiling below shoulder), and a fresh owner tap for **each** burst. The Pico still
enforces its own limits (burst length, gaps, tilt) whatever the Pi asks.

"Ground" mode: `aim/controller.py` solves the arc to hit the ground at `distance - ground_short_m` instead of
the person's mid-body.

Files changed: `fire/statemachine.py`, `fire/main.py`, `fire/outputs.py` (Siren), `fire/config.yaml`,
`fire/make_sounds.py`, `aim/controller.py`, `app/server.py`, `app/config.yaml`, `app/static/index.html`,
`app/static/app.js`, tests in `fire/`, `aim/`, `app/`. **102 tests pass.**

## Parts to add (Canadian estimates)

| Part | Spec | Approx. CAD (estimate) |
|---|---|---|
| Piezo alarm siren | 12 V, about 110 dB at 1 m, outdoor rated | 15–30 |
| Logic-level MOSFET + flyback diode + 100 Ω resistor | e.g. IRLZ44N, 1N4007, on Pi GPIO24, 12 V MOTION rail | 5 |
| Door contact sensors | Zigbee/Z-Wave, one per exterior door (Home Assistant `house/door_forced`) | 20–35 each |
| Glass-break sensor | Zigbee/Z-Wave or alarm-panel input (`house/glass_break`) | 40–70 each |

The siren runs from the MOTION rail, so the E-stop silences it. A software timer cuts it at 180 s; fit an external alarm timer too.

## Turning the water buttons on

1. Get a written opinion from a Canadian criminal lawyer on owner-triggered water during a break-in at your
   address. Keep it with the system records.
2. Set `HUMAN_WATER_BUILD = True` in `fire/statemachine.py`, `human_water: true` in `fire/config.yaml`, and
   `owner_water_controls: true` in `app/config.yaml`. All three are needed.
3. Restart the fire controller and the app. Run the Prompt 9 test plan with a mannequin before any real use.

## Open questions

1. Monitoring service: connect to a monitored alarm company so police dispatch doesn't depend on you?
2. Siren level: check your municipal alarm bylaw (many cap alarm duration; 180 s is a starting point).
3. Indoor fog module: worth adding as a non-contact option for a forced entry?

## Risks

1. **Legal:** owner-triggered water at a person is still force. Only use it in a genuine break-in, and only
   after counsel's opinion. Never on family, guests, police or firefighters.
2. **Injury:** keep the hardware limits (nozzle, pressure, tilt stop). No pressure increases.
3. **False alarms:** door and glass sensors trip on accidents; siren nuisance and neighbour complaints.
4. **Product and patent:** forced-entry water reads as "security against people." It changes the marketing and
   the Kickstarter, retail and insurance position. Talk to your patent agent and counsel before publicising it.

## Next prompt

Re-run Prompt 9 (test plan) with the new forced-entry and siren tests added to the scorecard.
