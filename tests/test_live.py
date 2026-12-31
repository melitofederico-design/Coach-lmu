"""Phase 5: live tracking, braking beep accuracy, latency, voice rules, overlay/audio, CLI."""

from __future__ import annotations

import copy
import queue
import threading
import time
import wave

import numpy as np
import pytest

from coach_lmu.coaching.kinds import AdviceKind as K
from coach_lmu.coaching.live_coach import LiveAdvice, LiveCoach, live_advice, target_met
from coach_lmu.coaching.live_rules import can_deliver
from coach_lmu.coaching.messages_it import flash_speech, speakable
from coach_lmu.config import load_defaults
from coach_lmu.core.analysis import analyze
from coach_lmu.core.live import Beep, CornerResult, HudState, LapDone, LiveReference, LiveTracker
from coach_lmu.live_pipeline import AnalysisWorker, LiveSession, ReferenceBundle
from coach_lmu.sources.base import ScoringSample, SessionInfo, TelemetrySample
from coach_lmu.sources.replay import ReplaySource
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
from coach_lmu.storage.recording import RecordingWriter

CFG = load_defaults()
HUD, MCFG = CFG["hud"], CFG["metrics"]


@pytest.fixture(scope="module")
def reference() -> LiveReference:
    """Reference built by the real analysis of the default synthetic session (seed 397)."""
    ka = analyze(SyntheticSource(SyntheticScenario()).events, CFG).keys[0]
    return LiveReference.build(ka.key.as_id(), ka.reference, ka.corners, [s.ref for s in ka.corner_summaries],
                               MCFG["exit_speed_distance_m"])


@pytest.fixture(scope="module")
def other_session() -> SyntheticSource:
    """A different session (other seed, other noise) driven against that reference."""
    return SyntheticSource(SyntheticScenario(seed=5))


def _drive(tracker: LiveTracker, src: SyntheticSource):
    """Feed a synthetic session sample by sample; yield (true distance, state, events)."""
    i = 0
    for ev in src.events:
        if isinstance(ev, SessionInfo):
            tracker.on_session(ev)
        elif isinstance(ev, ScoringSample):
            tracker.on_scoring(ev)
        elif isinstance(ev, TelemetrySample):
            state, events = tracker.on_sample(ev)
            yield src.sample_s[i], ev, state, events
            i += 1


# --------------------------------------------------------------------------- tracker accuracy (QA §7)


def test_live_distance_follows_the_true_distance(reference, other_session):
    errs = [abs(st.d - true_d) for true_d, s, st, _ in _drive(LiveTracker(HUD, MCFG, reference), other_session)
            if s.lap_number in (1, 2, 3, 4) and 5.0 < true_d < reference.length - 5.0]
    assert len(errs) > 10_000
    assert max(errs) <= 2.0


def test_beep_fires_at_the_reference_point_within_5_m(reference, other_session):
    """Brief acceptance: the beep fires at the reference braking point (minus the reaction distance) ±5 m."""
    beeps = []
    for true_d, s, st, events in _drive(LiveTracker(HUD, MCFG, reference), other_session):
        for e in events:
            if isinstance(e, Beep):
                c = next(c for c in reference.corners if c.number == e.corner)
                intended = c.brake_point - HUD["reaction_time_s"] * s.speed
                beeps.append((s.lap_number, e.corner, abs(true_d - intended)))
    flying = [b for b in beeps if b[0] in (1, 2, 3, 4)]
    braking_corners = [c for c in reference.corners if c.brake_point is not None]
    assert len(flying) == 4 * len(braking_corners)          # one beep per corner per lap, none missed
    assert max(err for *_, err in flying) <= 5.0


def test_beep_is_anticipated_by_the_reaction_time(reference, other_session):
    """0.2 s at the speed of the moment, i.e. tens of metres before the braking point."""
    for _, s, st, events in _drive(LiveTracker(HUD, MCFG, reference), other_session):
        for e in events:
            if isinstance(e, Beep) and s.lap_number == 2:
                c = next(c for c in reference.corners if c.number == e.corner)
                lead = c.brake_point - e.trigger_d
                assert lead == pytest.approx(HUD["reaction_time_s"] * s.speed, abs=1e-6)
                assert 5.0 < lead < 20.0


def test_countdown_reaches_zero_at_the_reference_braking_point(reference, other_session):
    hits = {}
    for true_d, s, st, _ in _drive(LiveTracker(HUD, MCFG, reference), other_session):
        if s.lap_number == 2 and st.to_brake_m is not None and st.to_brake_m <= 0.0 and st.next_corner not in hits:
            hits[st.next_corner] = true_d
        if s.lap_number == 2 and st.countdown is not None:
            assert 0.0 <= st.countdown <= 1.0
    for c in reference.corners:
        if c.brake_point is not None:
            assert abs(hits[c.name] - c.brake_point) <= 5.0


