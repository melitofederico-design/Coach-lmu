"""The radio (ADR-0023): when it speaks, when it must be silent, and that every sentence ends before the braking."""

from __future__ import annotations

from dataclasses import replace

import pytest

from coach_lmu.coaching import engineer_it as T
from coach_lmu.coaching.live_coach import LiveCoach
from coach_lmu.coaching.radio import Radio, TrialStatus, attempt
from coach_lmu.config import load_defaults
from coach_lmu.core.analysis import analyze
from coach_lmu.core.engineer import CONSISTENCY, MISTAKES
from coach_lmu.core.live import CornerResult, HudState, LiveReference, LiveTracker
from coach_lmu.live_pipeline import LiveSession
from coach_lmu.sources.base import RaceCar, RaceFrame, ScoringSample, SessionInfo, TelemetrySample
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
from coach_lmu.storage.db import Database

CFG = load_defaults()
HUD, MCFG = CFG["hud"], CFG["metrics"]
KINDS = ("early_brake", "early_lift", "soft_brake", "over_slow", "too_fast_in", "late_throttle", "slow_throttle",
         CONSISTENCY, MISTAKES)


@pytest.fixture(scope="module")
def ka():
    return analyze(SyntheticSource(SyntheticScenario()).events, CFG).keys[0]


@pytest.fixture(scope="module")
def reference(ka):
    return LiveReference.build(ka.key.as_id(), ka.reference, ka.corners, [s.ref for s in ka.corner_summaries],
                               MCFG["exit_speed_distance_m"])


def trial(ref, corner=2, kind="early_brake", metric="brake_point", direction=1, step=5.0, gap=15.0, id=1):
    c = next(c for c in ref.corners if c.number == corner)
    return {"id": id, "corner": corner, "kind": kind, "metric": metric, "direction": direction, "step": step,
            "current": (c.brake_point or 0) - gap, "key_id": ref.key_id, "session_id": 1}


def radio(ref, laps=0, **kw):
    r = Radio(CFG)
    r.set_status(TrialStatus(trial(ref, **kw), laps), ref)
    LiveCoach(CFG["coaching"], HUD, radio=r).set_reference(ref, [])
    r.on_state(state(ref, 1), [])                            # the lap out of the pits
    return r


STRAIGHT = 3600.0                    # the main one, before the line: the last long one before corners 1 to 3


def state(ref, lap=2, d=STRAIGHT, **kw):
    base = dict(host_ns=0, game_t=100.0 * lap, lap=lap, d=d, speed_kmh=180.0, delta=0.0, next_corner="Curva 1",
                to_brake_m=500.0, countdown=None, target_vmin_kmh=90.0, target_gear=3, flash=None, has_reference=True)
    return HudState(**{**base, **kw})


def passed(ref, r, lap, brake_diff, lost=0.0, wide=False, corner=2):
    """Drive the corner of the trial once."""
    c = next(c for c in ref.corners if c.number == corner)
    r.on_state(state(ref, lap, d=c.seg_start + 1), [])
    res = CornerResult(c.number, c.name, lap, c.brake_point + brake_diff, 0.9, c.vmin_kmh, c.apex, brake_diff, 0.0, "green", "")
    r.on_state(state(ref, lap, d=c.exit_d, delta=lost, invalid=wide), [res])


def texts(r, s):
    return [t for t, _ in r.candidates(s)]


# -- the words -----------------------------------------------------------------------


def test_every_sentence_is_shorter_than_twelve_words(reference):
    long_name = "Curva del Grande Rettilineo Nuovo Interno"
    said = [T.RADIO_TRACK, T.RADIO_LOST, T.radio_good(long_name)]
    said += [T.radio_reminder({"kind": k}, long_name) for k in KINDS]
    said += [T.radio_back({"metric": m}) for m in ("brake_point", "throttle_on", "vmin_kmh")]
    said += [T.radio_progress(n, m) for n in range(1, 13) for m in (1, 2, 4)] + [T.radio_end(n) for n in (5, 12)]
    for text in said:
        assert len(text.replace(",", " ").split()) < 12, text


# -- only when it is needed --------------------------------------------------------------


def test_reminder_comes_back_only_if_it_was_not_done(reference):
    r = radio(reference)
    s = state(reference, 2)
    assert texts(r, s) == ["Curva 2, frena un po' più tardi."]
    r.said(*r.candidates(s)[0], s)
    assert texts(r, s) == []                                 # once per lap
    passed(reference, r, 2, -15.0)                           # nothing changed
    assert texts(r, state(reference, 3)) == []               # not every lap
    assert texts(r, state(reference, 4)) == ["Curva 2, frena un po' più tardi."]
    r.said(*r.candidates(state(reference, 4))[0], state(reference, 4))
    passed(reference, r, 4, -10.0)                           # done
    assert texts(r, state(reference, 4)) == ["Bene Curva 2. Ancora così."]
    r.said(*r.candidates(state(reference, 4))[0], state(reference, 4))
    for lap in (5, 6, 7):                                    # it goes on well: silence
        passed(reference, r, lap, -10.0)
        assert texts(r, state(reference, lap)) == []


