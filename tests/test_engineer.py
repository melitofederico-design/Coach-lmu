"""The engineer (ADR-0022): what is said, when nothing may be said, and whether the prediction held."""

from __future__ import annotations

import re
from dataclasses import replace

import numpy as np
import pytest

from coach_lmu import engineer as E
from coach_lmu.coaching import engineer_it as T
from coach_lmu.coaching import setup_advice as A
from coach_lmu.config import load_defaults
from coach_lmu.core.analysis import analyze
from coach_lmu.core.engineer import CONSISTENCY, MISTAKES, Outcome, debrief, judge
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
from coach_lmu.storage.db import Database

CFG = load_defaults()


def drive(offsets=(), n=8, seed=397):
    """(corners, reference, valid laps) of a session; offsets as (corner, brake earlier, km/h) on laps 2..n."""
    off = tuple((lap, *o) for lap in range(2, n + 1) for o in offsets)
    ka = analyze(SyntheticSource(SyntheticScenario(laps=("out",) + ("flying",) * n + ("in",), corner_offsets=off, seed=seed)).events, CFG).keys[0]
    return ka, [lap.trace for lap in ka.valid_laps]


@pytest.fixture(scope="module")
def slow():
    return drive([(2, 15.0, 0.0), (4, 0.0, -8.0)])


@pytest.fixture(scope="module")
def better():
    return drive([(4, 0.0, -8.0)], seed=5)


def with_meta(laps, **meta):
    return [replace(t, meta={**t.meta, **meta}) for t in laps]


def on(grip=3, temp=36.0, wet=0.0, rain=0.0):
    return {"grip": grip, "temp": temp, "air": 20.0, "wet": wet, "rain": rain}


def late(lap, d0, seconds):
    """The same lap with ``seconds`` lost at ``d0``."""
    t = lap.t + np.where(lap.d >= d0, seconds, 0.0)
    return replace(lap, t=t, lap_time=lap.lap_time + seconds)


# -- the debrief -------------------------------------------------------------------


def test_topics_are_ordered_by_time_and_have_five_lines(slow):
    ka, laps = slow
    d = debrief(laps, ka.reference, ka.corners, CFG)
    assert d.enough and [(t.corner, t.kind) for t in d.topics] == [(4, "over_slow"), (2, "early_brake")]
    assert d.topics[0].loss_s >= d.topics[1].loss_s
    for t in d.topics:
        title, lines = T.topic_text(t)
        assert len(lines) == len(T.LINES) == 5 and all(lines) and title.startswith(t.name)
        assert re.search(r"0,\d\d s a giro.*giri su \d", lines[1])
    brake = T.topic_text(d.topics[1])[1]
    assert "Frena 5 m più tardi" in brake[2] and d.topics[1].step <= 5.0
    assert "Il beep suona più avanti" in brake[3]                       # the beep is at the reference, not at the step
    assert "Curva 4" in T.verdict_text(d)


def test_the_verdict_is_two_sentences(slow):
    ka, laps = slow
    for group in (laps, laps[:3]):
        text = T.verdict_text(debrief(group, ka.reference, ka.corners, CFG))
        assert len(re.findall(r"[.!?](?:\s|$)", text)) <= 2


def test_few_laps_no_advice(slow):
    ka, laps = slow
    d = debrief(laps[:4], ka.reference, ka.corners, CFG)
    assert not d.enough and not d.topics and "Non ho abbastanza giri" in T.verdict_text(d)


def test_laps_on_a_different_track_do_not_count(slow):
    ka, laps = slow
    mixed = with_meta(laps[:4], track=on(grip=4)) + with_meta(laps[4:], track=on(grip=1))
    assert not debrief(mixed, ka.reference, ka.corners, CFG).enough


def test_near_the_best_nothing_to_change():
    ka, laps = drive()
    d = debrief(laps, ka.reference, ka.corners, CFG)
    assert not d.topics and "cambiare niente" in T.verdict_text(d)
    assert "vicino al tuo meglio" in T.verdict_text(replace(d, unclear=[]))


def test_one_ruined_lap_is_named_and_not_counted(slow):
    ka, laps = slow
    c = next(c for c in ka.corners if c.number == 4)
    i = next(i for i, t in enumerate(laps) if t is not ka.reference)
    ruined = [late(t, c.apex_d, 6.0) if j == i else t for j, t in enumerate(laps)]
    a, b = (debrief(x, ka.reference, ka.corners, CFG) for x in (laps, ruined))
    assert len(b.bad_laps) == 1 and b.bad_laps[0].lost_s > 5 and "persi in" in T.bad_laps_text(b)
    ta, tb = (next(t for t in d.topics if t.corner == 4) for d in (a, b))
    assert tb.mistakes == 1 and tb.loss_s == pytest.approx(ta.loss_s, abs=0.08)