def test_flash_after_every_corner_with_colour_and_text(reference, other_session):
    results = [e for _, s, _, evs in _drive(LiveTracker(HUD, MCFG, reference), other_session)
               for e in evs if isinstance(e, CornerResult) and s.lap_number == 2]
    assert [r.corner for r in results] == [c.number for c in reference.corners]
    for r in results:
        assert r.color in ("green", "yellow", "red")
        assert "Staccata" in r.text and "Vmin" in r.text


def test_flash_lasts_flash_duration(reference, other_session):
    shown = []
    for _, s, st, evs in _drive(LiveTracker(HUD, MCFG, reference), other_session):
        if s.lap_number != 2:
            continue
        if any(isinstance(e, CornerResult) for e in evs):
            shown.append([s.elapsed_time, None])
        if st.flash is None and shown and shown[-1][1] is None:
            shown[-1][1] = s.elapsed_time
    for t0, t1 in shown:
        assert t1 - t0 == pytest.approx(HUD["flash_duration_s"], abs=0.02)


def test_flash_colour_follows_the_thresholds(reference):
    tr = LiveTracker(HUD, MCFG, reference)
    c = next(c for c in reference.corners if c.brake_point is not None)

    def colour(brake_shift, vmin_diff):
        from coach_lmu.core.live import _CornerLive, _Sustained
        st = _CornerLive(_Sustained(0.05, 0.1), _Sustained(0.05, 0.1, above=False), _Sustained(0.1, 0.1))
        st.brake.confirmed = c.brake_point + brake_shift
        st.peak, st.vmin = 0.9, c.vmin_kmh + vmin_diff
        return tr._result(c, st, 0.0)

    assert colour(0.0, 0.0).color == "green" and colour(0.0, 0.0).text == "Staccata = rif. · Vmin = rif."
    assert colour(-7.0, -4.0).color == "yellow" and colour(-7.0, -4.0).text == "Staccata 7 m prima · Vmin −4 km/h"
    assert colour(-12.0, 0.0).color == "red"
    assert colour(0.0, -6.0).color == "red"
    assert colour(+10.0, +3.0).color == "green"           # later braking and more speed is not a mistake


def test_no_reference_means_no_beep_but_still_a_hud(other_session):
    states = [st for _, s, st, evs in _drive(LiveTracker(HUD, MCFG, None), other_session) if s.lap_number == 2]
    assert states and all(not st.has_reference and st.delta is None and st.next_corner is None for st in states)


def test_reference_swap_mid_lap_keeps_tracking(reference, other_session):
    tr = LiveTracker(HUD, MCFG, None)
    beeps = 0
    for _, s, st, evs in _drive(tr, other_session):
        if s.lap_number == 2 and tr.ref is None and st.d > 1000:
            tr.set_reference(reference)                      # what the analysis worker does
        beeps += sum(isinstance(e, Beep) for e in evs)
    assert beeps > 0


def test_new_reference_with_same_corners_keeps_the_corner_being_driven(reference, other_session):
    tr = LiveTracker(HUD, MCFG, reference)
    results, swapped = [], False
    for _, s, st, evs in _drive(tr, other_session):
        if s.lap_number == 2 and not swapped and st.d > reference.corners[3].target_d + 20:
            tr.set_reference(reference)                      # analysis delivered mid-corner
            swapped = True
        results += [e for e in evs if isinstance(e, CornerResult) and s.lap_number == 2]
    r4 = next(r for r in results if r.corner == reference.corners[3].number)
    assert r4.brake_point is not None and abs(r4.brake_diff_m) < 8.0


def test_lap_done_and_session_change():
    src = SyntheticSource(SyntheticScenario(laps=("out", "flying", "flying"), session_change_after_lap=1))
    tr = LiveTracker(HUD, MCFG, None)
    rows = list(_drive(tr, src))
    done = [e for *_, evs in rows for e in evs if isinstance(e, LapDone)]
    assert [d.lap for d in done] == [0]                      # the lap cut by the session change is not "done"
    restart = next(i for i, (_, s, _, _) in enumerate(rows) if i and s.elapsed_time < rows[i - 1][1].elapsed_time)
    assert rows[restart][2].d < 5.0                          # distance restarts with the new session