def test_reminder_on_the_last_straight_long_enough(reference):
    """Straights of the synthetic track: 0.3 s, 2.9 s, 16 s, 0.6 s and the main one."""
    for corner, d in ((2, STRAIGHT), (3, STRAIGHT), (4, STRAIGHT), (5, 1800.0), (6, 1800.0)):
        r = radio(reference, corner=corner)
        for x in (570.0, 1150.0, 1800.0, 3200.0, STRAIGHT):
            assert bool(texts(r, state(reference, d=x))) is (x == d), (corner, x)


def test_a_track_without_long_straights_uses_the_longest(reference):
    r = radio(reference, corner=5)
    r.windows = [(560.0, 577.0), (3184.0, 3219.0)]
    assert r._straight("Curva 5, frena un po' più tardi.", 2983.0) == (3184.0, 3219.0)


def test_two_bad_attempts_send_back_to_the_old_way(reference):
    for how in ({"lost": 0.8}, {"wide": True}):
        r = radio(reference)
        passed(reference, r, 2, -10.0, **how)
        assert "Troppo tardi" not in " ".join(texts(r, state(reference, 2)))
        passed(reference, r, 3, -10.0, **how)
        assert texts(r, state(reference, 3)) == ["Troppo tardi. Torna alla frenata di prima."]
        r.said("Troppo tardi. Torna alla frenata di prima.", "status", state(reference, 3))
        assert texts(r, state(reference, 5)) == []           # and no longer asks for it


def test_errors_without_the_change_or_on_the_first_lap_do_not_count(reference):
    r = radio(reference)
    passed(reference, r, 1, -10.0, lost=5.0)
    passed(reference, r, 2, -10.0, lost=0.8)
    assert r.bad == 1 and not r.stopped
    r = radio(reference)
    for lap in (2, 3, 4):
        passed(reference, r, lap, -15.0, lost=3.0)           # braked where it was usual, then went off
    assert not r.stopped and texts(r, state(reference, 5)) == ["Curva 2, frena un po' più tardi."]


def test_a_good_attempt_between_two_bad_ones_does_not_stop_the_trial(reference):
    r = radio(reference)
    for lap, lost in ((2, 0.8), (3, 0.0), (4, 0.8)):
        passed(reference, r, lap, -10.0, lost=lost)
    assert not r.stopped


def test_counting_the_good_laps(reference):
    r = radio(reference)
    st = r.status
    said = []
    for lap, laps in enumerate((1, 2, 3, 4, 5, 6), start=1):
        r.set_status(replace(st, laps=laps, lap=lap), reference)
        said.append([t for t, _ in r.queue])
        r.queue = []
    assert said == [[], [], ["Tre giri buoni. Ne servono altri due."], [], ["Cinque giri buoni. Prova finita, puoi rientrare."], []]
    assert texts(r, state(reference, 8)) == []               # finished: no more reminders


def test_a_lost_lap_is_said_once_and_forgotten_if_late(reference):
    r = radio(reference)
    st = replace(r.status, lap=3, lost=True)
    r.set_status(st, reference)
    r.set_status(st, reference)                              # the same lap analysed again
    assert [t for t, _ in r.queue] == [T.RADIO_LOST]
    r.on_state(state(reference, 6), [])
    assert not r.queue


def test_track_changed_suspends_and_resumes(reference):
    r = radio(reference)
    st = r.status
    r.set_status(replace(st, lap=3, track_changed=True), reference)
    assert texts(r, state(reference, 4)) == [T.RADIO_TRACK]
    r.said(T.RADIO_TRACK, "status", state(reference, 4))
    r.set_status(replace(st, lap=4, track_changed=True), reference)
    assert texts(r, state(reference, 5)) == []
    r.set_status(replace(st, lap=5), reference)
    assert texts(r, state(reference, 6)) == ["Curva 2, frena un po' più tardi."]


def test_rain_on_another_reference_suspends_too(reference):
    r = radio(reference)
    r.set_status(None, replace(reference, key_id="wet"))
    assert not r.active and texts(r, state(reference, 4)) == [T.RADIO_TRACK]
    r = Radio(CFG)
    r.set_status(None, reference)                            # no trial at all: nothing to say
    assert texts(r, state(reference)) == []


def test_silent_with_a_car_close_by_and_when_slow(reference):
    r = radio(reference)

    def frame(ahead, left, pits=False):
        car = lambda i, player, a, b, p: RaceCar(i, player, "GT3", i, 1, 0.0, 50.0, 0.0, 0.0, p, 0.0, 0, a, b)
        return RaceFrame(1.0, None, None, 10, 5, 4000.0, 50.0, 100.0, 0.0, (car(1, True, 0.0, 0.0, False), car(2, False, ahead, left, pits)))
    for ahead, left, pits, quiet in ((12.0, 0.0, False, True), (-20.0, 3.0, False, True), (80.0, 0.0, False, False), (10.0, 0.0, True, False)):
        r.on_race(frame(ahead, left, pits))
        assert (texts(r, state(reference)) == []) is quiet
    r.near = False
    assert texts(r, state(reference, speed_kmh=30.0)) == []


