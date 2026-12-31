"""Endurance plan and lift and coast (ADR-0026)."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from coach_lmu.coaching import strategy_it as T
from coach_lmu.config import load_defaults
from coach_lmu.core import lico as K
from coach_lmu.core.analysis import analyze
from coach_lmu.core.strategy import Driver, Race, in_the_wet, lico, parse_drivers, plan
from coach_lmu.sources.base import CAR_FIELDS, WHEEL_FIELDS, CarState, SessionInfo, TelemetrySample
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource

CFG = load_defaults()
MUSTANG = Race(lap_s=85.9, fuel_l=2.39, energy_pct=2.36, tank_l=103.0)     # measured on real laps


# --------------------------------------------------------------------------- the plan


def test_what_ends_first_decides_the_stint():
    assert MUSTANG.energy_limits and MUSTANG.stint_laps == 41                # 42.4 laps of energy, one kept
    assert "l'energia virtuale: dura 42,4 giri" in T.limit_text(MUSTANG)
    assert replace(MUSTANG, energy_pct=0).stint_laps == 42                   # 43.1 of fuel


@pytest.mark.parametrize("kw", [dict(lap_s=85.9, fuel_l=2.39, energy_pct=2.36, tank_l=103), dict(lap_s=210, fuel_l=9, tank_l=75), {}])
def test_every_race_length_adds_up(kw):
    for h in range(1, 193, 3):
        r = Race(hours=h / 8, **kw)
        p = plan(r)
        assert sum(s.laps for s in p.stints) == p.laps
        assert all(1 <= s.laps <= r.stint_laps for s in p.stints)
        assert r.hours * 3600 - r.stop_s - r.lap_s <= p.time_s <= r.hours * 3600 + r.lap_s + 1
        for a, b in zip(p.stints, p.stints[1:]):
            assert b.begin - a.end == pytest.approx(r.stop_s + r.refuel_s * b.add) and b.first == a.first + a.laps
            lo, hi = a.window
            assert lo <= a.first + a.laps - 1 <= hi                          # the planned stop is inside its window


def test_a_stop_in_the_window_adds_none():
    r = Race(hours=6)
    p = plan(r)
    lo, hi = p.stints[0].window
    after = lambda stop: -(-(p.laps - stop) // r.stint_laps)                 # stints needed after stopping there
    assert after(lo) == p.stops and after(lo - 1) == p.stops + 1 and hi == r.stint_laps


def test_no_plan_when_a_lap_does_not_fit():
    assert plan(Race(fuel_l=30, tank_l=40)) is None


def test_drivers():
    assert parse_drivers("Anna 0-3, 5-6,5\n\n Luca \nZoe (2-4)") == [
        Driver("Anna", ((0.0, 3.0), (5.0, 6.5))), Driver("Luca"), Driver("Zoe", ((2.0, 4.0),))]
    p = plan(replace(MUSTANG, hours=6.0, drivers="Anna 0-2\nLuca\nZoe"))
    who = [s.driver for s in p.stints]
    assert who[0] == "Anna" and "Anna" not in who[2:] and all(a != b for a, b in zip(who, who[1:]))
    assert [s.driver for s in plan(replace(MUSTANG, hours=6.0, double=True)).stints] == [
        "Pilota 1", "Pilota 1", "Pilota 2", "Pilota 2", "Pilota 3", "Pilota 3"]
    p = plan(replace(MUSTANG, hours=2.0, drivers="Anna 0-1"))
    assert p.stints[-1].driver is None and "nessuno libero" in T.rows(MUSTANG, p)[-1]


def test_fuel_only_then_fuel_and_tyres():
    """Eight hours, four drivers with two stints each: new tyres every other stop, when the driver changes."""
    r = Race(hours=8.0, lap_s=86.3, fuel_l=2.41, energy_pct=2.38, tank_l=103.0, stop_s=45.0, refuel_s=40.0, reserve_laps=0.2,
             tyre_s=12.0, drivers="A\nB\nC\nD", double=True)
    p = plan(r)
    assert [s.tyres for s in p.stints] == [False, False, True, False, True, False, True, False]
    assert [s.driver for s in p.stints] == list("AABBCCDD")
    for i, (a, b) in enumerate(zip(p.stints, p.stints[1:]), 1):
        assert b.begin - a.end == pytest.approx(45.0 + (12.0 if i % 2 == 0 else 0.0) + 40.0 * b.add)
        assert b.tyres == (b.driver != a.driver)
    assert "gomme" not in T.rows(r, p)[1][4] and T.rows(r, p)[2][4].endswith("e gomme")
    assert "una sosta sì e una no" in T.stop_kinds(r) and "12 s in più" in T.stop_kinds(r)
    assert "non è ancora scritto" in T.stop_kinds(replace(r, tyre_s=0.0))
    assert not any(s.tyres for s in plan(replace(r, tyre_every=0.0)).stints)
    assert all(s.tyres for s in plan(replace(r, tyre_every=1.0)).stints[1:])
    assert plan(replace(r, tyre_s=0.0)).time_s < p.time_s or plan(replace(r, tyre_s=0.0)).laps >= p.laps
    old = {k: v for k, v in r.as_dict().items() if not k.startswith("tyre")}       # a plan saved before
    assert (Race.load(old).tyre_s, Race.load(old).tyre_every) == (0.0, 2.0)


def test_the_start_can_be_written_with_a_dot():
    assert T.clock(3600, "13.00") == T.clock(3600, "13:00") == "14:00"


# --------------------------------------------------------------------------- is it worth it?


def verdict(**kw):
    r = replace(MUSTANG, **kw)
    return r, lico(r, plan(r), CFG["strategy"]["min_gain_s"])


def test_lico_pays_only_when_it_takes_a_stop_away():
    r, a = verdict(hours=2.1)                                                # 87 laps: the last stint is 5 laps
    assert a.kind == "yes" and a.stops == 2 and 0.05 < a.need < 0.065
    # do it: with that consumption one stop is enough
    saved = plan(replace(r, fuel_l=r.fuel_l * (1 - a.need) - 1e-6, energy_pct=r.energy_pct * (1 - a.need) - 1e-6))
    assert saved.stops == 1
    assert verdict(hours=2.1, lico_cost_s=a.break_even_s + 0.01)[1].kind == "costs"
    assert verdict(hours=2.1, lico_save_pct=2.0)[1].kind == "too_far"
    assert verdict(hours=6.0)[1].kind == "too_far"                           # the last stint is full: 17 % to save
    assert verdict(hours=0.5)[1].kind == "no_stops"


def test_texts_say_what_to_do_and_what_is_a_guess():
    for kw in (dict(hours=2.1), dict(hours=2.1, lico_cost_s=3.0), dict(hours=6.0), dict(hours=0.5)):
        r, a = verdict(**kw)
        head, why = T.lico_text(r, a, False)
        assert head.startswith("Lico") and ("esempio" in why) == (a.kind != "no_stops") and "esempio" not in T.lico_text(r, a, True)[1]
    r = replace(MUSTANG, hours=2.1, start="22:30")
    p = plan(r)
    text = T.shared("Mustang", r, p, plan(in_the_wet(r)), lico(r, p, 5.0), True)
    assert "1. Pilota 1 · 22:30 - 23:29" in text and "Lico: sì" in text and "Se piove" in text and "00:3" in text


# --------------------------------------------------------------------------- measured on track


def _car(fuel, energy, t):
    values = dict.fromkeys(CAR_FIELDS, 0.0) | {"fuel": fuel, "virtual_energy": energy}
    return CarState(t, tuple(values.values()), (0.0,) * (4 * len(WHEEL_FIELDS)))


def with_fuel(events, use, lift=lambda lap: False, zones=()):
    """Add fuel and energy at 10 Hz (``use(lap)`` = litres per lap) and lift before the brakes on the laps that ``lift``."""
    out, left, lap, k, d = [], 100.0, None, 0, 0.0
    for e in events:
        if isinstance(e, TelemetrySample):
            if e.lap_number != lap:
                lap, d = e.lap_number, 0.0
            d += e.speed * 0.01
            if lift(lap) and e.brake < 0.05 and any(a <= d <= b for a, b in zones):
                e = replace(e, throttle=0.0)
            left -= use(lap) / 6550                                          # about 65.5 s per lap
            if k % 10 == 0:
                out.append(_car(left, left / 100, e.elapsed_time))
            k += 1
        out.append(e)
    return out


@pytest.fixture(scope="module")
def outing():
    laps = ("out", *["flying"] * 8)
    src = SyntheticSource(SyntheticScenario(laps=laps))
    ka = analyze(src.events, CFG).keys[0]
    zones = [(m.brake_point - 60, m.brake_point) for m in ka.laps[1].metrics if m.brake_point][:4]
    first = ka.laps[1].raw.lap_number
    is_lico = lambda lap: lap >= first + 4
    return with_fuel(src.events, lambda lap: 2.1 if is_lico(lap) else 2.4, is_lico, zones)


def test_consumption_lap_by_lap(outing):
    uses, most = K.use_by_lap(outing)
    laps = sorted(uses)
    assert most == pytest.approx(100.0, abs=0.01)
    assert uses[laps[2]].fuel_l == pytest.approx(2.4, abs=0.03) and uses[laps[-2]].fuel_l == pytest.approx(2.1, abs=0.03)
    assert uses[laps[2]].energy == pytest.approx(0.024, abs=0.0004)
    info = next(e for e in outing if isinstance(e, SessionInfo))
    t = next(e for e in outing if isinstance(e, TelemetrySample))
    ev = [info]
    for lap, fuel in ((1, (50, 48)), (2, (47.9, 90)), (3, (89.9, 88))):       # refuelled on lap 2
        for f in fuel:
            ev += [replace(t, lap_number=lap), _car(f, 0.0, 0.0)]
    ev.append(replace(t, lap_number=4))
    assert sorted(lap for _, lap in K.use_by_lap(ev)[0]) == [1, 3]


def test_lico_laps_are_recognised_and_measured(outing):
    ka = analyze(outing, CFG).keys[0]
    laps = [lap.trace for lap in ka.valid_laps]
    normal, saving, _ = K.split(laps, ka.corners, CFG["lico"])
    first = ka.laps[1].raw.lap_number
    assert saving and all(t.meta["lap_number"] >= first + 4 for t in saving) and len(normal) == 4
    slow = {id(t) for t in saving}
    late = [replace(t, t=t.t + 0.3 * np.linspace(0, 1, len(t.t)), lap_time=t.lap_time + 0.3) if id(t) in slow else t for t in laps]
    uses, most = K.use_by_lap(outing)
    m = K.measure([(late, uses, most)], ka.corners, CFG["lico"])
    assert m.fuel_l == pytest.approx(2.4, abs=0.03) and m.laps == 4          # its own laps with lico do not change the usual use
    assert m.lico.save == pytest.approx(0.125, abs=0.015) and m.lico.cost_s == pytest.approx(0.3, abs=0.25)
    assert len(m.lico.corners) == 4 and all(40 < c.metres < 80 for c in m.lico.corners)
    assert "Dove costa meno" in T.lico_measured(m)


def test_ordinary_laps_are_not_lico():
    ka = analyze(SyntheticSource(SyntheticScenario(laps=("out", *["flying"] * 6), brake_sd_m=6.0)).events, CFG).keys[0]
    assert K.split([lap.trace for lap in ka.valid_laps], ka.corners, CFG["lico"])[1] == []


# --------------------------------------------------------------------------- the page

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from coach_lmu import engineer as E  # noqa: E402
from coach_lmu import strategy as S  # noqa: E402
from coach_lmu.cli import _analyze_session  # noqa: E402
from coach_lmu.storage import paths  # noqa: E402
from coach_lmu.storage.db import Database  # noqa: E402
from coach_lmu.storage.recording import RecordingWriter  # noqa: E402
from test_gui import _wait, _window, app  # noqa: E402,F401


def test_the_page_from_recording_to_plan(app, outing):
    paths.ensure_dirs()
    path = paths.recordings_dir() / "session-x.clmu"
    w = RecordingWriter(path, {"app": "test"}, 1.0)
    for e in outing:
        w.write(e)
    w.close()
    win = _window()
    win.show()
    win.go(7)                                                                # no session yet: examples, still a plan
    assert _wait(app, lambda: not win.busy)
    s = win.strategy
    assert "esempi" in s.source.text() and s.table.rowCount() == 6
    assert _analyze_session(str(path)) is not None
    win.go(7)
    assert _wait(app, lambda: not win.busy)
    assert s.race.fuel_l == pytest.approx(2.4, abs=0.03) and s.race.energy_pct == pytest.approx(2.4, abs=0.04)
    assert "Misurati" in s.source.text() or "misurati" in s.source.text()
    assert "Misurato su" in s.lico_note.text()
    s.boxes["hours"].setValue(2.0)
    n = s.table.rowCount()
    s.boxes["fuel_l"].setValue(5.0)                                          # typed by the driver: kept
    s.drivers.setPlainText("Anna\nLuca")
    assert s.table.rowCount() > n and "valore a mano" in s.source.text()
    s.copy_btn.click()
    assert "PIANO GARA" in app.clipboard().text() and "Anna" in app.clipboard().text()
    assert _wait(app, lambda: S.saved()[0].fuel_l == 5.0, timeout=5)
    again = _window()
    again.go(7)
    assert _wait(app, lambda: not again.busy)
    assert again.strategy.race.fuel_l == 5.0 and again.strategy.race.drivers == "Anna\nLuca"
    again.strategy.reset_btn.click()
    assert again.strategy.race.fuel_l == pytest.approx(2.4, abs=0.03) and again.strategy.race.hours == 2.0
    again.strategy.boxes["fuel_l"].setValue(30.0)
    again.strategy.boxes["tank_l"].setValue(20.0)
    assert not again.strategy.stint_card.isVisibleTo(again.strategy)         # impossible numbers: said, not crashed
    db = Database(paths.database_path())
    assert E.load(db, CFG).report.laps == 4                                  # the engineer looks at the other laps
    db.close()


def test_lap_times_are_read_and_written_with_minutes(app):
    assert [T.seconds(x) for x in ("1:26,3", "1:26.3", "1.26.3", "86,3", "86.3", "86", "1:26", "1:5,2")] == [
        86.3, 86.3, 86.3, 86.3, 86.3, 86.0, 86.0, 65.2]
    assert [T.seconds(x) for x in ("", "1:", "1:75", "abc")] == [None] * 4
    assert (T.laptime(86.3), T.laptime(119.96), T.laptime(0)) == ("1:26,3", "2:00,0", "0:00,0")
    s = _window().strategy
    box = s.boxes["lap_s"]
    for typed, shown, value in (("1:27,5", "1:27,5", 87.5), ("88,2", "1:28,2", 88.2), ("1:", "1:28,2", 88.2)):
        box.lineEdit().setText(typed)
        box.interpretText()
        assert box.value() == pytest.approx(value) and s.race.lap_s == pytest.approx(value)
        assert box.textFromValue(box.value()) == shown
    each = next(iter(s.each_boxes.values()))[2]
    each.setValue(87.0)
    assert each.text() == "1:27,0"