def test_an_unsteady_braking_point_comes_before_speed():
    off = tuple((lap, 5, m, 0.0) for lap, m in zip(range(2, 9), (30.0, -2.0, 28.0, 0.0, 30.0, 2.0, 26.0)))
    ka = analyze(SyntheticSource(SyntheticScenario(laps=("out",) + ("flying",) * 8 + ("in",), corner_offsets=off)).events, CFG).keys[0]
    laps = [lap.trace for lap in ka.valid_laps]
    t = next(t for t in debrief(laps, ka.reference, ka.corners, CFG).topics if t.corner == 5)
    assert t.kind == CONSISTENCY and t.current > 8 >= t.target
    assert "sempre sul beep" in T.topic_text(t)[1][2] and "più tardi" not in T.topic_text(t)[1][2]


def test_a_refuted_idea_is_not_proposed_again(slow):
    ka, laps = slow
    d = debrief(laps, ka.reference, ka.corners, CFG, {(4, "over_slow")})
    assert [t.corner for t in d.topics] == [2]


def test_reliability_always_has_a_reason(slow):
    ka, laps = slow
    for t in debrief(laps, ka.reference, ka.corners, CFG).topics:
        assert t.reliability == "medium" and "solo 7 giri" in T.reliability_text(t)


def test_what_is_promised_is_what_is_measured(slow):
    ka, laps = slow
    t = replace(debrief(laps, ka.reference, ka.corners, CFG).topics[0], next_name="Curva 5", next_s=0.1, next_dv_kmh=4.0)
    for kind in ("early_brake", "early_lift", "soft_brake", "over_slow", "too_fast_in", "late_throttle", "slow_throttle"):
        lines = T.topic_text(replace(t, kind=kind, gap=t.step))[1]
        assert "il tempo fino a Curva 5 deve calare" in lines[4] and " 0 m" not in lines[2]


def test_time_paid_after_a_faster_corner_is_a_trade_not_slipstream():
    from coach_lmu.core.engineer import Unclear
    ka, laps = drive()
    d = replace(debrief(laps, ka.reference, ka.corners, CFG), unclear=[Unclear("Curva 4", 0.13, "trade", 0.10, "Curva 3")])
    assert "prezzo di Curva 3, dove guadagni 0,10 s" in T.unclear_text(d) and "scia" not in T.unclear_text(d)


def test_the_first_corner_pays_for_the_last_one():
    ka, laps = drive([(6, 0.0, -8.0)])
    ref = ka.reference
    first = ka.corners[0]
    slower = [t if t is ref else replace(t, speed=np.where(t.d < first.apex_d - 120, t.speed * 0.96, t.speed),
                                         t=t.t + np.interp(t.d, [0, first.apex_d - 120], [0, 0.15])) for t in laps]
    d = debrief(slower, ref, ka.corners, CFG)
    assert any(t.corner == 6 for t in d.topics)
    u = next(u for u in d.unclear if u.name == "Curva 1")
    assert u.reason == "chain" and "correggi quella" in T.unclear_text(d) and u.before_name == "Curva 6"


def test_the_reference_comes_from_a_similar_track(slow):
    ka, laps = slow
    fast = [replace(t, lap_time=t.lap_time - 3) for t in with_meta(laps, track=on(wet=0.0))]
    ref, rival = E._reference([(1, "", fast), (2, "", with_meta(laps, track=on(wet=0.3)))], [], CFG)
    assert not rival and ref.meta["track"]["wet"] == 0.3


# -- was it right? -------------------------------------------------------------------


def outcome(ka, before, after, corner=2, kind="early_brake", metric="brake_point", direction=1, step=5.0):
    return judge(kind, metric, direction, step, corner, False, before, after, ka.corners, CFG)


def test_done_and_faster_is_confirmed(slow, better):
    o = outcome(slow[0], slow[1], better[1])
    assert o.kind == "confirmed" and o.change_s < 0 and o.after > o.before


def test_done_and_slower_is_refuted_and_admitted(slow, better):
    ka, laps = slow
    c = next(c for c in ka.corners if c.number == 2)
    o = outcome(ka, laps, [late(t, c.apex_d + 5, 0.6) for t in better[1]])
    assert o.kind == "refuted" and T.decision_text({}, o).startswith("Mi ero sbagliato")


