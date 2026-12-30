"""State machine tests: every rule in Prompt 6, simulated at 50 Hz."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import statemachine as sm  # noqa: E402
from eventlog import EventLog, verify  # noqa: E402
from statemachine import FireConfig, FireMachine, Inputs  # noqa: E402

PICO_OK = {"mode": "OK", "rail_motion_v": 12.0, "rail_water_v": 12.0, "cool_ms": 0, "valve": False}


class Sim:
    def __init__(self, **cfg):
        self.fm = FireMachine(FireConfig(arm_exit_delay_s=2, **cfg))
        self.t = 1000.0
        self.pico = dict(PICO_OK)
        self.pico_age = 0.05
        self.app_armed = False
        self.targets = []
        self.aim = None
        self.events = {}
        self.family_home = False
        self.family_in_yard = False
        self.guest = False
        self.irrigation = False
        self.video_ok = True
        self.approve_t = self.stop_t = self.clear_t = self.test_t = 0.0
        self.approve_mode = "ground"
        self.test_aimed = True
        self.acts = []

    def video(self):
        eid = self.fm.event_id
        return {"t": self.t, "ok": self.video_ok, "recording": self.video_ok and eid is not None, "event_id": eid}

    def run(self, secs, dt=0.02):
        n = max(1, int(round(secs / dt)))
        for _ in range(n):
            self.t += dt
            vision = {"t": self.t, "targets": self.targets}
            aim = dict(self.aim, t=self.t) if self.aim else None
            i = Inputs(now=self.t, app_armed=self.app_armed, pico=self.pico, pico_age=self.pico_age,
                       vision=vision, aim=aim, events=self.events, family_home=self.family_home,
                       family_in_yard=self.family_in_yard, guest_mode=self.guest, video=self.video(),
                       irrigation_running=self.irrigation,
                       approve_t=self.approve_t, approve_mode=self.approve_mode, stop_t=self.stop_t, clear_t=self.clear_t,
                       test_t=self.test_t, test_aimed=self.test_aimed)
            self.acts += self.fm.step(i)
        return self.fm.state

    def fires(self):
        return [a for a in self.acts if a[0] == "fire"]

    def arm(self):
        self.app_armed = True
        self.run(2.1)
        assert self.fm.state == sm.ARMED


def raccoon(eligible=True, reasons=()):
    return {"id": 7, "cat": "animal", "confirmed": True, "eligible": eligible, "reasons": list(reasons)}


def person(reasons=("human_warning_only",)):
    return {"id": 3, "cat": "person", "confirmed": True, "eligible": False, "reasons": list(reasons)}


AIM_OK = {"target": 7, "water_ok": True, "on_target": True, "reasons": []}


# ---------------------------------------------------------------- arming
def test_boots_disarmed_and_needs_key_and_app():
    s = Sim()
    s.run(1)
    assert s.fm.state == sm.DISARMED
    s.pico["rail_water_v"] = 0.0          # key OFF
    s.app_armed = True
    s.run(1)
    assert s.fm.state == sm.DISARMED
    s.pico["rail_water_v"] = 12.0
    s.run(0.1)
    assert s.fm.state == sm.ARMED


def test_exit_delay_blind():
    s = Sim()
    s.app_armed = True
    s.targets, s.aim, s.events = [raccoon()], AIM_OK, {"pir": 1e12}
    s.run(1.0)
    assert s.fm.state == sm.ARMED and not s.fires()


# ---------------------------------------------------------------- animal mode
def test_animal_needs_second_confirmation():
    s = Sim()
    s.arm()
    s.targets, s.aim = [raccoon()], AIM_OK
    s.run(3)
    assert s.fm.state == sm.ARMED and not s.fires()      # turret alone is not enough
    s.events["pir"] = s.t
    s.run(0.1)
    assert s.fm.state == sm.ANIMAL


def test_animal_sequence_chirp_bursts_cooldown():
    s = Sim()
    s.arm()
    s.targets, s.aim, s.events["house_motion"] = [raccoon()], AIM_OK, s.t
    s.run(15)
    assert ("voice", "chirp") in s.acts
    assert [a[1] for a in s.fires()] == [600, 600, 600]
    assert s.fm.state == sm.COOLDOWN
    s.targets = []
    s.run(21)
    assert s.fm.state == sm.ARMED


def test_no_video_no_water():
    s = Sim()
    s.video_ok = False
    s.arm()
    s.targets, s.aim, s.events["pir"] = [raccoon()], AIM_OK, s.t
    s.run(5)
    assert s.fm.state == sm.ANIMAL and not s.fires() and "no_video" in s.fm.why


def test_aim_block_reasons_stop_water():
    s = Sim()
    s.arm()
    s.targets, s.events["pir"] = [raccoon()], s.t
    s.aim = {"target": 7, "water_ok": False, "on_target": True, "reasons": ["too_close"]}
    s.run(5)
    assert not s.fires() and "aim:too_close" in s.fm.why


def test_person_appearing_aborts_animal_mode():
    s = Sim()
    s.arm()
    s.targets, s.aim, s.events["pir"] = [raccoon()], AIM_OK, s.t
    s.run(1.0)
    assert s.fires()
    s.targets = [raccoon(), person()]
    s.acts = []
    s.run(0.04)
    assert s.fm.state == sm.COOLDOWN and ("valve_stop",) in s.acts


def test_family_in_yard_blocks_animal_water():
    s = Sim()
    s.arm()
    s.family_in_yard = True
    s.targets, s.aim, s.events["pir"] = [raccoon()], AIM_OK, s.t
    s.run(5)
    assert not s.fires()


def test_pulse_mode_only_with_chopper():
    s = Sim(engage_mode="pulse", chopper_fitted=False)
    s.arm()
    s.targets, s.aim, s.events["pir"] = [raccoon()], AIM_OK, s.t
    s.run(2)
    assert ("chopper", 0) in s.acts
    s2 = Sim(engage_mode="pulse", chopper_fitted=True)
    s2.arm()
    s2.targets, s2.aim, s2.events["pir"] = [raccoon()], AIM_OK, s2.t
    s2.run(2)
    assert ("chopper", 60) in s2.acts


# ---------------------------------------------------------------- people: warning only
def test_person_needs_house_camera_and_turret():
    s = Sim()
    s.arm()
    s.targets = [person()]
    s.run(3)
    assert s.fm.state == sm.ARMED                    # turret alone: nothing
    s.events["house_person"] = s.t
    s.run(0.1)
    assert s.fm.state == sm.WARNING
    assert ("strobe", True) in s.acts and ("voice", "warning") in s.acts


def test_warning_never_fires_and_times_out():
    s = Sim()
    s.arm()
    s.targets, s.events["house_person"] = [person()], s.t
    s.aim = {"target": 3, "water_ok": True, "on_target": True, "reasons": []}
    s.approve_t = s.t + 10                            # even an owner tap does nothing in v0.1
    s.run(61)
    assert not s.fires()
    assert s.fm.state == sm.COOLDOWN
    assert sum(1 for a in s.acts if a == ("voice", "warning")) >= 7


def test_family_home_suppresses_warning():
    s = Sim()
    s.family_home = True
    s.arm()
    s.targets, s.events["house_person"] = [person()], s.t
    s.run(3)
    assert s.fm.state == sm.ARMED


def test_person_in_no_fire_zone_gets_no_warning():
    s = Sim()
    s.arm()
    s.targets, s.events["house_person"] = [person(("human_warning_only", "zone:sidewalk"))], s.t
    s.run(3)
    assert s.fm.state == sm.ARMED


def test_human_water_locked_in_code_even_if_config_true():
    s = Sim(human_water=True)
    s.arm()
    s.targets, s.events["house_person"] = [person()], s.t
    s.run(9)
    s.approve_t = s.t
    s.run(5)
    assert s.fm.state == sm.WARNING and not s.fires()


def test_human_water_path_if_ever_unlocked(monkeypatch):
    """Owner's choice path, once unlocked: forced entry + warning time + an owner tap for EACH burst."""
    monkeypatch.setattr(sm, "HUMAN_WATER_BUILD", True)
    s = Sim(human_water=True)
    s.arm()
    p = {"id": 3, "cat": "person", "confirmed": True, "eligible": True, "reasons": []}  # vision cleared too
    s.targets, s.events["house_person"] = [p], s.t
    s.events["door_forced"] = s.t
    s.aim = {"target": 3, "water_ok": True, "on_target": True, "reasons": []}
    s.run(3)
    s.approve_t = s.t                                 # tap before min warning: ignored
    s.events["house_person"] = s.t
    s.run(6)
    assert not s.fires()                              # early tap does not carry over
    s.approve_t = s.t
    s.events["house_person"] = s.t
    s.run(1)
    assert len(s.fires()) == 1                        # one tap = one burst
    s.run(6)
    assert len(s.fires()) == 1


