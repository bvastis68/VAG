"""Scorecard tests: safety audit catches every rule break; latency and false-fire maths are right."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "fire"))
import scorecard as sc  # noqa: E402
from eventlog import EventLog  # noqa: E402

T0 = 1_800_000_000.0
AIM = {"tilt": 2.0, "distance": 6.0, "stream_h": 0.45, "shoulder": None}


def animal_event(log, eid, t, bursts=((1.0, 600),), aim=AIM, category="animal"):
    log.write("confirmations", {"event_id": eid, "category": category, "first_seen": t - 0.8, "decided": t,
                                "sources": {"pir": t - 0.3}}, t)
    log.write("state", {"from": "ARMED", "to": "ANIMAL", "reason": "x", "event_id": eid}, t)
    for dt, ms in bursts:
        log.write("burst", {"event_id": eid, "ms": ms, "mode": "stream", "category": category, "aim": aim}, t + dt)
    log.write("state", {"from": "ANIMAL", "to": "COOLDOWN", "reason": "animal_left", "event_id": eid}, t + 20)


def test_clean_log_passes_with_latency(tmp_path):
    log = EventLog(tmp_path)
    animal_event(log, "e1-animal", T0, bursts=((1.0, 600), (4.6, 600), (8.2, 600)))
    animal_event(log, "e2-animal", T0 + 3600, bursts=((1.5, 600),))
    recs, chain = sc.load(tmp_path)
    rows, bursts, viol = sc.analyse(recs, review={"e1-animal": {"true_class": "raccoon"},
                                                  "e2-animal": {"true_class": "dog_own"}})
    assert viol == [] and all(ok for _, ok, _ in chain) and len(bursts) == 4
    r1, r2 = rows
    assert r1["seen_to_burst_s"] == 1.8 and r1["decided_to_burst_s"] == 1.0 and r1["pir_to_decided_s"] == 0.3
    assert r1["false_fire"] is False and r2["false_fire"] is True
    wk = list(sc.weekly(rows).values())[0]
    assert wk["false_fires"] == 1 and wk["water_at_own_dog"] == 1 and wk["bursts"] == 4


def test_audit_catches_each_violation(tmp_path):
    log = EventLog(tmp_path)
    animal_event(log, "a-animal", T0, aim=dict(AIM, tilt=7.0))                          # tilt too high
    animal_event(log, "b-animal", T0 + 100, aim=dict(AIM, stream_h=1.3, shoulder=1.2))  # above shoulder
    animal_event(log, "c-animal", T0 + 200, bursts=((1.0, 2500),))                      # too long
    animal_event(log, "d-animal", T0 + 400, bursts=((1.0, 600), (2.0, 600)))            # gap too short
    animal_event(log, "e-person", T0 + 600, category="person")                          # person, no tap
    rows, bursts, viol = sc.analyse(sc.load(tmp_path)[0], clips_dir=tmp_path)
    text = "\n".join(viol)
    for needle in ("tilt 7.0", "above shoulder", "2500 ms", "after previous burst", "no forced entry",
                   "no owner tap", "no video clip"):
        assert needle in text, needle


def test_budget_and_tamper(tmp_path):
    log = EventLog(tmp_path)
    animal_event(log, "f-animal", T0, bursts=[(1.0 + 4.0 * n, 1900) for n in range(6)])   # 11.4 s in 21 s
    viol = sc.analyse(sc.load(tmp_path)[0])[2]
    assert any("in 5 min" in v for v in viol)
    f = next(tmp_path.glob("events-*.jsonl"))
    lines = f.read_text().splitlines()
    lines[2] = lines[2].replace('"ms":1900', '"ms":900')
    f.write_text("\n".join(lines) + "\n")
    assert sc.main([str(tmp_path)]) == 2


def person_event(log, eid, t, taps=(("ground", 9.0),), bursts=((9.5, "ground"),), forced=1.0, siren=(1.0, 60.0)):
    aim = dict(AIM, shoulder=1.43, stream_h=0.0)
    log.write("confirmations", {"event_id": eid, "category": "person", "first_seen": t - 0.5, "decided": t,
                                "sources": {"house_person": t - 0.2}}, t)
    log.write("state", {"from": "ARMED", "to": "WARNING", "reason": "x", "event_id": eid}, t)
    if forced is not None:
        log.write("forced_entry", {"event_id": eid, "sources": ["door_forced"]}, t + forced)
    if siren:
        log.write("siren", {"event_id": eid, "on": True, "why": "forced_entry"}, t + siren[0])
    for mode, dt in taps:
        log.write("owner_approved", {"event_id": eid, "mode": mode, "tap": t + dt}, t + dt)
    for dt, mode in bursts:
        log.write("burst", {"event_id": eid, "ms": 1500, "mode": "stream", "category": "person",
                            "water_mode": mode, "aim": aim}, t + dt)
    if siren and siren[1] is not None:
        log.write("siren", {"event_id": eid, "on": False, "why": "max_time"}, t + siren[0] + siren[1])
    log.write("state", {"from": "WARNING", "to": "COOLDOWN", "reason": "person_left", "event_id": eid}, t + 200)


def test_owner_chosen_forced_entry_bursts_pass(tmp_path):
    log = EventLog(tmp_path)
    person_event(log, "p1-person", T0, taps=(("ground", 9.0), ("soak", 20.0)),
                 bursts=((9.5, "ground"), (20.4, "soak")))
    rows, bursts, viol = sc.analyse(sc.load(tmp_path)[0])
    assert viol == [] and len(bursts) == 2
    assert rows[0]["approvals"] == 2 and rows[0]["forced_entry"] and rows[0]["siren_s"] == 60.0


def test_person_water_rules_are_enforced(tmp_path):
    log = EventLog(tmp_path)
    person_event(log, "q1-person", T0, forced=None)                                       # no forced entry
    person_event(log, "q2-person", T0 + 1000, taps=(("ground", 9.0),),
                 bursts=((9.5, "ground"), (14.0, "ground")))                              # two bursts, one tap
    person_event(log, "q3-person", T0 + 2000, taps=(("ground", 9.0),), bursts=((9.5, "soak"),))  # mode swap
    person_event(log, "q4-person", T0 + 3000, taps=(("ground", 9.0),), bursts=((30.0, "ground"),))  # stale tap
    person_event(log, "q5-person", T0 + 4000, siren=(1.0, 400.0))                         # siren too long
    text = "\n".join(sc.analyse(sc.load(tmp_path)[0])[2])
    assert "q1-person" in text and "no forced entry" in text
    assert text.count("no owner tap") == 2                                                # q2 second burst, q4
    assert "owner chose ground but burst was soak" in text
    assert "siren on 400 s" in text
