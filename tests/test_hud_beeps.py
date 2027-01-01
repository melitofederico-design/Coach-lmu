"""Throttle beep, choice of corners, lap history, sectors, tyres, HUD profiles (ADR-0039)."""

import json
import os
from dataclasses import replace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from test_gui import app  # noqa: F401
from test_live import CFG, HUD, MCFG, _drive, _state, other_session, reference  # noqa: F401
from test_look import themed  # noqa: F401

from coach_lmu.core.analysis import _gas_target
from coach_lmu.core.lapbook import LapRow
from coach_lmu.core.live import Beep, LiveTracker
from coach_lmu.core.race import RaceInfo, Stock
from coach_lmu.core.tyres_now import TyreNow, tyres_now
from coach_lmu.sources.base import CAR_FIELDS, WHEEL_FIELDS, CarState, ScoringSample

BOTH = frozenset({"brake", "gas"})


def _beeps(ref, src, **attrs):
    t = LiveTracker(HUD, MCFG, ref)
    for k, v in attrs.items():
        setattr(t, k, v)
    return [(true_d, s, e, st) for true_d, s, st, evs in _drive(t, src) for e in evs if isinstance(e, Beep)]


@pytest.fixture(scope="module")
def coasting(other_session):  # noqa: F811
    """The same session with the driver never on the throttle, so that every throttle beep is due."""
    class Src:
        events = [replace(e, throttle=0.0) if type(e).__name__ == "TelemetrySample" else e for e in other_session.events]
        sample_s = other_session.sample_s
    return Src


def test_gas_beep_is_within_5_m_of_the_reference_point_once_per_corner(reference, coasting):  # noqa: F811
    got = [(d, s, e) for d, s, e, _ in _beeps(reference, coasting, beep_kinds=BOTH) if e.kind == "gas" and s.lap_number in (1, 2, 3, 4)]
    corners = {c.number: c for c in reference.corners if c.throttle_on is not None}
    assert corners and len(got) == 4 * len(corners)
    assert max(abs(d - (corners[e.corner].throttle_on - HUD["reaction_time_s"] * s.speed)) for d, s, e in got) <= 5.0


def test_gas_beep_is_off_by_default_and_silent_when_already_accelerating(reference, other_session):  # noqa: F811
    assert {e.kind for *_, e, _ in _beeps(reference, other_session)} == {"brake"}
    for _, s, e, _ in _beeps(reference, other_session, beep_kinds=BOTH):
        assert e.kind == "brake" or s.throttle <= MCFG["throttle_on_threshold"]


def test_beeps_only_in_the_chosen_corners_but_the_countdown_stays(reference, other_session):  # noqa: F811
    braking = [c.number for c in reference.corners if c.brake_point is not None]
    ref = replace(reference, track="pista|1", corners=[replace(c, loss=0.1 * c.number) for c in reference.corners])
    every = len(_beeps(ref, other_session))
    one = _beeps(ref, other_session, beep_where="custom", beep_custom={"pista|1": [braking[0]]})
    assert {e.corner for *_, e, _ in one} == {braking[0]}
    assert len(_beeps(ref, other_session, beep_where="custom", beep_custom={"altra": [1]})) == every
    t = LiveTracker({**HUD, "beep_worst_corners": 2}, MCFG, ref)
    t.beep_where = "worst"
    assert t._loud_corners() == set(sorted(c.number for c in ref.corners)[-2:])
    t.set_reference(reference)                              # nothing known about the time lost yet
    assert t._loud_corners() == {c.number for c in reference.corners}
    t.beep_kinds = frozenset()
    seen = [(st.count, evs) for *_, st, evs in _drive(t, other_session)]
    assert any(c == 0 for c, _ in seen) and not any(isinstance(e, Beep) for _, evs in seen for e in evs)


def test_gas_target_of_another_driver_is_never_far_from_your_own():
    assert _gas_target(100.0, [120.0, 122.0], 5.0) == 116.0
    assert _gas_target(125.0, [120.0], 5.0) == 125.0
    assert _gas_target(100.0, [None], 5.0) is None and _gas_target(None, [120.0], 5.0) is None


def test_lap_history_has_the_official_times_and_sectors_add_up(reference, other_session):  # noqa: F811
    official, last, checked = {}, {}, 0
    for ev in other_session.events:
        if isinstance(ev, ScoringSample) and ev.last_lap_time > 0:
            official.setdefault(round(ev.last_lap_time, 3), None)
    for _, s, st, _ in _drive(LiveTracker(HUD, MCFG, reference), other_session):
        prev = last.get("st")
        if prev is not None and prev.lap != st.lap and prev.delta is not None and None not in prev.sectors:
            assert sum(prev.sectors) == pytest.approx(prev.delta, abs=0.02)
            checked += 1
        last["st"] = st
    st = last["st"]
    assert checked >= 3 and 0 < len(st.laps) <= HUD["lap_history"]
    assert [r.lap for r in st.laps] == sorted((r.lap for r in st.laps), reverse=True)
    good = [r for r in st.laps[1:] if r.valid and not r.pit]
    assert good and all(round(r.time_s, 3) in official for r in good)
    assert st.best_lap <= min(r.time_s for r in good)