def test_tracker_is_fast_enough(reference, other_session):
    tr = LiveTracker(HUD, MCFG, reference)
    t0 = time.perf_counter()
    n = sum(1 for _ in _drive(tr, other_session))
    per_sample_ms = (time.perf_counter() - t0) / n * 1000
    assert per_sample_ms < 0.5                               # the budget is 10 ms between two samples at 100 Hz


# --------------------------------------------------------------------------- live coach (brief §4)


def _coach(reference, advice, audio_only=False) -> LiveCoach:
    co = LiveCoach(CFG["coaching"], HUD, audio_only=audio_only)
    co.set_reference(reference, advice)
    return co


def test_spoken_messages_only_on_straights(reference, other_session):
    names = {c.number: c.name for c in reference.corners}
    advice = [LiveAdvice(n, names[n], K.VMIN, f"{names[n]}: +3 km/h a centro curva", 100.0, 1.0) for n in names]
    co = _coach(reference, advice, audio_only=True)
    said = []
    for _, s, st, evs in _drive(LiveTracker(HUD, MCFG, reference), other_session):
        for say in co.update(st, evs):
            metres = len(say.text) / HUD["voice_chars_per_s"] * max(st.speed_kmh / 3.6, 1.0)
            assert can_deliver(st.d, metres, co.windows, reference.length)
            for c in reference.corners:                      # never between braking and exit
                assert not (c.target_d - CFG["coaching"]["message_gap_before_brake_m"] <= st.d <= c.exit_d)
            said.append((s.lap_number, say))
    assert said
    assert any(say.reason == "advice" for _, say in said)
    assert any(say.reason == "outcome" for _, say in said)   # audio-only: the flash is spoken


def test_same_advice_is_not_repeated_every_lap(reference, other_session):
    c = reference.corners[3]
    co = _coach(reference, [LiveAdvice(c.number, c.name, K.VMIN, f"{c.name}: +3 km/h a centro curva", 999.0, 1.0)])
    laps = [s.lap_number for _, s, st, evs in _drive(LiveTracker(HUD, MCFG, reference), other_session)
            for say in co.update(st, evs) if say.reason == "advice"]
    assert laps and all(b - a >= HUD["voice_repeat_laps"] for a, b in zip(laps, laps[1:]))


def test_praise_when_the_advice_target_is_met(reference, other_session):
    c = reference.corners[3]
    co = _coach(reference, [LiveAdvice(c.number, c.name, K.VMIN, "x", c.vmin_kmh - 5.0, 1.0)])
    said = [say for *_, st, evs in _drive(LiveTracker(HUD, MCFG, reference), other_session) for say in co.update(st, evs)]
    assert any(say.reason == "praise" and say.text.startswith(c.name) for say in said)


def test_target_met_rules():
    r = CornerResult(1, "Curva 1", 2, brake_point=305.0, brake_peak=0.9, vmin_kmh=101.0, throttle_on=400.0,
                     brake_diff_m=5.0, vmin_diff_kmh=1.0, color="green", text="")
    a = lambda kind, target: LiveAdvice(1, "Curva 1", kind, "", target, 1.0)
    assert target_met(a(K.BRAKE_LATER, 305.0), r) and not target_met(a(K.BRAKE_LATER, 310.0), r)
    assert target_met(a(K.VMIN, 101.5), r) and not target_met(a(K.VMIN, 104.0), r)
    assert target_met(a(K.THROTTLE_ON, 399.0), r) and not target_met(a(K.THROTTLE_ON, 390.0), r)
    assert not target_met(a(K.VMIN, None), r)


def test_live_advice_from_history_is_ranked_and_short():
    hist = [{"corner": 2, "kind": "vmin", "short": "Curva 2: +3 km/h a centro curva", "target": 90.0, "priority": 0.1},
            {"corner": 4, "kind": "brake_later", "short": "Curva 4: stacca 5 m dopo", "target": 300.0, "priority": 0.5},
            {"corner": 9, "kind": "vmin", "short": "?", "target": 1.0, "priority": 9.0}]       # corner no longer there
    out = live_advice(hist, {2: "Curva 2", 4: "Curva 4"}, top_n=3)
    assert [a.corner for a in out] == [4, 2]


def test_spoken_texts():
    assert speakable("Curva 4: +5 km/h a centro curva") == "Curva 4: più 5 all'apice."
    assert speakable("Curva 1: freno al 92%") == "Curva 1: freno al 92 per cento."
    assert speakable("Curva 2: stacca 5 m dopo (stima)") == "Curva 2: stacca 5 metri dopo, stima."
    assert flash_speech("Curva 3", -7.2, -4.1) == "Curva 3, staccata 7 metri prima, velocità meno 4."
    assert flash_speech("Curva 3", 0.3, 0.2) == "Curva 3, staccata giusta, velocità giusta."


