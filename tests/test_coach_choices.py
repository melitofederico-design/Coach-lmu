"""The coach the driver chooses: themes, how much it says, the comment after a corner, the proofs (ADR-0040)."""

import os
from dataclasses import replace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from test_live import CFG, HUD, MCFG, _drive, _state, other_session, reference  # noqa: F401

from coach_lmu.coaching import messages_it as M
from coach_lmu.coaching.kinds import AdviceKind as K
from coach_lmu.coaching.live_coach import LiveAdvice, LiveCoach, focus_history
from coach_lmu.coaching.live_rules import can_deliver
from coach_lmu.core.causes import Cause, CauseKind
from coach_lmu.core.lapbook import LapRow
from coach_lmu.core.live import CornerResult, LiveTracker

WARM = tuple(LapRow(9 - i, 86.0, True, False) for i in range(5))


def _result(c, **kw):
    base = dict(corner=c.number, name=c.name, lap=9, brake_point=c.brake_point, brake_peak=0.8, vmin_kmh=c.vmin_kmh,
                throttle_on=c.apex + 30.0, brake_diff_m=0.0, vmin_diff_kmh=0.0, color="yellow", text="")
    return CornerResult(**{**base, **kw})


def _coach(reference, c, kind, target, **kw):  # noqa: F811
    co = LiveCoach(CFG["coaching"], HUD, **{"after": True, "warm_laps": 4, **kw})
    co.set_reference(reference, [LiveAdvice(c.number, c.name, kind, f"{c.name}: x", target, 1.0)])
    return co


def _after(co, result, **state):
    co.pending.clear()
    co.commented.clear()
    co.windows = []                                          # nothing is said now: what is waiting is what we look at
    co.update(_state(**{"laps": WARM, "lap": 9, **state}), [result])
    return [(p.reason, p.text) for p in co.pending]


def test_after_a_corner_it_says_only_what_is_missing_on_the_thing_worked_on(reference):  # noqa: F811
    c = next(c for c in reference.corners if c.brake_point is not None)
    co = _coach(reference, c, K.BRAKE_LATER, c.brake_point + 5.0)
    assert _after(co, _result(c, vmin_diff_kmh=-6.0)) == [("after", f"{c.name}: ancora 5 metri presto.")]
    co.told.add((c.number, K.BRAKE_LATER))                   # heard
    assert _after(co, _result(c, brake_point=c.brake_point + 4.5)) == [("praise", f"{c.name}: bravo, così.")]
    other = next(x for x in reference.corners if x.number != c.number)
    assert _after(co, _result(other)) == []                  # not a corner being worked on
    co.after = False
    assert _after(co, _result(c)) == []


def test_praise_only_when_something_asked_starts_to_work(reference):  # noqa: F811
    c = next(c for c in reference.corners if c.brake_point is not None)
    good, bad = _result(c, brake_point=c.brake_point + 5.0), _result(c)
    co = _coach(reference, c, K.BRAKE_LATER, c.brake_point + 5.0)
    assert _after(co, good) == []                            # never asked for
    assert _after(co, bad)[0][0] == "after"
    assert _after(co, good) == []                            # prepared, but there was no straight to say it
    _after(co, bad)
    co.windows = [(0.0, reference.length)]
    assert [s.reason for s in co.update(_state(lap=9, laps=WARM, next_corner=None), [])] == ["after"]
    assert _after(co, good) == [("praise", f"{c.name}: bravo, così.")]
    assert _after(co, good) == []                            # the second lap in a row says nothing new


def test_the_same_corner_is_not_commented_every_lap(reference):  # noqa: F811
    c = next(c for c in reference.corners if c.brake_point is not None)
    co = _coach(reference, c, K.BRAKE_LATER, c.brake_point + 5.0)
    heard = []
    for lap in range(9, 15):
        co.windows = [(0.0, reference.length)]
        heard += [lap for s in co.update(_state(laps=WARM, lap=lap, game_t=lap * 90.0, next_corner=None), [_result(c)])
                  if s.reason == "after"]
    assert heard == [9, 11, 13]


