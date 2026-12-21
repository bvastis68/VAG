# Water Deterrent Build

Camera-guided outdoor water deterrent. Bench prototype first (hose-fed, on a post), then a hidden pop-up
head on its own irrigation mainline valve.

| File | What it is |
|------|------------|
| `CLAUDE.md` | Prompt 0, the project instructions. Auto-loads in Claude Code; paste into a claude.ai Project otherwise |
| `prompts.md` | Prompts 1 to 11 with a status tracker and setup steps |
| `knowledge/` | Drop Spec v0.1 and the Hark bench parts list here |
| `outputs/` | One file per prompt answer. Prompts 1–5 done (draft) |
| `tools/hydraulics.py` | Flow/reach/water-hammer calculator. Calibrate with your backyard readings |
| `vision/` | Detection, tracking, do-not-fire policy, install script, accuracy evaluator |
| `aim/` | Pan-tilt controller, lead, shoulder clamp, Pico link, calibration routines |
| `pico/` | Pico 2 safety-controller firmware (MicroPython): limits, heartbeat, faults |

Next: Prompt 6 (firing logic and safety state machine).