# --------------------------------------------------------------------------- pipeline: replay, latency, worker


def _record(path, events):
    with RecordingWriter(path, {"app": "test"}) as w:
        for e in events:
            w.write(e)
    return path


def _bundle(reference):
    return ReferenceBundle(reference, [], "Riferimento di prova")


def test_replay_pipeline_gives_the_same_beeps_as_the_pure_tracker(tmp_path, reference, other_session):
    """Replay -> acquisition thread -> live thread: nothing lost, same beeps, deterministic."""
    pure = [(e.corner, round(e.d, 6)) for *_, evs in _drive(LiveTracker(HUD, MCFG, reference), other_session)
            for e in evs if isinstance(e, Beep)]
    path = _record(tmp_path / "s.clmu", other_session.events)
    cfg = copy.deepcopy(CFG)
    cfg["hud"]["live_queue_size"] = 10_000_000              # lossless for the comparison
    ups = []
    sess = LiveSession(ReplaySource(path), cfg, ups.append, None, None, analyze_fn=lambda ev: None)
    sess.worker.tracker.set_reference(reference)
    sess.worker.coach.set_reference(reference, [])
    sess.start()
    sess.acq.join(60)
    sess.join(10)
    got = [(b.corner, round(b.d, 6)) for u in ups for b in u.beeps]
    assert got == pure
    assert sess.acq.dropped[0] == 0


@pytest.mark.parametrize("elements", [["delta", "next", "count"], ["delta", "next", "count", "map", "pedals", "inputs", "tyres", "fuel", "laps", "sectors", "speed"]])
def test_latency_sample_to_hud_under_50_ms_in_replay_at_100_hz(tmp_path, reference, other_session, elements):
    """Brief acceptance: replay at real time (100 Hz) through threads and the Qt GUI thread."""
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from coach_lmu.ui.audio import NullAudio
    from coach_lmu.ui.live_app import LiveController
    from coach_lmu.ui.overlay import Overlay, OverlaySettings

    tel = [e for e in other_session.events if isinstance(e, TelemetrySample) and e.lap_number == 2][:600]  # 6 s
    t0, t1 = tel[0].elapsed_time, tel[-1].elapsed_time
    info = next(e for e in other_session.events if isinstance(e, SessionInfo))
    events = [info] + sorted([e for e in other_session.events if isinstance(e, ScoringSample)
                              and t0 <= e.current_et <= t1] + tel,
                             key=lambda e: e.current_et if isinstance(e, ScoringSample) else e.elapsed_time)
    start = 1
    path = _record(tmp_path / "lat.clmu", events)

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    settings = OverlaySettings(elements=elements)
    holder = []
    sess = LiveSession(ReplaySource(path, speed=1.0), CFG, lambda u: holder[0].post(u), None, None,
                       analyze_fn=lambda ev: _bundle(reference))
    overlay = Overlay(settings)
    overlay.show()
    ctl = LiveController(sess, overlay, None, NullAudio(), settings, None)
    holder.append(ctl)
    done = threading.Event()
    ctl.finished.connect(done.set)
    sess.start()
    deadline = time.time() + 30
    while not done.is_set() and time.time() < deadline:
        app.processEvents()
        time.sleep(0.001)
    sess.stop()
    sess.join(5)
    lat = ctl.latency_ms()
    assert lat["n"] >= 590
    assert lat["p99"] < HUD["max_latency_ms"]
    rate = lat["n"] / (events[-1].elapsed_time - events[start].elapsed_time)
    assert rate == pytest.approx(100.0, rel=0.05)
    overlay.close()


def test_analysis_worker_joins_what_piled_up():
    seen, gate = [], threading.Event()

    def slow(ev):
        gate.wait(5)
        seen.append(len(ev))
        return None

    w = AnalysisWorker(slow, lambda b: None)
    w.start()
    w.submit([1])
    time.sleep(0.05)
    for n in (2, 3, 4):
        w.submit([0] * n)
    gate.set()
    time.sleep(0.2)
    w.stop()
    w.join(2)
    assert seen == [1, 9]                                    # nothing driven meanwhile is lost


def test_analysis_error_does_not_stop_the_live_session(tmp_path, other_session):
    path = _record(tmp_path / "s.clmu", other_session.events[:3000])

    def boom(ev):
        raise ValueError("bad lap")

    ups = []
    sess = LiveSession(ReplaySource(path), CFG, ups.append, None, None, analyze_fn=boom)
    sess.start()
    sess.acq.join(30)
    sess.join(30)
    assert isinstance(sess.analysis.error, ValueError) or sess.analysis.runs == 0
    assert sum(u.state is not None for u in ups) > 1000
    assert sess.worker.error is None



