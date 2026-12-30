# Water Deterrent Build: Prompt Sequence

Run one at a time, in order. Save each answer to `outputs/` (and to Project knowledge if using claude.ai)
before moving on.

| # | Prompt | Output file | Status |
|---|--------|-------------|--------|
| 1 | Architecture and final parts list | `outputs/01-architecture-and-bom.md` | Draft done |
| 2 | Water and hydraulics | `outputs/02-hydraulics.md` | Draft done (calculator: `tools/hydraulics.py`) |
| 3 | Wiring and power | `outputs/03-wiring-and-power.md` | Draft done |
| 4 | Vision software | `outputs/04-vision.md` | Draft done (code: `vision/`, logic tests pass) |
| 5 | Aim and track | `outputs/05-aim-and-track.md` | Draft done (code: `aim/`, `pico/`, sim tests pass) |
| 6 | Firing logic and safety state machine | `outputs/06-firing-and-safety.md` | Draft done (code: `fire/`, `pico/`, sim tests pass) |
| 7 | Camera and irrigation integrations | `outputs/07-integrations.md` | Draft done (code: `integrations/`, tests pass; Ring/Rachio details to verify) |
| 8 | Phone control app | `outputs/08-phone-app.md` | Draft done (code: `app/`, tests pass; not yet on hardware) |
| 9 | Test plan and scorecard | `outputs/09-test-plan.md` | Draft done (+ `outputs/09-scorecard.xlsx`, `tools/scorecard.py`) |
| 10 | Demo video, waitlist, Kickstarter prep | `outputs/10-launch.md` | Draft done (+ `launch/waitlist/index.html`) |
| 11 | Invention disclosure | `outputs/11-invention-disclosure.md` | |
| 12 | Forced-entry mode: siren, alerts, owner's-choice water (added) | `outputs/12-forced-entry-mode.md` | Draft done (code + tests) |

## Setup (claude.ai route)

1. In Claude, create a new Project called "Water Deterrent Build".
2. Paste PROMPT 0 (`CLAUDE.md`) into the Project instructions.
3. Add the Spec v0.1 and Bench Prototype Parts List (from Hark) to Project knowledge.
4. Run prompts 1 to 11 one at a time, each in its own chat. Save each answer back into Project knowledge
   before moving on.

## Setup (Claude Code route, this repo)

1. Drop Spec v0.1 and the Hark parts list into `knowledge/`.
2. Open Claude Code in this folder and paste the next prompt. `CLAUDE.md` loads automatically.
3. Have Claude write the answer to the matching `outputs/` file and update the status column above.

---

## PROMPT 1: ARCHITECTURE AND FINAL PARTS LIST

Using the spec and parts list in Project knowledge, design the bench prototype architecture: the block
diagram (camera, AI accelerator, controller, motor drivers, valve driver, power, network) and how data
flows from detection to firing. Then produce a final bill of materials as a table: part, exact spec,
quantity, a Canadian supplier type, estimated CAD price, and why. Keep the total under C$1,200 and suggest
cheaper swaps.

## PROMPT 2: WATER AND HYDRAULICS

Assume house water pressure of 40 to 80 psi and a 3/4 inch supply. Calculate the expected stream range
and flow for smooth-bore nozzle orifices from 1/8 to 3/8 inch, solid stream vs 3 to 10 Hz pulsing.
Recommend the nozzle size and solenoid valve (normally closed, fast response) that give the longest tight
stream without water hammer. Include a water-hammer arrestor spec, where to place the pressure gauge and
flow meter, and a simple test to measure real range in my backyard.

## PROMPT 3: WIRING AND POWER

Draw (as a clear text wiring diagram plus a connection table) how to wire the Raspberry Pi 5, AI HAT+,
camera, pan-tilt motors and drivers, the 12 V solenoid via a MOSFET or relay with a flyback diode, kill
switch, strobe and speaker. Size the 12 V power supply, then a solar and LiFePO4 battery option for
outdoor use. List fuses, connectors and weatherproofing (IP66 box, cable glands).

## PROMPT 4: VISION SOFTWARE (DETECT AND CLASSIFY)

Write the setup steps and Python code for on-device detection on a Raspberry Pi 5 with the AI HAT+: detect
person, raccoon, cat, dog and other animals, day and night (NoIR camera with IR illuminator). Output the
target's position in the frame at 15 frames per second or better. Include how to install everything from
a blank SD card, how to test accuracy, and how to add a "do not fire" list (my family, my dog).

## PROMPT 5: AIM AND TRACK

Write the pan-tilt tracking controller: take the target's frame position, move the turret to keep it
centred, and lead a moving target. Include tuning steps (PID or similar) I can follow with a test dummy on
a rope. Clamp tilt so the nozzle can never aim above the shoulder height of the detected person. Give the
full Python code and a calibration routine that maps camera pixels to turret angles.

## PROMPT 6: FIRING LOGIC AND SAFETY STATE MACHINE

Design and code the state machine: DISARMED, ARMED, WARNING (strobe plus "You are on camera, leave now"),
ENGAGE (stream or pulse, owner's choice), COOLDOWN, ANIMAL MODE (short gentle bursts), FAULT. Rules: fire
only when armed AND with two independent confirmations (house camera person event plus on-turret
detection), a maximum burst length, a cooldown, a family whitelist via phone presence, and a hardware kill
switch override. Log every event with a video clip and timestamp.

## PROMPT 7: CAMERA AND IRRIGATION INTEGRATIONS

Explain and code how to connect: (a) Ring cameras via the official Ring developer API (motion.human
events), through Home Assistant or directly; (b) my Rachio controller via its public API for personal use
(start or stop a zone, webhooks); (c) a generic option for any camera that supports RTSP or ONVIF. Note
that Eufy and myQ have no official API. Give the exact Home Assistant setup steps and the automations that
call the turret.

## PROMPT 8: PHONE CONTROL APP

Build a simple, secure phone web app served from the Pi: arm/disarm, stream vs pulse, animal mode on/off,
test fire, live view, event log with clips, kill switch. It should be password-protected, work on my
iPhone over home Wi-Fi, and allow remote access done safely. Give the complete code and install steps.

## PROMPT 9: TEST PLAN AND SCORECARD

Write a test plan with pass/fail targets: hit rate on a moving target at 3, 6 and 10 m; range and impact
by nozzle and pressure; person vs raccoon vs my dog accuracy, day and night; time from Ring alert to first
shot; false fires per week; and a safety test proving it never aims above shoulder height. Give me a
spreadsheet layout to record results and the video shots to capture for marketing.

## PROMPT 10: REAL DEMO VIDEO, WAITLIST AND KICKSTARTER PREP

Using real test footage only (Kickstarter requires a working prototype and bans photorealistic renders or
AI video standing in for it), write: a 2-minute video script and shot list; a 30-second social cut;
waitlist landing page copy with 5 sign-up questions (price willing to pay, current security setup,
irrigation brand, camera brand, biggest worry); and a Kickstarter page outline with reward tiers. Never
call it a weapon or claim it prevents injury or death. Disclose any AI use.

## PROMPT 11: INVENTION DISCLOSURE FOR A PATENT AGENT

Write an invention disclosure I can give a Canadian/US patent agent for a provisional application. Cover
the problem; the system (pop-up aimable head on its own mainline valve, on-turret aiming camera,
house-camera arming with double confirmation, stream/pulse modes, safety limits); alternatives and
variations; and how it differs from these known references: JP2005208833 (Hitachi), JP2004272407,
US9779598 (Bosch), US20180101960, US20230316764, US11234378. Mark it "Confidential: prepared for patent
counsel." Not legal advice.