# ---------------------------------------------------------------- kill paths and faults
def test_key_off_mid_event_disarms_and_stops_valve():
    s = Sim()
    s.arm()
    s.targets, s.aim, s.events["pir"] = [raccoon()], AIM_OK, s.t
    s.run(1)
    s.acts = []
    s.pico["rail_water_v"] = 0.0
    s.run(0.04)
    assert s.fm.state == sm.DISARMED and ("valve_stop",) in s.acts


def test_estop_disarms():
    s = Sim()
    s.arm()
    s.pico["rail_motion_v"] = 0.0
    s.pico["rail_water_v"] = 0.0
    s.run(0.04)
    assert s.fm.state == sm.DISARMED


def test_app_stop():
    s = Sim()
    s.arm()
    s.stop_t = s.t
    s.app_armed = False
    s.run(0.04)
    assert s.fm.state == sm.DISARMED


def test_pico_link_loss_faults_and_clear_needs_key_off():
    s = Sim()
    s.arm()
    s.pico_age = 2.0
    s.run(0.04)
    assert s.fm.state == sm.FAULT
    s.pico_age = 0.05
    s.clear_t = s.t
    s.run(0.04)
    assert s.fm.state == sm.FAULT                     # key still ON: refused
    s.pico["rail_water_v"] = 0.0
    s.clear_t = s.t + 0.01
    s.run(0.04)
    assert s.fm.state == sm.DISARMED