def test_failed_analysis_is_reported_and_keeps_the_reference():
    from coach_lmu.live_pipeline import ANALYSIS_FAILED, ReferenceBundle
    got, errors = [], []
    calls = iter([ReferenceBundle(None, [], "Riferimento 1:36.313"), None])

    def fn(ev):
        r = next(calls)
        if r is None:
            raise TypeError("unsupported operand")
        return r

    w = AnalysisWorker(fn, got.append, errors.append)
    w.start()
    w.submit([1])
    time.sleep(0.2)
    w.submit([2])
    time.sleep(0.2)
    w.stop()
    w.join(2)
    assert [b.text for b in got] == ["Riferimento 1:36.313", ANALYSIS_FAILED]
    assert got[1].keep and not got[0].keep
    assert len(errors) == 1 and "TypeError" in errors[0]

def test_live_session_records_the_raw_session(tmp_path, other_session):
    path = _record(tmp_path / "in.clmu", other_session.events[:5000])
    out = tmp_path / "rec.clmu"
    sess = LiveSession(ReplaySource(path), CFG, lambda u: None, out, None, analyze_fn=lambda ev: None)
    sess.start()
    sess.acq.join(30)
    sess.join(5)
    from coach_lmu.storage.recording import read_all
    _, events = read_all(out)
    assert len([e for e in events if isinstance(e, TelemetrySample)]) == \
        len([e for e in other_session.events[:5000] if isinstance(e, TelemetrySample)])


def test_real_analysis_gives_a_reference_after_valid_laps(other_session):
    from coach_lmu.live_pipeline import make_analyze_fn
    fn = make_analyze_fn(CFG, None)
    early = fn(other_session.events[:2000])
    assert early is not None and early.ref is None
    later = fn(other_session.events)
    assert later.ref is not None and later.ref.corners and later.text.startswith("Riferimento")
    assert later.advice and all(a.short for a in later.advice)


# --------------------------------------------------------------------------- UI pieces


def test_beep_wav_is_a_short_mono_tone(tmp_path):
    from coach_lmu.ui.audio import write_beep_wav
    p = write_beep_wav(tmp_path / "b.wav", 880.0, 0.12, 0.8)
    with wave.open(str(p)) as w:
        assert w.getnchannels() == 1 and w.getframerate() == 44100
        assert w.getnframes() == int(44100 * 0.12)