def test_not_done_few_laps_track_and_fuel_do_not_close_a_trial(slow, better):
    ka, laps = slow
    assert outcome(ka, laps, laps).kind == "not_done"
    assert outcome(ka, laps, better[1][:4]).kind == "waiting"
    wet = outcome(ka, with_meta(laps, track=on()), with_meta(better[1], track=on(wet=0.3)))
    assert wet.kind == "track"
    fuel = outcome(ka, with_meta(laps, fuel=0.9), with_meta(better[1], fuel=0.2))
    assert fuel.kind == "fuel"
    row = {"kind": "early_brake", "metric": "brake_point", "phase": ""}
    for o in (wet, fuel):
        assert not o.closed and "non vale" in T.outcome_text(row, o, CFG["setup"])


def test_consistency_is_judged_on_the_spread_only(slow, better):
    off = tuple((lap, 5, m, 0.0) for lap, m in zip(range(1, 9), (30.0, -2.0, 28.0, 0.0, 30.0, 2.0, 26.0, 0.0)))
    ka = analyze(SyntheticSource(SyntheticScenario(laps=("out",) + ("flying",) * 8 + ("in",), corner_offsets=off)).events, CFG).keys[0]
    o = outcome(slow[0], [lap.trace for lap in ka.valid_laps], better[1], 5, CONSISTENCY, "brake_spread", -1, 5.0)
    assert o.kind == "confirmed" and o.before > 8 >= o.after and o.change_s is None


def test_every_outcome_has_a_text():
    for kind, metric in (("early_brake", "brake_point"), ("over_slow", "vmin_kmh"), (CONSISTENCY, "brake_spread"),
                         (MISTAKES, "brake_point"), ("soft_brake", "brake_peak"), ("setup", "X")):
        row = {"kind": kind, "metric": metric, "phase": "mid"}
        for k in ("waiting", "not_done", "partly", "confirmed", "refuted", "unclear", "fuel", "no_setup", "mixed"):
            for v in ((None, None, None), (0.5, 0.3, -0.2)):
                assert T.outcome_text(row, Outcome(k, *v, noise_s=0.1, laps=6), CFG["setup"]).strip()


# -- settings: only those with a source ------------------------------------------------


def test_only_settings_with_a_source_are_proposed():
    fields = {m[0] for m in A.CONFIRMED}
    assert A.ARB_F in fields and A.BIAS in fields
    assert not {A.PRELOAD, A.TOE_R, A.WING} & fields


# -- the whole path: debrief, trial, next session, diary ----------------------------------


def _store(db, path, ka, laps):
    class Info:
        source, track_name, track_length = "synthetic", ka.key.track, 4000.0
        vehicle_name = vehicle_class = "x"
        session, front_compound, game_version = 1, "", 0

    class Summary:
        sessions, laps, telemetry_hz = [Info], [], 100.0
    sid = db.add_session(path, Summary)
    db.save_traces(sid, ka.key.as_id(), laps)
    return sid


def test_a_trial_from_proposal_to_diary(tmp_path, slow, better):
    db = Database(":memory:")
    ka, laps = slow
    key = ka.key.as_id()
    _store(db, tmp_path / "a", ka, laps)
    v = E.load(db, CFG)
    topic = next(t for t in v.report.topics if t.corner == 2)
    E.start(db, v, topic)
    E.start(db, v, v.report.topics[0])                       # one trial at a time
    assert len(db.trials(key)) == 1
    v = E.load(db, CFG)
    assert v.trial["corner"] == 2 and v.outcome.kind == "waiting" and v.just_closed is None
    sid = _store(db, tmp_path / "b", ka, better[1])
    v = E.load(db, CFG)
    assert v.trial is None and v.just_closed["status"] == "confirmed" and v.just_closed["closed_session"] == sid
    row = v.diary[0]
    assert row["reason"] and row["prediction"] and "Tempo in quel tratto" in row["result"] and row["decision"].startswith("Confermato")
    assert E.load(db, CFG).just_closed is None               # said once, then it is in the diary
    db.close()


def test_an_empty_history():
    db = Database(":memory:")
    assert E.load(db, CFG).report is None
    db.close()


def test_setup_trials_need_exactly_that_change(slow):
    ka, laps = slow
    from coach_lmu.core.carsetup import parse
    from test_setup import svm
    row = {"session_id": 1, "metric": A.BIAS, "phase": "mid"}
    sessions = [(1, "2026-12-30 10:00:00", laps), (2, "2026-12-30 10:30:00", laps)]
    base, one, same, two = (parse(svm(**k)) for k in ({}, {"bias": 23}, {}, {"bias": 23, "spring": 8}))
    get = lambda later: E._judge_setup(row, sessions, {1: base, 2: later}, ka.corners, CFG, laps).kind
    assert get(same) == "not_done" and get(two) == "mixed" and get(one) in ("unclear", "confirmed")
    assert E._judge_setup(row, sessions, {1: base}, ka.corners, CFG, laps).kind == "no_setup"
    assert E._judge_setup(row, sessions[:1], {1: base}, ka.corners, CFG, laps).kind == "waiting"