def test_no_comment_after_a_mistake_a_wide_moment_or_on_cold_tyres(reference):  # noqa: F811
    c = next(c for c in reference.corners if c.brake_point is not None)
    co = _coach(reference, c, K.BRAKE_LATER, c.brake_point + 5.0)
    assert _after(co, _result(c, brake_diff_m=-30.0)) == [] and _after(co, _result(c, vmin_diff_kmh=-20.0)) == []
    assert _after(co, _result(c), invalid=True) == []
    out = LapRow(6, 130.0, True, True)
    assert _after(co, _result(c), laps=WARM[:3] + (out,)) == [] and _after(co, _result(c), laps=()) == []
    assert _after(co, _result(c), laps=WARM[:4] + (out,)) != []


def test_every_comment_is_short_and_names_its_corner():
    say = lambda kind, target, **kw: M.after_corner(kind, "Curva 11", target, **{**dict(
        brake_point=300.0, brake_diff_m=-6.2, brake_peak=0.82, vmin_kmh=88.0, throttle_on=420.0), **kw})
    got = [say(K.BRAKE_LATER, 304.0), say(K.BRAKE_EARLIER, 295.0), say(K.BRAKE_CONSISTENCY, None), say(K.BRAKE_PRESSURE, 0.95),
           say(K.VMIN, 92.0), say(K.THROTTLE_ON, 414.0)]
    assert got == ["Curva 11: ancora 4 metri presto.", "Curva 11: ancora 5 metri tardi.", "Curva 11: staccata 6 metri prima.",
                   "Curva 11: freno al 82, cerca 95.", "Curva 11: mancano 4 all'apice.", "Curva 11: gas ancora 6 metri tardi."]
    assert max(map(len, got)) <= 40
    assert say(K.BRAKE_LATER, 301.5) is None                 # too little to talk about
    assert say(K.FULL_THROTTLE, 400.0) is None and say(K.VMIN, None) is None and say(K.THROTTLE_ON, 420.2) is None


def test_comments_come_only_on_the_straights(reference, other_session):  # noqa: F811
    advice = [LiveAdvice(c.number, c.name, K.VMIN, f"{c.name}: x", c.vmin_kmh + 6.0, 1.0) for c in reference.corners[:3]]
    co = LiveCoach(CFG["coaching"], HUD, after=True)
    co.set_reference(reference, advice)
    said = []
    for _, s, st, evs in _drive(LiveTracker(HUD, MCFG, reference), other_session):
        for say in co.update(st, evs):
            if say.reason == "after":
                assert can_deliver(st.d, len(say.text) / HUD["voice_chars_per_s"] * st.speed_kmh / 3.6, co.windows, reference.length)
                said.append((s.lap_number, say.corner))
    assert said and len(said) == len(set(said))              # at most once per corner and lap


def test_words_only_needs_no_full_advice(reference):  # noqa: F811
    c = next(c for c in reference.corners[1:] if c.brake_point is not None)
    v = 40.0
    near = c.brake_point - v * (HUD["reaction_time_s"] + 1.6)
    co = _coach(reference, c, K.BRAKE_LATER, c.brake_point + 5.0, cues=True, sentences=False)
    says = co.update(_state(lap=5, d=near, speed_kmh=v * 3.6, next_corner=c.name), [])
    assert [(s.reason, s.text) for s in says] == [("cue", "più tardi")]
    co = _coach(reference, c, K.BRAKE_LATER, c.brake_point + 5.0, cues=True, sentences=False)
    co.windows = [(0.0, reference.length)]
    assert co.update(_state(lap=5, d=0.0, next_corner=c.name), []) == []


def test_more_than_one_theme():
    h = [{"corner": 1, "kind": "vmin"}, {"corner": 2, "kind": "brake_later"}, {"corner": 3, "kind": "throttle_on"}]
    assert [a["corner"] for a in focus_history(h, "braking,exit")[0]] == [2, 3]
    assert focus_history(h, "gone") == (h, True)
    assert M.focus_text("braking,exit") == "Frenata, Uscita e gas"