def test_audio_without_voice_engine_keeps_the_beep(tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtTextToSpeech")
    from PySide6.QtTextToSpeech import QTextToSpeech
    from PySide6.QtWidgets import QApplication
    from coach_lmu.ui.audio import QtAudio
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(QTextToSpeech, "availableEngines", staticmethod(lambda: []))
    monkeypatch.setattr("coach_lmu.ui.neural_voice.available", lambda: False)
    a = QtAudio(HUD, tmp_path, voice=True)
    assert not a.voice_available and "nessun motore" in a.voice_status
    a.beep()
    a.say("niente")                                          # silently ignored
    assert list(tmp_path.glob("beep-*.wav"))


def test_overlay_settings_roundtrip_and_bad_file(tmp_path):
    pytest.importorskip("PySide6.QtWidgets")
    from coach_lmu.ui.overlay import OverlaySettings, fmt_delta
    p = tmp_path / "o.json"
    OverlaySettings(positions={"delta": [10, 20]}, elements=["delta", "map"], opacity=0.5, scale=1.4, voice=False, audio_only=True).save(p)
    s = OverlaySettings.load(p, OverlaySettings())
    assert (s.positions, s.elements) == ({"delta": [10, 20]}, ["delta", "map"])
    assert (s.opacity, s.scale, s.voice, s.audio_only) == (0.5, 1.4, False, True)
    p.write_text("{rotto")
    assert OverlaySettings.load(p, OverlaySettings(scale=1.1)).scale == 1.1
    p.write_text('{"x": 60, "y": 60, "opacity": 0.7, "scale": 1.0, "voice": true}')      # file of version 0.1.0
    old = OverlaySettings.load(p, OverlaySettings(reaction_time_s=0.25))
    assert old.opacity == 0.7 and old.reaction_time_s == 0.25 and old.elements == ["delta", "next", "count"]
    p.write_text('{"beep_volume": 7, "voice_volume": -1}')
    loud = OverlaySettings.load(p, OverlaySettings())
    assert (loud.beep_volume, loud.voice_volume) == (1.0, 0.0)
    p.write_text('{"elements": ["gone", "map"], "positions": {"gone": [1, 2]}}')
    new = OverlaySettings.load(p, OverlaySettings())
    assert new.elements == ["map"] and new.positions == {}
    assert fmt_delta(-0.184) == "−0,18" and fmt_delta(0.3) == "+0,30" and fmt_delta(None) == "–"


def _state(**kw):
    base = dict(host_ns=0, game_t=1.0, lap=2, d=100.0, speed_kmh=200.0, delta=-0.2, next_corner="Curva 1",
                to_brake_m=80.0, countdown=0.3, target_vmin_kmh=90.0, target_gear=3, flash=None, has_reference=True)
    return HudState(**{**base, **kw})


def test_hud_elements_are_click_through_on_top_and_draggable_when_unlocked():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtCore import Qt
    from coach_lmu.ui.overlay import ELEMENTS, Overlay, OverlaySettings
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    o = Overlay(OverlaySettings(opacity=0.6, scale=1.5, elements=list(ELEMENTS)))
    for k, e in o.elements.items():
        f = e.windowFlags()
        assert f & Qt.WindowType.WindowStaysOnTopHint and f & Qt.WindowType.FramelessWindowHint
        assert f & Qt.WindowType.WindowTransparentForInput and f & Qt.WindowType.WindowDoesNotAcceptFocus
        assert e.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        assert e.width() == int(ELEMENTS[k].base[0] * 1.5) and e.windowOpacity() == pytest.approx(0.6, abs=0.01)
    o.set_locked(False)
    assert not any(e.windowFlags() & Qt.WindowType.WindowTransparentForInput for e in o.elements.values())
    o.show_state(_state(count=2, throttle=0.5, brake=0.1, ref_throttle=1.0, ref_brake=0.0))
    assert all(not e.grab().isNull() for e in o.elements.values())
    o.close()


def test_hud_shows_only_the_chosen_elements_and_remembers_positions():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from coach_lmu.ui.overlay import Overlay, OverlaySettings
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    s = OverlaySettings(elements=["delta"], positions={"delta": [33, 44], "next": [99999, 99999]})
    o = Overlay(s)
    o.show()
    assert [k for k, e in o.elements.items() if e.isVisible()] == ["delta"]
    assert (o.elements["delta"].x(), o.elements["delta"].y()) == (33, 44)
    assert o.elements["next"].x() < 5000                     # saved on a monitor that is gone: default place
    o.elements["delta"].moved.emit("delta", 50, 60)
    assert s.positions["delta"] == [50, 60]
    s.elements = ["map"]
    o.apply_settings()
    assert [k for k, e in o.elements.items() if e.isVisible()] == ["map"]
    o.reset_positions()
    assert s.positions == {}
    o.close()


def test_hud_repaints_only_when_the_shown_value_changes():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from coach_lmu.ui.overlay import DeltaElement, OverlaySettings
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    e = DeltaElement(OverlaySettings())
    calls = []
    e.update = lambda *a: calls.append(1)
    for delta in (-0.201, -0.202, -0.199, -0.21):
        e.feed(_state(delta=delta))
    assert len(calls) == 2


def test_map_colours_where_the_lap_loses_and_is_not_mirrored(reference):
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from coach_lmu.ui.overlay import MapElement, OverlaySettings
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    m = MapElement(OverlaySettings())
    m.set_reference(reference)
    L, n = reference.length, m.BINS
    for i in range(n):                                       # equal, then losing, then gaining
        delta = 0.0 if i < 10 else (0.05 * (i - 10) if i < 20 else 0.5 - 0.05 * (i - 20) if i < 30 else 0.0)
        m.feed(_state(d=(i + 0.5) * L / n, delta=delta))
    assert m._bins[:9] == [0] * 9 and set(m._bins[11:19]) == {1} and set(m._bins[21:29]) == {-1}
    area = lambda x, y: float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))
    assert area(reference.x, reference.z) * area(m._pts[:, 0], m._pts[:, 1]) < 0     # turned at most: screen y points down