def test_pico_fault_mode_faults():
    s = Sim()
    s.arm()
    s.pico["mode"] = "FAULT"
    s.run(0.04)
    assert s.fm.state == sm.FAULT


def test_stale_vision_means_no_target():
    s = Sim()
    s.arm()
    s.targets, s.aim, s.events["pir"] = [raccoon()], AIM_OK, s.t
    s.fm.cfg.stale_s = -1                             # every vision message counts as stale
    s.run(3)
    assert s.fm.state == sm.ARMED and not s.fires()


# ---------------------------------------------------------------- event log
def test_event_log_chain_detects_tampering(tmp_path):
    log = EventLog(tmp_path)
    for n in range(5):
        log.write("state", {"n": n}, 1_700_000_000 + n)
    f = next(tmp_path.glob("*.jsonl"))
    assert verify(f)[0]
    lines = f.read_text().splitlines()
    lines[2] = lines[2].replace('"n":2', '"n":9')
    f.write_text("\n".join(lines) + "\n")
    ok, msg = verify(f)
    assert not ok and "line 3" in msg



def test_irrigation_running_blocks_water():
    s = Sim()
    s.irrigation = True
    s.arm()
    s.targets, s.aim, s.events["pir"] = [raccoon()], AIM_OK, s.t
    s.run(3)
    assert not s.fires() and "irrigation_running" in s.fm.why
    s.irrigation = False
    s.run(1.5)
    assert s.fires()



def test_house_event_time_rules():
    import importlib.util
    spec = importlib.util.spec_from_file_location("fire_main", Path(__file__).resolve().parents[1] / "main.py")
    fm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fm)
    now = 2_000_000_000.0
    assert fm.event_time("on", False, now) == now
    assert fm.event_time('{"t": %f}' % (now - 4), False, now) == now - 4
    assert fm.event_time('{"t": %f}' % (now - 60), False, now) is None     # stale
    assert fm.event_time("on", True, now) is None                          # retained replay
    assert fm.event_time("off", False, now) is None
    assert fm.event_time('{"t": %f}' % (now + 30), False, now) is None     # clock skew / bogus


