"""The page «In pista» while driving: what it shows, when nothing is cut, and that it does not slow the HUD (ADR-0041)."""

import os
import time
from dataclasses import replace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from test_gui import _wait, _window, app  # noqa: F401
from test_live import CFG, HUD, MCFG, _drive, other_session, reference  # noqa: F401
from test_look import SMALLEST, _cut, _keep, themed  # noqa: F401

from coach_lmu.coaching.kinds import AdviceKind as K
from coach_lmu.coaching.live_coach import LiveAdvice
from coach_lmu.core.live import LiveTracker
from coach_lmu.core.race import RaceInfo, Stock
from coach_lmu.core.tyres_now import TyreNow
from coach_lmu.live_pipeline import LiveUpdate

TYRES = (TyreNow(90, 92, 0, 84), TyreNow(79, 92, -1, 90), TyreNow(104, 92, 1, 86), TyreNow(76, 92, -1, 91))
RACE = RaceInfo(False, 1, 1, None, Stock(70.0, 2.4, 29.1, None), Stock(69.0, 2.38, 28.9, None), None, None)


def _advice(ref):
    return tuple(LiveAdvice(c.number, c.name, K.BRAKE_LATER, f"{c.name}: stacca 9 metri dopo.", c.brake_point + 9.0, 1.0)
                 for c in ref.corners if c.brake_point is not None)[:2]


def test_the_page_follows_the_drive(themed, reference, other_session):  # noqa: F811
    w = _window()
    w.resize(*SMALLEST)
    w.show()
    w.home.set_live(True)
    v = w.home.live
    v.begin("Paola")
    assert w.home.controls.stop_btn.isVisible() and not w.home.last.isVisible() and not v.work_card.isVisible()
    advice = _advice(reference)
    v.show_live(LiveUpdate(None, live_ref=reference, advice=advice, tyres=TYRES, race=RACE))
    seen, n = set(), 0
    for _ev, _s, st, evs in _drive(LiveTracker(HUD, MCFG, reference), other_session):
        v.show_live(LiveUpdate(st, results=[e for e in evs if hasattr(e, "brake_peak")]))
        n += 1
        if n % 40 == 0:
            v.refresh()
            seen.add(v.work_title.text())
    assert seen == {f"Stai lavorando su {a.name}" for a in advice}
    v.refresh()
    assert "Stacca 9 metri dopo" == v.work.text() and "ancora" in v.work_past.text() and "presto" in v.work_past.text()
    assert v.title.text() == f"Giro {st.lap}" and v.delta.text() != "–" and v.map.car == st.d
    assert [t.text() for t in v.tyres] == ["90°", "79°", "104°", "76°"] and v.tyre_title.text() == "Ottimale 92°"
    assert v.range.text() == "28,9 giri" and v.range_note.text() == "Energia: 69%"
    assert v.laps[0][0].text().startswith("1:0")
    v.show_live(LiveUpdate(replace(st, lap=0)))
    v.refresh()
    assert v.title.text() == "Giro di uscita"
    for _ in range(5):
        themed.processEvents()
    _keep(w, "0-live")
    assert _cut(w.home) == []
    v.begin("")                                              # a new run starts clean
    assert v.delta.text() == "–" and not v.work_card.isVisible() and v.map.ka is None


def test_the_map_moves_only_the_car(themed, reference):  # noqa: F811
    from coach_lmu.ui.track_page import CarMap
    m = CarMap()
    m.resize(500, 300)
    m.set_reference(reference)
    for d in (10.0, 400.0, 800.0):
        m.show_car(d, 2)
        assert not m.grab().isNull()
    drawn = m._drawn[1]
    m.show_car(900.0, 2)
    m.grab()
    assert m._drawn[1] is drawn


def test_taking_note_of_a_sample_costs_nothing_to_the_hud(themed, reference, other_session):  # noqa: F811
    w = _window()
    w.show()
    w.home.set_live(True)
    v = w.home.live
    v.begin("")
    v.show_live(LiveUpdate(None, live_ref=reference, advice=_advice(reference), tyres=TYRES, race=RACE))
    notes, draws = [], []
    for i, (_ev, _s, st, _evs) in enumerate(_drive(LiveTracker(HUD, MCFG, reference), other_session)):
        u = LiveUpdate(st)
        t0 = time.perf_counter()
        v.show_live(u)
        notes.append(time.perf_counter() - t0)
        if i % 60 == 0:
            t0 = time.perf_counter()
            v.refresh()
            w.repaint()
            draws.append(time.perf_counter() - t0)
    notes.sort(), draws.sort()
    print(f"nota p99 {notes[int(len(notes) * .99)] * 1e3:.3f} ms, disegno mediana {draws[len(draws) // 2] * 1e3:.1f} ms")
    assert notes[int(len(notes) * 0.99)] < 0.001


def test_the_voice_can_be_switched_on_while_driving(app, tmp_path, monkeypatch):  # noqa: F811
    from coach_lmu.ui import audio as A
    started = []
    monkeypatch.setattr(A, "italian_voices", lambda: [])
    monkeypatch.setattr(A.QtAudio, "_use_system", lambda self, c: started.append(c))
    a = A.QtAudio(HUD, tmp_path, voice=False)
    assert started == [] and a.voice_status == "voce disattivata"
    a.start_voice("")
    a.start_voice("")
    assert len(started) == 1


def test_low_windows_scroll_and_the_sides_keep_their_width(app):  # noqa: F811
    from coach_lmu.ui.track_page import SIDE_W
    w = _window()
    w.resize(1250, 620)
    w.show()
    for _ in range(5):
        app.processEvents()
    assert not w.home.live.progress.isVisible()
    for side in (w.home.controls, w.home.hud):
        assert side.width() >= SIDE_W
    assert w.home.hud.switches["wall"].height() == 29