def test_the_proof_of_a_cause():
    c = Cause(CauseKind.LATE_THROTTLE, 0.2, 8.0, "m", 0.0, 9, 1, 0.0, (("previous", 0.02), ("entry", -0.05), ("exit", 0.2)), 7, 8)
    assert M.cause_proof(c) == ("Succede in 7 giri su 8. In media: 0,02 s dalla curva prima; 0,05 s in ingresso guadagnati; "
                                "0,20 s in uscita.")
    assert M.cause_proof(Cause(CauseKind.MISTAKES, 0.3)) == ""


def test_real_causes_carry_their_proof():
    from coach_lmu.core.analysis import analyze
    from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
    for seed in (397, 5):
        for ka in analyze(SyntheticSource(SyntheticScenario(seed=seed)).events, CFG).keys:
            for s in ka.corner_summaries:
                c = s.cause
                if c is not None and c.kind is not CauseKind.MISTAKES:
                    assert 0 < c.seen <= c.clean <= c.laps and dict(c.shares)[c.origin] == pytest.approx(c.loss_s)


def test_choices_are_saved_and_reach_the_coach(tmp_path):
    from types import SimpleNamespace as N
    from PySide6.QtWidgets import QApplication
    from coach_lmu.ui.audio import NullAudio
    from coach_lmu.ui.live_app import LiveController
    from coach_lmu.ui.overlay import OverlaySettings
    from coach_lmu.ui.track_page import Controls
    from coach_lmu.ui.widgets import ManyChoice
    _app = QApplication.instance() or QApplication([])
    s, w = OverlaySettings(), N(coach=N(), race_coach=N(), tracker=LiveTracker(dict(HUD), MCFG))
    page = Controls(s)
    page.switches["voice_sentences"].click()
    page.switches["voice_after"].click()
    page.corners.buttons["1"].click()
    s.save(tmp_path / "o.json")
    back = OverlaySettings.load(tmp_path / "o.json", OverlaySettings())
    assert (back.voice, back.voice_cues, back.voice_sentences, back.voice_after, back.voice_corners) == (True, True, False, False, 1)
    again = Controls(back)
    assert {k for k, b in again.switches.items() if b.isChecked()} == {"voice", "voice_cues", "beep_brake"}
    again.switches["voice"].click()
    assert not back.voice and not again.switches["voice_cues"].isEnabled() and again.switches["beep_brake"].isEnabled()
    again.switches["voice"].click()
    LiveController(N(worker=w), None, None, NullAudio(), back, None)
    assert (w.coach.cues, w.coach.after, w.coach.sentences) == (True, False, False)
    got = []
    many = ManyChoice([("auto", "A"), ("x", "X"), ("y", "Y")], "auto", got.append)
    for k in ("x", "y", "x", "y", "x", "auto"):
        many.buttons[k].click()
    assert got == ["x", "x,y", "y", "auto", "x", "auto"]


def test_the_number_of_corners_and_the_themes_are_read_at_every_lap(monkeypatch, other_session):  # noqa: F811
    from coach_lmu.coaching import session_plan
    from coach_lmu.live_pipeline import make_analyze_fn
    hist = [{"corner": n, "kind": k, "short": "x", "target": 1.0, "priority": 9.0 - n}
            for n, k in ((1, "vmin"), (2, "brake_later"), (3, "vmin"))]
    from types import SimpleNamespace as N
    monkeypatch.setattr(session_plan, "coach", lambda *a: N(enough_laps=True, history=lambda: hist))
    chosen = {"focus": "auto", "n": 3}
    fn = make_analyze_fn(CFG, None, lambda: chosen["focus"], top_n=lambda: chosen["n"])
    assert [a.corner for a in fn(other_session.events).advice] == [1, 2, 3]
    chosen.update(focus="vmin", n=1)
    assert [a.corner for a in fn([]).advice] == [1]
    chosen.update(focus="braking", n=5)
    assert [a.corner for a in fn([]).advice] == [2]