def _car(carcass, optimal, wear=0.8):
    wheel = dict.fromkeys(WHEEL_FIELDS, 0.0) | {"carcass": carcass, "optimal": optimal, "wear": wear}
    return CarState(1.0, (0.0,) * len(CAR_FIELDS), tuple(wheel.values()) * 4)


def test_tyres_now_judges_only_against_a_credible_optimum():
    cfg = CFG["setup"]
    assert tyres_now(_car(273.15 + 90, 92.0), cfg)[0] == TyreNow(90, 92, 0, 80)
    assert tyres_now(_car(273.15 + 70, 92.0), cfg)[0].level == -1 and tyres_now(_car(273.15 + 66, 50.0), cfg)[0].level == 1
    assert tyres_now(_car(273.15 + 70, 0.0), cfg)[0] == TyreNow(70, None, 0, 80)
    assert tyres_now(_car(0.0, 92.0), cfg) is None


# --------------------------------------------------------------------------- HUD

INFO = RaceInfo(False, 0, 0, None, Stock(60.0, 2.31, 25.9, None), Stock(58.4, 2.37, 24.6, None), None, None)
TYRES = (TyreNow(91, 92, 0, 82), TyreNow(79, 92, -1, 88), TyreNow(104, 92, 1, 83), TyreNow(76, 92, -1, 87))
LAPS = (LapRow(9, 86.312, True, False), LapRow(8, 85.204, True, False), LapRow(7, 88.0, False, False),
        LapRow(6, 131.5, True, True), LapRow(5, 86.9, True, False))


def _hud(elements=None, **kw):
    from PySide6.QtWidgets import QApplication
    from coach_lmu.ui.overlay import ELEMENTS, Overlay, OverlaySettings
    app = QApplication.instance() or QApplication([])
    o = Overlay(OverlaySettings(elements=list(elements or ELEMENTS), **kw))
    o.app = app
    return o


def test_new_elements_show_their_numbers_without_cutting_them(themed, monkeypatch):  # noqa: F811
    from coach_lmu.ui.overlay import HudElement
    from PySide6.QtCore import Qt
    seen, cut, real = [], [], HudElement.text

    def spy(p, box, text, size, *a, **k):
        real(p, box, text, size, *a, **k)
        seen.append(text)
        if p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, int(box.width())) != text:
            cut.append(text)
    o = _hud(["tyres", "fuel", "laps", "sectors", "speed"])
    monkeypatch.setattr(HudElement, "text", staticmethod(spy))
    for e in o.elements.values():                           # nothing known yet: no error, no invented number
        e.grab()
    assert not any(c.isdigit() for t in seen for c in t if "Settore" not in t)
    o.set_tyres(TYRES)
    o.set_race(INFO)
    o.show_state(_state(gear=4, laps=LAPS, best_lap=85.204, sector=1, sectors=(-0.12, 0.31, 0.05)))
    for k in ("tyres", "fuel", "laps", "sectors", "speed"):
        o.elements[k].grab()
    assert {"Gomme, ottimale 92°", "91°", "24,6", "58,4% · 2,37/giro", "1:25,204", "migliore", "+1,11", "non valido", "box",
            "−0,12", "4", "200"} <= set(seen)
    assert not cut
    o.close()


def test_default_places_do_not_overlap_on_a_full_hd_screen():
    from PySide6.QtCore import QRect
    o = _hud()
    boxes = {}
    for k, e in o.elements.items():
        (w, h), m = e.base, 22
        boxes[k] = QRect(m + int((1920 - w - 2 * m) * e.anchor[0]), m + int((1080 - h - 2 * m) * e.anchor[1]), w, h)
    names = list(boxes)
    assert not [(a, b) for i, a in enumerate(names) for b in names[i + 1:] if boxes[a].intersects(boxes[b])]
    o.close()


def test_profiles_keep_their_own_boxes_and_survive_a_restart(tmp_path):
    from coach_lmu.ui.overlay import RACE_ELEMENTS, OverlaySettings
    p, s = tmp_path / "o.json", OverlaySettings(positions={"delta": [1, 2]})
    s.use_profile("race")
    assert s.elements == RACE_ELEMENTS and s.positions == {"delta": [1, 2]}
    s.elements, s.positions["delta"], s.opacities = ["delta", "tyres"], [9, 9], {"tyres": 0.4}
    s.use_profile("training")
    assert s.elements == ["delta", "next", "count"] and s.positions == {"delta": [1, 2]} and s.opacities == {}
    s.save(p)
    back = OverlaySettings.load(p, OverlaySettings())
    assert back == s
    back.use_profile("race")
    assert (back.elements, back.positions, back.opacity_of("tyres"), back.opacity_of("delta")) == (
        ["delta", "tyres"], {"delta": [9, 9]}, 0.4, 0.85)
    p.write_text('{"profile": "gone", "profiles": {"race": {"elements": ["x", "map"]}, "y": {}}, "opacities": {"x": 1}}')
    odd = OverlaySettings.load(p, OverlaySettings())
    assert odd.profile == "training" and odd.profiles["race"]["elements"] == ["map"] and odd.opacities == {}


