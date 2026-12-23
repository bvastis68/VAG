# Water Deterrent Build

Camera-guided outdoor water deterrent. Bench prototype first (hose-fed, on a post), then a hidden pop-up
head on its own irrigation mainline valve.

| File | What it is |
|------|------------|
| `CLAUDE.md` | Prompt 0, the project instructions. Auto-loads in Claude Code; paste into a claude.ai Project otherwise |
| `prompts.md` | Prompts 1 to 11 with a status tracker and setup steps |
| `knowledge/` | Drop Spec v0.1 and the Hark bench parts list here |
| `outputs/` | One file per prompt answer. Prompts 1–10 done (draft) |
| `tools/hydraulics.py` | Flow/reach/water-hammer calculator. Calibrate with your backyard readings |
| `tools/scorecard.py`, `tools/make_scorecard_xlsx.py` | Score test results from the event log (safety audit, latency, false fires); build the results workbook |
| `vision/` | Detection, tracking, do-not-fire policy, install script, accuracy evaluator |
| `aim/` | Pan-tilt controller, lead, shoulder clamp, Pico link, calibration routines |
| `pico/` | Pico 2 safety-controller firmware (MicroPython): limits, valve rules, heartbeat, faults |
| `fire/` | Firing state machine, tamper-evident event log, strobe/voice/PIR, service (runs aim + fire) |
| `integrations/` | Home Assistant package, Ring webhook receiver, Rachio client, Frigate example, nightly backup |
| `launch/` | Waitlist landing page (static; connect the form, add real footage before publishing) |
| `app/` | Phone control web app: sign-in, arm/disarm, STOP, test fire, live view, event history with clips |

Next: Prompt 11 (invention disclosure for a patent agent).