def test_countdown_is_in_time_with_the_beep(reference, other_session):
    tracker = LiveTracker(dict(HUD), CFG["metrics"], reference)
    prev, seq, last_change, steps, beeps = None, [], None, [], 0
    for e in other_session.events:
        if isinstance(e, SessionInfo):
            tracker.on_session(e)
        elif isinstance(e, ScoringSample):
            tracker.on_scoring(e)
        elif isinstance(e, TelemetrySample) and e.lap_number == 2:
            st, evs = tracker.on_sample(e)
            if any(isinstance(x, Beep) for x in evs):
                beeps += 1
                assert st.count == 0 and prev in (1, None, 0)    # FRENA together with the beep
            if st.count != prev:
                if prev in (3, 2, 1) and seq and seq[-1] == prev and last_change is not None:
                    steps.append((prev, st.game_t - last_change))
                seq.append(st.count)
                last_change = st.game_t
            prev = st.count
    assert beeps >= 5
    text = "".join("-" if c is None else str(c) for c in seq)
    assert text.count("3210") >= 4
    ones = [dt for n, dt in steps if n == 2]
    assert ones and all(dt == pytest.approx(HUD["count_step_s"], abs=0.08) for dt in ones)


def test_focus_limits_the_live_advice_and_falls_back():
    from coach_lmu.coaching.live_coach import focus_history
    h = [{"corner": 1, "kind": "vmin"}, {"corner": 2, "kind": "brake_later"}, {"corner": 3, "kind": "throttle_on"}]
    assert focus_history(h, "auto") == (h, True)
    assert [a["corner"] for a in focus_history(h, "braking")[0]] == [2]
    assert [a["corner"] for a in focus_history(h, "exit")[0]] == [3]
    assert focus_history(h, "consistency") == (h, False)     # nothing about it: automatic, and say so
    assert focus_history([], "vmin") == ([], True)


def test_short_cue_only_after_the_full_advice_and_before_the_beep(reference):
    from coach_lmu.coaching.kinds import AdviceKind
    from coach_lmu.coaching.live_coach import LiveAdvice, LiveCoach
    c = next(c for c in reference.corners[1:] if c.brake_point is not None)
    prev = reference.corners[reference.corners.index(c) - 1]
    adv = [LiveAdvice(c.number, c.name, AdviceKind.BRAKE_LATER, f"{c.name}: +3 m", c.brake_point + 3, 1.0)]
    v = 40.0
    near = c.brake_point - v * (HUD["reaction_time_s"] + 1.6)
    assert near > prev.exit_d

    def run(cues, spoken_lap, lap=5, d=near, brake=0.0):
        co = LiveCoach(CFG["coaching"], HUD, cues=cues)
        co.set_reference(reference, adv)
        co.windows = []                                      # no straight long enough for a sentence here
        if spoken_lap is not None:
            co.last_spoken_lap[c.number] = spoken_lap
        return co, co.update(_state(lap=lap, d=d, speed_kmh=v * 3.6, next_corner=c.name, brake=brake), [])

    co, says = run(True, 4)
    assert [(s.reason, s.text) for s in says] == [("cue", "più tardi")]
    assert co.update(_state(game_t=9.0, lap=5, d=near + 1, speed_kmh=v * 3.6, next_corner=c.name), []) == []
    assert run(False, 4)[1] == []                            # switched off
    assert run(True, None)[1] == []                          # the full advice was never heard
    assert run(True, 5)[1] == []                             # already said in full this lap
    assert run(True, 4, brake=0.5)[1] == []                  # already braking
    assert run(True, 4, d=c.brake_point - v * 0.5)[1] == []  # would run over the beep


def test_audio_only_hides_the_overlay_and_speaks_outcomes(tmp_path, reference):
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from coach_lmu.ui.audio import NullAudio
    from coach_lmu.ui.live_app import LiveController
    from coach_lmu.ui.overlay import Overlay, OverlaySettings
    from coach_lmu.ui.live_panel import LivePanel
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    settings = OverlaySettings(audio_only=True)
    sess = LiveSession(SyntheticSource(SyntheticScenario(laps=("out",))), CFG, lambda u: None, None, None,
                       analyze_fn=lambda ev: None)
    overlay, panel = Overlay(settings), LivePanel(settings, "voce finta")
    ctl = LiveController(sess, overlay, panel, NullAudio(), settings, tmp_path / "o.json")
    assert not overlay.isVisible() and sess.worker.coach.audio_only
    panel.audio_only.setChecked(False)
    assert overlay.isVisible() and not sess.worker.coach.audio_only
    assert "audio_only" in (tmp_path / "o.json").read_text()


def test_cli_live_end_to_end_on_synthetic(capsys):
    pytest.importorskip("PySide6.QtWidgets")
    from coach_lmu.cli import main
    assert main(["live", "--source", "synthetic", "--laps", "3", "--speed", "40", "--no-voice"]) == 0
    out = capsys.readouterr().out
    assert "Segnali di staccata:" in out and "Latenza campione→HUD" in out
    assert "Registrazione salvata" in out and "Consigli prioritari" in out


