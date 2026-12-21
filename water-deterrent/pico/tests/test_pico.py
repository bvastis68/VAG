"""Host-side tests for the Pico water rules (run with plain CPython: `python3 -m pytest pico/tests`).

MicroPython's tick functions are stubbed with a fake clock, so every rule is checked without hardware.
"""
import importlib
import sys
import time
from pathlib import Path

import pytest

CLOCK = {"ms": 1_000_000}
time.ticks_ms = lambda: CLOCK["ms"]
time.ticks_diff = lambda a, b: a - b
time.ticks_add = lambda a, b: a + b
time.sleep_ms = lambda ms: None

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
pico = importlib.import_module("main")


def make():
    CLOCK["ms"] = 1_000_000
    t = pico.Turret(hw=False)
    run(t, 0, ["A,0,0,1"])
    return t


def run(t, ms, lines=(), motion=True, water=True, stop=False, step=5):
    """Advance the fake clock by `ms` in 5 ms loops, sending aim heartbeats every 20 ms."""
    end = CLOCK["ms"] + ms
    first = True
    while True:
        rx = list(lines) if first else []
        if not first and CLOCK["ms"] % 20 == 0:
            rx.append("A,%.2f,%.2f,1" % (t.pan_goal, t.tilt_goal))
        t.tick(CLOCK["ms"], motion, water, stop, rx)
        first = False
        if CLOCK["ms"] >= end:
            break
        CLOCK["ms"] += step


def test_fire_opens_and_caps_at_burst_max():
    t = make()
    run(t, 10, ["F,5000,1"])
    assert t.valve_open
    run(t, pico.BURST_MAX_MS + 50)
    assert not t.valve_open
    assert 1990 <= t.bursts[-1][1] <= 2010


def test_key_off_refuses_and_closes():
    t = make()
    run(t, 10, ["F,500,1"], water=False)
    assert not t.valve_open and t.refusal == "key_off"
    run(t, 10, ["F,1500,1"])
    assert t.valve_open
    run(t, 10, water=False)              # key turned mid-burst
    assert not t.valve_open


def test_estop_closes_and_latches_fault_if_water_rail_stays_live():
    t = make()
    run(t, 10, ["F,1500,1"])
    run(t, 10, motion=False, water=True)  # impossible wiring state: welded relay
    assert not t.valve_open and "water_rail_without_motion" in t.faults
    run(t, 10, ["F,500,1"])
    assert not t.valve_open and t.refusal == "fault"
    run(t, 10, ["C"])                    # clear refused while water rail live
    assert t.faults
    run(t, 10, ["C"], water=False)
    assert not t.faults


def test_cooldown_between_bursts():
    t = make()
    run(t, 10, ["F,300,1"])
    run(t, 400)
    assert not t.valve_open
    run(t, 10, ["F,300,2"])
    assert not t.valve_open and t.refusal == "cooldown"
    run(t, pico.MIN_OFF_MS)
    run(t, 10, ["F,300,3"])
    assert t.valve_open


def test_rolling_budget():
    t = make()
    total = 0
    for i in range(10):
        run(t, 10, ["F,2000,%d" % i])
        run(t, 2100)
        total = sum(d for _, d in t.bursts)
        run(t, pico.MIN_OFF_MS)
    assert total <= pico.BUDGET_MS + 50
    run(t, 10, ["F,2000,99"])
    assert not t.valve_open and t.refusal == "budget"


def test_link_loss_closes_valve():
    t = make()
    run(t, 10, ["F,2000,1"])
    assert t.valve_open
    for _ in range(120):                 # 600 ms with no heartbeats
        CLOCK["ms"] += 5
        t.tick(CLOCK["ms"], True, True, False, [])
    assert not t.valve_open and t.mode == "NOLINK"


def test_tilt_clamped_and_no_water_while_slewing():
    t = make()
    run(t, 10, ["A,0,30,2"])
    assert t.tilt_goal == pico.TILT_MAX
    t2 = make()
    t2.tick(CLOCK["ms"], True, True, False, ["A,40,0,2", "F,500,1"])
    assert not t2.valve_open and t2.refusal == "moving"


def test_raw_mode_never_fires():
    t = make()
    t.pan_pwm = t.tilt_pwm = type("P", (), {"duty_ns": lambda self, v: None})()
    run(t, 10, ["R,1500,1500"], water=False)
    assert t.raw
    run(t, 10, ["F,500,1"], water=False)
    assert not t.valve_open
    run(t, 10, ["R,1500,1500"], water=True)
    assert "raw_refused_water_live" in t.faults


def test_tilt_stop_switch_faults():
    t = make()
    run(t, 10, stop=True)
    assert "tilt_stop_hit" in t.faults and t.mode == "FAULT"


def test_chopper_stall_shuts_valve():
    t = make()
    run(t, 10, ["P,50", "F,2000,1"])
    t.last_hall = CLOCK["ms"]
    run(t, 1100)                         # no Hall pulses
    assert not t.valve_open and "chopper_stall" in t.faults


def test_status_line_format():
    t = make()
    parts = t.status_line(CLOCK["ms"], 12.0, 12.0, False).strip().split(",")
    assert parts[0] == "S" and len(parts) == 13