# ---------------------------------------------------------------- Prompt 8: app controls
def logs(s, kind):
    return [a[2] for a in s.acts if a[0] == "log" and a[1] == kind]


def test_test_fire_happy_path():
    s = Sim()
    s.run(0.5)
    s.test_t = s.t
    s.run(1)
    assert [a[1] for a in s.fires()] == [400]
    assert logs(s, "test_fire") and s.fm.state == sm.DISARMED and not s.fm.test_active
    assert any(a[0] == "record" and a[1].endswith("-test") for a in s.acts)
    s.run(3)
    assert len(s.fires()) == 1                     # one request = one burst


def test_test_fire_blocked_by_person_key_armed_and_aim():
    s = Sim()
    s.targets = [person()]
    s.test_t = s.t
    s.run(6)
    assert not s.fires() and "person_in_frame" in logs(s, "refused")[-1]["why"]
    s = Sim()
    s.pico["rail_water_v"] = 0.0
    s.test_t = s.t
    s.run(6)
    assert not s.fires() and "key_off" in logs(s, "refused")[-1]["why"]
    s = Sim()
    s.test_aimed = False
    s.test_t = s.t
    s.run(2)
    assert not s.fires() and s.fm.test_active and "aiming" in s.fm.why
    s.test_aimed = True
    s.run(0.1)
    assert len(s.fires()) == 1
    s = Sim()
    s.arm()
    s.test_t = s.t
    s.run(1)
    assert not s.fires() and logs(s, "refused")[-1]["why"] == "disarm first"


def test_test_fire_needs_video_and_stop_cancels():
    s = Sim()
    s.video_ok = False
    s.test_t = s.t
    s.run(2)
    assert not s.fires()
    s.stop_t = s.t
    s.run(0.1)
    assert not s.fm.test_active and "cancelled_by_stop" in logs(s, "refused")[-1]["why"]


def test_test_target_never_points_up():
    fm = FireMachine(FireConfig(test_tilt_deg=8.0, test_ms=5000))
    assert fm.test_target()[1] == 0.0


def test_animal_mode_off_ignores_animals():
    s = Sim(animal_mode=False)
    s.arm()
    s.targets, s.aim = [raccoon()], AIM_OK
    s.events["pir"] = s.t
    s.run(2)
    assert s.fm.state == sm.ARMED and not s.fires()


def test_signed_commands_and_settings():
    import importlib.util
    spec = importlib.util.spec_from_file_location("fire_main", Path(__file__).resolve().parents[1] / "main.py")
    main = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(main)
    from cmdsign import Nonces, sign
    key = bytes(range(32))
    sh, n = main.Shared(), Nonces()
    assert main.handle_cmd(sh, '{"cmd":"arm"}', 1000.0, key, n)[1:3] == (False, "unsigned")
    assert main.handle_cmd(sh, "stop", 1000.0, key, n)[1] is True and sh.stop_t == 1000.0
    msg = sign(key, {"cmd": "arm", "user": "billy"}, now=1000.0)
    import json
    raw = json.dumps(msg)
    assert main.handle_cmd(sh, raw, 1001.0, key, n)[1:3] == (True, "signed") and sh.app_armed
    assert main.handle_cmd(sh, raw, 1001.0, key, n)[2] == "replay"
    assert main.handle_cmd(sh, json.dumps(sign(key, {"cmd": "arm"}, now=900.0)), 1000.0, key, n)[2] == \
        "stale_or_clock_wrong"
    forged = dict(sign(bytes(32), {"cmd": "test"}, now=1000.0))
    assert main.handle_cmd(sh, json.dumps(forged), 1000.0, key, n)[2] == "bad_signature"
    assert main.handle_cmd(sh, json.dumps(sign(key, {"cmd": "arm"}, now=1000.0)), 1000.0, None, n)[2] == \
        "no_cmd_key_on_turret"
    main.handle_cmd(sh, json.dumps(sign(key, {"cmd": "set", "animal_mode": False}, now=1000.0)), 1000.0, key, n)
    assert sh.settings_q == [{"animal_mode": False}]

    fm = FireMachine(FireConfig())
    assert main.apply_settings(fm, {"engage_mode": "pulse"}) == "chopper_not_fitted"
    assert main.apply_settings(fm, {"engage_mode": "spray"}) == "bad_value:engage_mode"
    assert main.apply_settings(fm, {"animal_mode": False}) is None and fm.cfg.animal_mode is False
    fm.state = sm.ANIMAL
    assert main.apply_settings(fm, {"animal_mode": True}) == "busy:ANIMAL"