def test_closing_the_panel_ends_the_session(tmp_path):
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from coach_lmu.ui.audio import NullAudio
    from coach_lmu.ui.live_app import LiveController
    from coach_lmu.ui.overlay import Overlay, OverlaySettings
    from coach_lmu.ui.live_panel import LivePanel
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    settings = OverlaySettings()
    sess = LiveSession(SyntheticSource(SyntheticScenario(laps=("out",)), speed=1.0), CFG, lambda u: None,
                       None, None, analyze_fn=lambda ev: None)
    overlay, panel = Overlay(settings), LivePanel(settings, "voce finta")
    ctl = LiveController(sess, overlay, panel, NullAudio(), settings, None)
    ended = []
    ctl.finished.connect(lambda: ended.append(1))
    sess.start()
    panel.show()
    panel.close()
    for _ in range(50):
        app.processEvents()
        time.sleep(0.01)
    sess.join(5)
    assert ended and not sess.acq.is_alive()


def test_cli_output_survives_a_legacy_windows_code_page():
    """Regression (CI on Windows): print('...→...') crashed with UnicodeEncodeError on cp1252 pipes."""
    import subprocess
    import sys
    code = ("from coach_lmu.cli import main; import sys; "
            "sys.stdout.reconfigure(encoding='cp1252', errors='strict'); "
            "sys.exit(main(['sessions']) or print('Latenza campione\u2192HUD \u2605 \u00b7'))")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=60)
    assert r.returncode == 0, r.stderr.decode(errors="replace")
    assert "Latenza campione".encode() in r.stdout


def test_diagnose_rates_ignore_a_stale_sample_of_an_earlier_session():
    """Real LMU report: the first sample came from an old session (game time 21871 s), then 11007 s..."""
    from coach_lmu.diagnose import _rate
    game = [21871.72] + [11007.46 + 0.01 * i for i in range(100)]
    wall = [0.0] + [0.01 * (i + 1) for i in range(100)]
    per_wall, per_game = _rate(game, wall)
    assert per_game == pytest.approx(100.0, rel=0.01)
    assert per_wall == pytest.approx(100.0, rel=0.02)


def test_message_only_bundle_does_not_clear_the_live_reference():
    import queue as _q
    from coach_lmu.coaching.live_coach import LiveCoach
    from coach_lmu.core.live import LiveTracker
    from coach_lmu.live_pipeline import ANALYSIS_FAILED, LiveWorker, ReferenceBundle
    tracker = LiveTracker(CFG["hud"], CFG["metrics"])
    sentinel = object()
    tracker.ref = sentinel
    w = LiveWorker(_q.Queue(), tracker, LiveCoach(CFG["coaching"], CFG["hud"]), lambda u: None)
    w.offer_reference(ReferenceBundle(None, [], ANALYSIS_FAILED, keep=True))
    assert w._swap_reference() == ANALYSIS_FAILED
    assert tracker.ref is sentinel


def test_voice_ranking_prefers_local_natural_voices_and_never_online():
    from coach_lmu.ui.audio import VoiceOption, pick_voice, rank_voices
    opts = [VoiceOption("sapi", "Microsoft Elsa Desktop"), VoiceOption("winrt", "Microsoft Cosimo"),
            VoiceOption("winrt", "Microsoft Elsa"),
            VoiceOption("sapi", "Microsoft Isabella Online (Natural) - Italian (Italy)"),
            VoiceOption("sapi", "Microsoft Diego (Natural) - Italian (Italy)")]
    ranked = rank_voices(opts)
    assert ranked[0].name == "Microsoft Diego (Natural) - Italian (Italy)"
    assert all("Online" not in o.name for o in ranked)
    assert [o.engine for o in ranked[1:]] == ["winrt", "winrt", "sapi"]
    assert pick_voice(opts, "winrt/Microsoft Cosimo").name == "Microsoft Cosimo"
    assert pick_voice(opts, "sapi/Microsoft Isabella Online (Natural) - Italian (Italy)") == ranked[0]
    assert pick_voice(opts, "gone/voice") == ranked[0]
    assert pick_voice([], "") is None


def test_voice_name_setting_round_trips(tmp_path):
    from coach_lmu.ui.overlay import OverlaySettings
    p = tmp_path / "overlay.json"
    OverlaySettings(voice_name="sapi/Microsoft Diego (Natural)").save(p)
    assert OverlaySettings.load(p, OverlaySettings()).voice_name == "sapi/Microsoft Diego (Natural)"