def test_attempts_are_judged_like_in_the_diary(reference):
    c = next(c for c in reference.corners if c.number == 2)
    res = lambda diff, v=90.0: CornerResult(2, c.name, 1, c.brake_point + diff, 0.9, v, 500.0, diff, 0.0, "green", "")
    t = trial(reference)                                     # 15 m early, 5 m to gain: half of the step counts
    assert attempt(t, res(-12.0), 8.0, 0.5) and not attempt(t, res(-14.0), 8.0, 0.5)
    slower = {**t, "metric": "vmin_kmh", "current": 90.0, "direction": -1, "step": 3.0, "kind": "too_fast_in"}
    assert attempt(slower, res(0, 88.0), 8.0, 0.5) and not attempt(slower, res(0, 90.0), 8.0, 0.5)
    steady = {**t, "kind": CONSISTENCY, "metric": "brake_spread"}
    assert attempt(steady, res(-6.0), 8.0, 0.5) and not attempt(steady, res(-12.0), 8.0, 0.5)
    assert attempt({**t, "metric": "full_throttle"}, res(0), 8.0, 0.5) is None


# -- timing, driving a whole session ----------------------------------------------------------


@pytest.mark.parametrize("corner", [1, 2, 3, 4, 5, 6])
def test_every_sentence_ends_before_the_next_braking(reference, corner):
    src = SyntheticSource(SyntheticScenario(seed=5, laps=("out",) + ("flying",) * 6))
    r = radio(reference, corner=corner)
    co = LiveCoach(CFG["coaching"], HUD, radio=r)
    co.set_reference(reference, [])
    tr = LiveTracker(HUD, MCFG, reference)
    lap, start, spoken = -1, None, []
    quiet = [(c.target_d - 1.0, c.apex) for c in reference.corners]
    for ev in src.events:
        if isinstance(ev, SessionInfo):
            tr.on_session(ev)
        elif isinstance(ev, ScoringSample):
            tr.on_scoring(ev)
        elif isinstance(ev, TelemetrySample):
            st, evs = tr.on_sample(ev)
            if st.lap != lap:                                # what the analysis would report after each lap
                lap = st.lap
                r.set_status(replace(r.status, laps=max(0, lap - 2), lap=lap - 1, lost=lap == 4), reference)
            for say in co.update(st, evs):
                assert say.reason == "radio" and st.brake <= 0.05 and st.game_t >= (start or 0.0)
                start = st.game_t + len(say.text) / HUD["voice_chars_per_s"]
                spoken.append(say.text)
            if start is not None and st.game_t < start:      # while it is spoken
                assert st.brake <= 0.05, (spoken[-1], st.d)
                assert not any(a <= st.d <= b for a, b in quiet), (spoken[-1], st.d)
    assert any(t.startswith(f"Curva {corner}, ") for t in spoken) and T.RADIO_LOST in spoken


def test_live_session_with_a_trial_in_the_diary(tmp_path, ka):
    """From the database to the voice: the advice is silent, the trial is not."""
    path = tmp_path / "coach.db"
    db = Database(path)

    class Info:
        source, track_name, track_length = "synthetic", ka.key.track, 4000.0
        vehicle_name = vehicle_class = "x"
        session, front_compound, game_version = 1, "", 0

    class Summary:
        sessions, laps, telemetry_hz = [Info], [], 100.0
    sid = db.add_session(tmp_path / "a", Summary)
    key = ka.key.as_id()
    db.save_traces(sid, key, [lap.trace for lap in ka.valid_laps])
    c = next(s.ref for s in ka.corner_summaries if s.corner.number == 2)
    db.add_trial(key, sid, corner=2, name="Curva 2", kind="early_brake", metric="brake_point", direction=1, step=5.0,
                 current=c.brake_point - 25, chained=False, phase="", title="t", reason="r", action="a", prediction="p")
    db.close()
    ups = []
    off = tuple((lap, 2, 25.0, 0.0) for lap in (1, 2))
    sess = LiveSession(SyntheticSource(SyntheticScenario(seed=5, laps=("out",) + ("flying",) * 5, corner_offsets=off), speed=40.0),
                       CFG, ups.append, None, path, cues=True)
    sess.start()
    sess.acq.join(60)
    sess.join(10)
    assert sess.worker.error is None and sess.analysis.error is None
    says = [s for u in ups for s in u.says]
    assert says and {s.reason for s in says} == {"radio"}
    assert "Curva 2, frena un po' più tardi." in [s.text for s in says]