# ---------------------------------------------------------------- forced entry, siren, owner's choice
PERSON = {"id": 7, "cat": "person", "confirmed": True, "eligible": True, "reasons": []}
AIM_P = {"target": 7, "water_ok": True, "on_target": True, "reasons": []}


def _person_sim(**cfg):
    s = Sim(**cfg)
    s.arm()
    s.targets, s.aim, s.events["house_person"] = [dict(PERSON)], AIM_P, s.t
    return s


def test_person_never_gets_water_automatically_even_with_forced_entry():
    s = _person_sim()
    s.events["door_forced"] = s.t
    s.run(30)
    assert s.fm.state == sm.WARNING and not s.fires()


def test_forced_entry_sounds_siren_voice_and_alert():
    s = _person_sim()
    s.run(1)
    s.events["glass_break"] = s.t
    s.run(0.1)
    assert ("siren", True) in s.acts
    assert ("voice", "forced_entry") in s.acts
    assert any(a[0] == "notify" and a[1] == "forced_entry" for a in s.acts)


def test_siren_starts_after_ignored_warning_and_stops_at_max():
    s = _person_sim(siren_after_s=10, siren_max_s=20, warn_max_s=120)
    s.run(9)
    assert ("siren", True) not in s.acts
    s.run(2)
    assert ("siren", True) in s.acts
    s.events["house_person"] = s.t
    s.run(20)
    assert ("siren", False) in s.acts and not s.fm.siren_on


def test_siren_off_when_person_leaves():
    s = _person_sim()
    s.events["door_forced"] = s.t
    s.run(1)
    s.targets = []
    s.run(5)
    assert s.fm.state == sm.COOLDOWN and ("siren", False) in s.acts


def test_forced_entry_alarms_even_when_family_home_but_no_water(monkeypatch):
    monkeypatch.setattr(sm, "HUMAN_WATER_BUILD", True)
    s = Sim(human_water=True)
    s.family_home = True
    s.arm()
    s.targets, s.aim, s.events["house_person"] = [dict(PERSON)], AIM_P, s.t
    s.events["door_forced"] = s.t
    s.run(10)
    assert s.fm.state == sm.WARNING and ("siren", True) in s.acts
    s.approve_t, s.approve_mode = s.t, "soak"
    s.run(1)
    assert not s.fires()                              # family home: never water


def test_owner_tap_without_forced_entry_does_nothing(monkeypatch):
    monkeypatch.setattr(sm, "HUMAN_WATER_BUILD", True)
    s = _person_sim(human_water=True)
    s.run(10)
    s.approve_t, s.events["house_person"] = s.t, s.t
    s.run(1)
    assert not s.fires()


def test_owner_tap_while_locked_does_nothing():
    s = _person_sim()                                 # both locks off (shipping default)
    s.events["door_forced"] = s.t
    s.run(10)
    s.approve_t, s.events["house_person"] = s.t, s.t
    s.run(1)
    assert not s.fires()


@pytest.mark.parametrize("mode", ["ground", "soak"])
def test_owner_choice_mode_is_logged(monkeypatch, mode):
    monkeypatch.setattr(sm, "HUMAN_WATER_BUILD", True)
    s = _person_sim(human_water=True)
    s.events["door_forced"] = s.t
    s.run(9)
    s.approve_t, s.approve_mode, s.events["house_person"] = s.t, mode, s.t
    s.run(1)
    bursts = [a for a in s.acts if a[0] == "log" and a[1] == "burst"]
    assert len(s.fires()) == 1 and bursts[-1][2]["water_mode"] == mode
    s.run(5)
    assert len(s.fires()) == 1                        # second burst needs a second tap
