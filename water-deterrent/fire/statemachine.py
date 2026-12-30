"""Firing logic and safety state machine (Prompt 6). Pure logic: no hardware, no network. Fully unit-tested.

States:  DISARMED -> ARMED -> WARNING  -> (ENGAGE, owner's choice in the app, forced entry only) -> COOLDOWN
                           -> ANIMAL   -> COOLDOWN
         any state -> FAULT (Pico fault or link loss), cleared only by a person: app "clear" with the key OFF.

People (forced-entry mode, added after Prompt 11):
  1. Person confirmed -> strobe + voice warning, recorded.
  2. Door-forced or glass-break sensor -> "forced entry": siren + "police have been called" + phone alert.
     The siren also starts after siren_after_s of warning, and stops after siren_max_s (bylaws, hearing).
  3. Water at or near a person is NEVER automatic. During a forced-entry event the OWNER may choose in the
     app, one tap per burst, after the minimum warning:
       "ground" = a warning burst aimed at the ground short of the person, or
       "soak"   = a burst aimed below shoulder height (same tilt ceiling and Pico limits as always).
     Both stay behind the two locks below until the owner turns them on.

The Pi only REQUESTS water. The Pico (pico/main.py) enforces the hard limits again on its own.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

# Second, code-level lock on water at people. Changing this needs a code change AND the config flag AND a
# fresh owner approval on the phone for every single burst. Leave False until a Canadian criminal lawyer has
# given a written opinion (see outputs/01 and 06).
HUMAN_WATER_BUILD = False

DISARMED, ARMED, WARNING, ENGAGE, ANIMAL, COOLDOWN, FAULT = (
    "DISARMED", "ARMED", "WARNING", "ENGAGE", "ANIMAL", "COOLDOWN", "FAULT")


@dataclass
class FireConfig:
    arm_exit_delay_s: float = 30.0          # time to walk away after arming
    confirm_window_s: float = 10.0          # house-camera event must be this recent to count
    person_confirm: tuple = ("house_person",)
    animal_confirm: tuple = ("pir", "house_motion", "house_animal")
    animal_categories: tuple = ("animal",)  # "dog" left out by default: neighbours' dogs, walkers
    # warning (people)
    warn_repeat_s: float = 8.0              # replay the voice message this often
    warn_max_s: float = 60.0                # then go quiet (nuisance / bylaw)
    min_warn_s: float = 8.0                 # people: minimum warning before ENGAGE could ever be considered
    # water
    engage_mode: str = "stream"             # "stream" or "pulse" (pulse needs the chopper fitted)
    chopper_fitted: bool = False
    pulse_duty_pct: int = 60
    person_burst_ms: int = 1500
    person_max_bursts: int = 2
    animal_burst_ms: int = 600
    animal_max_bursts: int = 3
    burst_gap_s: float = 3.5                # matches Pico MIN_OFF_MS + margin
    animal_chirp: bool = True               # short sound before the first animal burst
    animal_chirp_lead_s: float = 0.7
    # timing
    lost_s: float = 3.0                     # target gone this long -> end of event
    cooldown_s: float = 20.0
    stale_s: float = 1.0                    # vision / aim messages older than this = blind
    pico_stale_s: float = 0.5
    record_hold_s: float = 15.0             # keep recording this long after the last trigger
    require_video: bool = True              # no recording = no water
    animal_mode: bool = True                # app switch (Prompt 8): off = turret ignores animals
    test_ms: int = 400                      # app "test fire" burst (Prompt 8), clamped 100-800
    test_pan_deg: float = 0.0               # test spot: a patch of lawn in clear view
    test_tilt_deg: float = -4.0             # must point DOWN (<= 0); clamped
    test_window_s: float = 5.0              # a test request expires if it can't fire within this time
    human_water: bool = False               # config half of the human-water lock (see HUMAN_WATER_BUILD)
    # forced entry + siren
    forced_entry_sources: tuple = ("door_forced", "glass_break")   # door contact forced / glass-break sensor
    forced_entry_window_s: float = 30.0     # a forced-entry sensor event this recent counts
    siren_after_s: float = 10.0             # warning this long without leaving -> siren
    siren_max_s: float = 180.0              # siren cut-off (municipal alarm bylaws, hearing)
    ground_short_m: float = 1.5             # "ground" burst lands this far short of the person


@dataclass
class Inputs:
    """Everything the machine looks at, refreshed by fire/main.py every tick."""
    now: float
    app_armed: bool = False
    pico: dict = field(default_factory=dict)        # latest Pico status (link.py format)
    pico_age: float = 99.0
    vision: dict | None = None                      # latest turret/vision message
    aim: dict | None = None                         # latest aim state (turret/aim format)
    events: dict = field(default_factory=dict)      # source -> last epoch seconds (house_person, pir, ...)
    family_home: bool = True
    family_in_yard: bool = False
    guest_mode: bool = False
    irrigation_running: bool = False                # Rachio zone on: mainline pressure is down (Prompt 7)
    video: dict = field(default_factory=dict)       # {"ok", "recording", "event_id", "t"}
    approve_t: float = 0.0                          # last owner "approve water" tap (human water only)
    approve_mode: str = "ground"                    # what that tap chose: "ground" or "soak"
    stop_t: float = 0.0                             # last app STOP tap
    clear_t: float = 0.0                            # last app "clear fault" tap
    test_t: float = 0.0                             # last signed app "test fire" request (Prompt 8)
    test_aimed: bool = False                        # Pico reports the servos at the test spot


class FireMachine:
    def __init__(self, cfg: FireConfig | None = None):
        self.cfg = cfg or FireConfig()
        self.state = DISARMED
        self.since = 0.0
        self.handled_test = 0.0
        self.test_started = None                    # epoch s while a test fire is pending
        self.armed_at = None
        self.event_id = None
        self.target_id = None
        self.target_cat = None
        self.last_seen = 0.0
        self.bursts = 0
        self.last_burst = -1e9
        self.last_voice = -1e9
        self.chirp_at = None
        self.last_record = -1e9
        self.handled_stop = 0.0
        self.handled_clear = 0.0
        self.why = []
        self.warn_started = None
        self.siren_on = False
        self.siren_started = None
        self.forced = False
        self.water_mode = None                      # "ground" / "soak" for the burst the owner approved

    # ------------------------------------------------------------------ helpers
    def _go(self, new, i, reason, acts):
        acts.append(("log", "state", {"from": self.state, "to": new, "reason": reason,
                                      "event_id": self.event_id, "target": self.target_id,
                                      "category": self.target_cat}))
        self.state, self.since = new, i.now
        if new in (DISARMED, COOLDOWN, FAULT, ARMED):
            acts.append(("valve_stop",))
            acts.append(("strobe", False))
            if self.siren_on:
                acts.append(("siren", False))
            self.siren_on, self.siren_started, self.forced, self.water_mode = False, None, False, None
        if new == ANIMAL:
            self.chirp_at = None

    def _new_event(self, i, kind, tgt):
        self.event_id = time.strftime("%Y%m%d-%H%M%S", time.localtime(i.now)) + f"-{kind}"
        self.target_id, self.target_cat = tgt["id"], tgt["cat"]
        self.last_seen, self.bursts, self.last_burst = i.now, 0, -1e9
        self.last_voice = -1e9

    def _recent(self, i, sources):
        w = self.cfg.confirm_window_s
        return [s for s in sources if i.now - i.events.get(s, -1e9) <= w]

    def _fresh(self, msg, i):
        return msg is not None and i.now - msg.get("t", -1e9) <= self.cfg.stale_s

    def _targets(self, i):
        return i.vision.get("targets", []) if self._fresh(i.vision, i) else []

    def _video_ready(self, i):
        v = i.video
        return (not self.cfg.require_video) or (
            v.get("ok") and v.get("recording") and v.get("event_id") == self.event_id
            and i.now - v.get("t", -1e9) <= 3.0)

    def _keep_recording(self, i, acts):
        if i.now - self.last_record >= 2.0:
            acts.append(("record", self.event_id, self.cfg.record_hold_s))
            self.last_record = i.now

    def _water_blockers(self, i, tgt):
        """Reasons the current target may not get water right now (empty list = clear)."""
        c, why = self.cfg, []
        if not i.pico.get("rail_water_v", 0) > 9.0:
            why.append("key_off")
        if self.cfg.require_video and not self._video_ready(i):
            why.append("no_video")
        if tgt is None:
            why.append("target_lost")
            return why
        if not tgt.get("eligible"):
            why += ["vision:" + r for r in tgt.get("reasons", [])] or ["vision:ineligible"]
        aim = i.aim if self._fresh(i.aim, i) else None
        if aim is None or aim.get("target") != tgt["id"]:
            why.append("aim_not_on_target")
        else:
            if not aim.get("water_ok"):
                why += ["aim:" + r for r in aim.get("reasons", [])] or ["aim:blocked"]
            if not aim.get("on_target"):
                why.append("aim_settling")
        if i.family_in_yard:
            why.append("family_in_yard")
        if i.guest_mode:
            why.append("guest_mode")
        if i.irrigation_running:
            why.append("irrigation_running")
        if any(t["cat"] == "person" for t in self._targets(i)) and tgt["cat"] != "person":
            why.append("person_in_frame")
        if i.now - self.last_burst < c.burst_gap_s or i.pico.get("cool_ms", 0) > 0:
            why.append("gap")
        return why

    def _forced_entry(self, i):
        w = self.cfg.forced_entry_window_s
        return [s for s in self.cfg.forced_entry_sources if i.now - i.events.get(s, -1e9) <= w]

    def _siren(self, i, acts):
        """Siren on for forced entry, or after siren_after_s of warning; off after siren_max_s."""
        c = self.cfg
        want = self.forced or (self.warn_started is not None and i.now - self.warn_started >= c.siren_after_s)
        if self.siren_started is not None and i.now - self.siren_started >= c.siren_max_s:
            want = False
        if want and not self.siren_on and self.siren_started is None:
            self.siren_on, self.siren_started = True, i.now
            acts.append(("siren", True))
            acts.append(("log", "siren", {"event_id": self.event_id, "on": True,
                                          "why": "forced_entry" if self.forced else "warning_ignored"}))
        elif not want and self.siren_on:
            self.siren_on = False
            acts.append(("siren", False))
            acts.append(("log", "siren", {"event_id": self.event_id, "on": False, "why": "max_time"}))

    def _check_forced(self, i, acts):
        hits = self._forced_entry(i)
        if hits and not self.forced:
            self.forced = True
            acts.append(("log", "forced_entry", {"event_id": self.event_id, "sources": hits,
                                                 "target": self.target_id}))
            acts.append(("voice", "forced_entry"))
            acts.append(("notify", "forced_entry", self.event_id))
            self.last_voice = i.now

    def _fire(self, i, ms, acts, tgt):
        c = self.cfg
        pulse = c.engage_mode == "pulse" and c.chopper_fitted
        acts.append(("chopper", c.pulse_duty_pct if pulse else 0))
        acts.append(("fire", ms))
        self.bursts += 1
        self.last_burst = i.now
        acts.append(("log", "burst", {"event_id": self.event_id, "n": self.bursts, "ms": ms,
                                      "mode": "pulse" if pulse else "stream", "target": tgt["id"],
                                      "water_mode": self.water_mode if tgt["cat"] == "person" else "animal",
                                      "category": tgt["cat"], "aim": i.aim}))

    # ------------------------------------------------------------------ main entry
    def step(self, i: Inputs):
        """Advance one tick. Returns a list of actions for fire/main.py to carry out."""
        c, acts = self.cfg, []
        key_on = i.pico.get("rail_water_v", 0) > 9.0
        estop = i.pico.get("rail_motion_v", 0) <= 9.0 if i.pico else True

        # 1. FAULT beats everything except DISARMED-with-no-key.
        pico_bad = i.pico_age > c.pico_stale_s or i.pico.get("mode") == "FAULT"
        if self.state == FAULT:
            acts.append(("valve_stop",))
            if i.clear_t > self.handled_clear:
                self.handled_clear = i.clear_t
                if not key_on and not pico_bad:
                    self._go(DISARMED, i, "fault_cleared", acts)
                else:
                    acts.append(("log", "refused", {"what": "clear_fault", "why": "turn the key OFF first"}))
            return acts
        if pico_bad and (self.state != DISARMED or key_on):
            self._go(FAULT, i, "pico_fault" if i.pico.get("mode") == "FAULT" else "pico_link_lost", acts)
            return acts

        # 2. Kill paths: STOP tap, E-stop, key off, app disarm.
        if i.stop_t > self.handled_stop:
            self.handled_stop = i.stop_t
            if self.test_started is not None:
                self._end_test(i, acts, "cancelled_by_stop")
            if self.state != DISARMED:
                self._go(DISARMED, i, "app_stop", acts)
            return acts
        armed = i.app_armed and key_on and not estop
        if not armed:
            if self.state != DISARMED:
                self._go(DISARMED, i, "estop" if estop else ("key_off" if not key_on else "app_disarm"), acts)
            self.armed_at = None
            self._test(i, acts, key_on, estop)
            return acts
        if self.test_started is not None:
            self._end_test(i, acts, "armed")
        elif i.test_t > self.handled_test:
            self.handled_test = i.test_t
            acts.append(("log", "refused", {"what": "test_fire", "why": "disarm first"}))
        if self.state == DISARMED:
            self.armed_at = i.now
            self._go(ARMED, i, "armed", acts)
            return acts
        if i.now - self.armed_at < c.arm_exit_delay_s:
            return acts                                   # exit delay: armed, but blind on purpose

        targets = self._targets(i)
        tgt = next((t for t in targets if t["id"] == self.target_id), None)
        if tgt is not None:
            self.last_seen = i.now

        # 3. States.
        if self.state == ARMED:
            self._from_armed(i, targets, acts)

        elif self.state == WARNING:
            self._keep_recording(i, acts)
            self._check_forced(i, acts)
            if i.now - self.last_seen > c.lost_s:
                self._go(COOLDOWN, i, "person_left", acts)
            elif i.now - self.since > c.warn_max_s and not self.forced:
                self._go(COOLDOWN, i, "warning_timeout", acts)
            elif (i.family_home or i.family_in_yard or i.guest_mode) and not self.forced:
                self._go(COOLDOWN, i, "family_or_guest", acts)
            else:
                self._siren(i, acts)
                if i.now - self.last_voice >= c.warn_repeat_s:
                    acts.append(("voice", "forced_entry" if self.forced else "warning"))
                    self.last_voice = i.now
                if self._human_water_allowed(i, tgt):
                    self.water_mode = "soak" if i.approve_mode == "soak" else "ground"
                    acts.append(("log", "owner_approved", {"event_id": self.event_id, "mode": self.water_mode,
                                                           "tap": round(i.approve_t, 3)}))
                    self._go(ENGAGE, i, "owner_approved:" + self.water_mode, acts)

        elif self.state == ENGAGE:
            self._keep_recording(i, acts)
            self._siren(i, acts)
            if i.now - self.last_seen > c.lost_s:
                self._go(COOLDOWN, i, "person_left", acts)
            elif self.bursts >= c.person_max_bursts:
                if i.now - self.last_burst >= c.person_burst_ms / 1000.0:   # let the last burst finish
                    self._go(COOLDOWN, i, "max_bursts", acts)
            elif self.bursts > 0 and i.now - self.last_burst >= c.person_burst_ms / 1000.0 and not (
                    i.approve_t > self.last_burst and self._human_water_allowed(i, tgt)):
                self._go(WARNING, i, "burst_done_waiting_for_owner", acts)   # one tap, one burst
            elif not self._human_water_allowed(i, tgt) and self.bursts == 0:
                self._go(WARNING, i, "human_water_condition_lost", acts)
            else:
                self.why = self._water_blockers(i, tgt)
                if not self.why:
                    self._fire(i, c.person_burst_ms, acts, tgt)

        elif self.state == ANIMAL:
            self._keep_recording(i, acts)
            if any(t["cat"] == "person" for t in targets):
                self._go(COOLDOWN, i, "person_appeared", acts)
            elif i.now - self.last_seen > c.lost_s:
                self._go(COOLDOWN, i, "animal_left", acts)
            elif self.bursts >= c.animal_max_bursts:
                if i.now - self.last_burst >= c.animal_burst_ms / 1000.0:
                    self._go(COOLDOWN, i, "max_bursts", acts)
            else:
                self.why = self._water_blockers(i, tgt)
                if not self.why:
                    if c.animal_chirp and self.bursts == 0 and self.chirp_at is None:
                        acts.append(("voice", "chirp"))
                        self.chirp_at = i.now
                    elif not c.animal_chirp or self.bursts > 0 or i.now - self.chirp_at >= c.animal_chirp_lead_s:
                        self._fire(i, c.animal_burst_ms, acts, tgt)

        elif self.state == COOLDOWN:
            if i.now - self.since >= c.cooldown_s:
                self.event_id = self.target_id = self.target_cat = None
                self._go(ARMED, i, "cooldown_done", acts)
        return acts

    # ------------------------------------------------------------------ test fire (DISARMED only)
    @property
    def test_active(self):
        return self.test_started is not None

    def test_target(self):
        """(pan, tilt) of the test spot, clamped so a test can never point up."""
        c = self.cfg
        return c.test_pan_deg, min(0.0, c.test_tilt_deg)

    def _test_blockers(self, i, key_on, estop):
        why = []
        if estop:
            why.append("estop")
        if not key_on:
            why.append("key_off")
        if i.app_armed:
            why.append("app_armed")
        if not self._fresh(i.vision, i):
            why.append("no_vision")
        elif any(t["cat"] == "person" for t in self._targets(i)):
            why.append("person_in_frame")          # stand BEHIND the turret, out of its view
        if i.irrigation_running:
            why.append("irrigation_running")
        if self.cfg.require_video and not self._video_ready(i):
            why.append("no_video")
        if not i.test_aimed:
            why.append("aiming")
        return why

    def _test(self, i, acts, key_on, estop):
        c = self.cfg
        if i.test_t > self.handled_test and self.test_started is None:
            self.handled_test = i.test_t
            if i.now - i.test_t > 2.0:
                acts.append(("log", "refused", {"what": "test_fire", "why": "request_stale"}))
                return
            self.test_started = i.now
            self.event_id = time.strftime("%Y%m%d-%H%M%S", time.localtime(i.now)) + "-test"
            acts.append(("record", self.event_id, c.record_hold_s))
            acts.append(("log", "test_requested", {"event_id": self.event_id, "target": self.test_target()}))
        if self.test_started is None:
            return
        self.why = self._test_blockers(i, key_on, estop)
        if not self.why:
            ms = max(100, min(800, int(c.test_ms)))
            acts.append(("chopper", 0))
            acts.append(("fire", ms))
            acts.append(("log", "test_fire", {"event_id": self.event_id, "ms": ms, "target": self.test_target()}))
            self._end_test(i, acts, None)
        elif i.now - self.test_started > c.test_window_s:
            self._end_test(i, acts, "+".join(self.why))

    def _end_test(self, i, acts, refused):
        if refused:
            acts.append(("log", "refused", {"what": "test_fire", "why": refused, "event_id": self.event_id}))
        self.test_started = None
        self.event_id = None
        self.why = []

    def _confirm_log(self, i, t, conf):
        """Timing record for the scorecard (Prompt 9): when the target first appeared, when each
        confirming sensor fired, and when the turret decided."""
        return ("log", "confirmations", {"event_id": self.event_id, "category": t["cat"], "target": t["id"],
                                         "first_seen": t.get("first_seen"), "decided": round(i.now, 3),
                                         "sources": {s: round(i.events[s], 3) for s in conf}})

    def _from_armed(self, i, targets, acts):
        c = self.cfg
        # People first: WARNING needs BOTH the turret's own confirmed detection AND a house-camera person event.
        for t in targets:
            if t["cat"] != "person" or not t.get("confirmed"):
                continue
            blockers = [r for r in t.get("reasons", []) if r != "human_warning_only"]
            forced = self._forced_entry(i)
            if blockers or ((i.family_home or i.guest_mode) and not forced):
                continue
            conf = self._recent(i, c.person_confirm) + forced
            if not conf:
                continue
            self._new_event(i, "person", t)
            acts.append(("record", self.event_id, c.record_hold_s))
            self.last_record = i.now
            acts.append(("strobe", True))
            self.warn_started = i.now
            acts.append(self._confirm_log(i, t, conf))
            self._go(WARNING, i, "person_confirmed:turret+" + "+".join(conf), acts)
            self._check_forced(i, acts)
            return
        # Animals: turret detection + one independent sensor (PIR or house camera).
        if not c.animal_mode:
            return
        for t in targets:
            if t["cat"] not in c.animal_categories or not t.get("confirmed") or not t.get("eligible"):
                continue
            if i.family_in_yard or i.guest_mode:
                continue
            conf = self._recent(i, c.animal_confirm)
            if not conf:
                continue
            self._new_event(i, "animal", t)
            acts.append(("record", self.event_id, c.record_hold_s))
            self.last_record = i.now
            acts.append(self._confirm_log(i, t, conf))
            self._go(ANIMAL, i, "animal_confirmed:turret+" + "+".join(conf), acts)
            return

    def _human_water_allowed(self, i, tgt):
        """Water at or near a person needs ALL of: the code lock, the config flag, a forced-entry event, a
        confirmed person, the minimum warning time, nobody from the family around, and a fresh owner tap
        on the phone for EACH burst. Never automatic."""
        c = self.cfg
        if not (HUMAN_WATER_BUILD and c.human_water) or tgt is None:
            return False
        if i.family_home or i.guest_mode or i.family_in_yard:
            return False
        if not self.forced:                         # water near people: forced-entry events only
            return False
        if not (self._recent(i, c.person_confirm) or self._forced_entry(i)):
            return False
        if self.warn_started is None or i.now - self.warn_started < c.min_warn_s:
            return False
        # The tap must come AFTER the full minimum warning and after the previous burst: one tap, one burst.
        return (i.approve_t >= self.warn_started + c.min_warn_s and i.approve_t > self.last_burst
                and i.now - i.approve_t <= 15.0)