def test_settings_page_drives_boxes_profiles_and_corners(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication
    from coach_lmu.ui.overlay import Overlay, OverlaySettings
    from coach_lmu.ui.pages import SettingsPage
    from coach_lmu.ui.track_page import Controls, HudBoxes
    _app = QApplication.instance() or QApplication([])
    s = OverlaySettings()
    page, boxes, o = SettingsPage(s), HudBoxes(s), Overlay(s)
    page.changed.connect(o.apply_settings)
    boxes.changed.connect(page.sync)
    page.element_opacity["delta"][0].setValue(40)
    assert s.opacities == {"delta": 0.4} and o.elements["delta"].windowOpacity() == pytest.approx(0.4, abs=0.01)
    assert not page.element_opacity["tyres"][0].isVisibleTo(page) and page.element_opacity["delta"][0].isVisibleTo(page)
    boxes.profile.buttons["race"].click()
    assert boxes.switches["tyres"].isChecked() and not boxes.switches["next"].isChecked()
    assert page.element_opacity["tyres"][0].isVisibleTo(page) and "Gara" in page.profile_note.text()
    assert set(boxes.preview.boxes()) == {*s.elements, "wall"}
    page.opacity.setValue(70)
    assert s.opacities == {} and page.element_opacity["delta"][0].value() == 70
    Controls(s).switches["beep_gas"].click()
    page.beep_where.buttons["custom"].click()
    assert "dopo la prima sessione" in page.corner_note.text()
    page.set_corners("pista|1", "Pista", [(1, "Curva 1"), (2, "Curva 2")])
    page.corner_chips[2].click()
    assert s.beep_gas and s.beep_where == "custom" and s.beep_corners == {"pista|1": [2]}
    json.dumps(s.__dict__)
    o.close()


def test_pit_wall_box_is_set_like_the_others_and_apart_from_the_voice(tmp_path):
    from PySide6.QtWidgets import QApplication
    from coach_lmu.ui.overlay import Overlay, OverlaySettings
    from coach_lmu.ui.pages import SettingsPage
    from coach_lmu.ui.track_page import HudBoxes
    _app = QApplication.instance() or QApplication([])
    s = OverlaySettings()
    page, boxes, o = SettingsPage(s), HudBoxes(s), Overlay(s)
    page.changed.connect(o.apply_settings)
    boxes.changed.connect(o.apply_settings)
    o.set_locked(False)                                      # arranging the HUD, without a race
    o.show()
    wall = o.elements["wall"]
    assert wall.isVisible()
    page.element_opacity["wall"][0].setValue(50)
    assert wall.windowOpacity() == pytest.approx(0.5, abs=0.01) and "wall" not in s.elements
    wall.moved.emit("wall", 30, 40)
    page.pit_wall.buttons["off"].click()                     # no voice, the box stays
    assert wall.isVisible() and s.wall_on and s.positions["wall"] == [30, 40]
    boxes.switches["wall"].click()
    assert not wall.isVisible() and not s.wall_on
    s.save(tmp_path / "o.json")
    assert not OverlaySettings.load(tmp_path / "o.json", OverlaySettings()).wall_box
    (tmp_path / "old.json").write_text('{"pit_wall": false}')
    assert not OverlaySettings.load(tmp_path / "old.json", OverlaySettings()).wall_box
    o.close()


def test_live_beep_settings_reach_the_tracker():
    from PySide6.QtWidgets import QApplication
    from types import SimpleNamespace as N
    from coach_lmu.ui.audio import NullAudio
    from coach_lmu.ui.live_app import LiveController
    from coach_lmu.live_pipeline import LiveUpdate
    from coach_lmu.ui.overlay import OverlaySettings
    _app = QApplication.instance() or QApplication([])
    t = LiveTracker(dict(HUD), MCFG)
    s = OverlaySettings(beep_brake=False, beep_gas=True, beep_where="custom", beep_corners={"p|1": [3]})
    ctl = LiveController(N(cfg={"hud": dict(HUD)}, worker=N(coach=N(), race_coach=N(), tracker=t)), None, None, NullAudio(), s, None)
    assert (t.beep_kinds, t.beep_where, t.beep_custom) == ({"gas"}, "custom", {"p|1": [3]})
    ctl.on_update(LiveUpdate(None, beeps=[Beep(3, 1.0, 1.0, 0, "gas")]))
    assert ctl.audio.beeps == ["gas"]
