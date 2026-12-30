"""What a stop costs, measured on the driver's passages through the pit lane (ADR-0030), and the recordings offered again."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from coach_lmu import recovery, strategy
from coach_lmu.coaching import strategy_it as T
from coach_lmu.config import load_defaults
from coach_lmu.core.analysis import analyze
from coach_lmu.core.pitstop import Stops, measure_stops, passages
from coach_lmu.core.strategy import Race, plan
from coach_lmu.sources.base import WHEEL_FIELDS, ScoringSample, SessionInfo, TelemetrySample
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
from test_regressions import record
from test_strategy import _car

CFG = load_defaults()["strategy"]
RACE = Race(hours=8.0, lap_s=86.4, fuel_l=2.41, energy_pct=2.38, tank_l=103.0, stop_s=0.0, refuel_s=52.0, reserve_laps=0.1)


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_LMU_DATA_DIR", str(tmp_path))


@pytest.fixture(scope="module")
def clean():
    events = SyntheticSource(SyntheticScenario(laps=("out", *["flying"] * 4))).events
    return events, [lap.trace for lap in analyze(events, load_defaults()).keys[0].valid_laps]


def visit(events, trace, still=0.0, fuel=0.0, energy=0.0, lane_kmh=60.0, garage=False, leave=True, tyres=False):
    """The laps of ``events``, then one that goes through a pit lane from 400 m before the line to 400 m after it, at a
    known speed, standing at the line for ``still`` seconds while ``fuel`` l/s and ``energy`` 1/s go in for 20 s."""
    tel = [e for e in events if isinstance(e, TelemetrySample)][-1]
    row = [e for e in events if isinstance(e, ScoringSample)][-1]
    info = next(e for e in events if isinstance(e, SessionInfo))
    size, out, t = info.track_length, [info], 5000.0
    d, end, stood, f, en = size - 1500.0, size + 1500.0, 0.0, 20.0, 0.2
    k = 0
    while d < end:
        lane = size - 400 <= d < size + 400
        at_box = lane and d >= size and stood < still
        if at_box:
            v, stood = 0.0, stood + 0.01
            if stood < 20.0:
                f, en = f + fuel * 0.01, en + energy * 0.01
        else:
            v = lane_kmh / 3.6 if lane else 1 / ((trace.time_at(d % size + 1) - trace.time_at(d % size)) or 1) if d % size < size - 2 else 50.0
        if at_box and not leave and stood > 25:
            break
        if k % 20 == 0:
            out.append(replace(row, current_et=t, lap_dist=d % size, total_laps=5 + int(d >= size), in_pits=lane,
                               pit_state=4 if at_box else 0, in_garage=garage and at_box))
        out.append(replace(tel, elapsed_time=t, vel_x=0.0, vel_y=0.0, vel_z=-v))
        if k % 10 == 0:
            c = _car(f, en, t)
            left = 1.0 if tyres and stood > 22 else 0.8
            out.append(replace(c, wheels=tuple(left if i % len(WHEEL_FIELDS) == WHEEL_FIELDS.index("wear") else 0.0
                                               for i in range(len(c.wheels)))))
        d, t, k = d + v * 0.01, t + 0.01, k + 1
    return out


def _lost(trace, still=0.0):
    size = trace.d[-1]
    return 800 / (60 / 3.6) - (trace.lap_time - trace.time_at(size - 400) + trace.time_at(400.0)) + still


def test_a_whole_stop(clean):
    events, laps = clean
    ps = passages(visit(events, laps[0], still=30.0, fuel=4.0, energy=0.025), CFG)
    s = measure_stops(ps, ps[0].car, ps[0].track, laps, CFG)
    assert (s.complete, s.through, s.fills) == (1, 0, 1)
    assert s.lost_s == pytest.approx(_lost(laps[0], 10.0), abs=1.0)            # 10 s standing without filling
    assert s.fuel_l_s == pytest.approx(4.0, rel=0.03) and s.energy_s == pytest.approx(0.025, rel=0.03)
    assert s.refuel_s(103.0, 0.0234, 0.0238) == pytest.approx(40.0, rel=0.03)  # the energy is slower and it is what ends first


def test_the_time_for_the_tyres_is_kept_apart(clean):
    events, laps = clean
    fuel = passages(visit(events, laps[0], 30.0, 4.0, 0.025), CFG)
    both = passages(visit(events, laps[0], 42.0, 4.0, 0.025, tyres=True), CFG)
    assert [p.tyres for p in fuel + both] == [False, True]
    s = measure_stops(fuel + both, fuel[0].car, fuel[0].track, laps, CFG)
    assert s.tyre_s == pytest.approx(12.0, abs=0.5) and s.lost_s == pytest.approx(_lost(laps[0], 10.0), abs=1.0)
    assert strategy.with_stops(RACE, s).tyre_s == 12.0 and "cambio gomme perdi altri 12 s" in T.stop_text(RACE, s)
    alone = measure_stops(both, fuel[0].car, fuel[0].track, laps, CFG)          # nothing to compare it with
    assert alone.lost_s == alone.tyre_s == 0 and alone.tyre_stops == 1


def test_a_drive_through_and_an_unfinished_stop_complete_each_other(clean):
    events, laps = clean
    ps = passages(visit(events, laps[0]), CFG) + passages(visit(events, laps[0], 60.0, 4.0, 0.025, leave=False), CFG)
    s = measure_stops(ps, ps[0].car, ps[0].track, laps, CFG)
    assert (s.complete, s.through, s.fills) == (0, 1, 1)
    assert s.lost_s == pytest.approx(_lost(laps[0]), abs=1.0)
    text = T.stop_text(RACE, s)
    assert "1 passaggio" in text and "40 s" in text and "ancora da misurare" in text


def test_what_is_not_a_stop(clean):
    events, laps = clean
    out = passages(visit(events, laps[0], 30.0, 4.0, 0.025, garage=True), CFG)
    assert out == []                                                          # filled from the menu, in the garage
    ps = passages(visit(events, laps[0], still=300.0, fuel=4.0), CFG)         # a break with the car at the box
    s = measure_stops(ps, ps[0].car, ps[0].track, laps, CFG)
    assert s.lost_s == 0 and s.fuel_l_s > 0
    assert passages(events, CFG) == [] or all(p.time_s == 0 for p in passages(events, CFG))
    assert measure_stops([], "a", "b", laps, CFG) is None


def test_zero_seconds_are_corrected_or_at_least_said():
    assert "è 0 s" in T.stop_warning(RACE, CFG["stop_min_s"]) and not T.stop_warning(replace(RACE, stop_s=30.0), CFG["stop_min_s"])
    s = Stops(32.0, 0, 1, 3.99, 0.025, 1)
    r = strategy.with_stops(RACE, s)
    assert (r.stop_s, r.refuel_s) == (32.0, 40.0)
    assert plan(RACE).stops == 8 and plan(r).stops == 7
    assert strategy.with_stops(replace(RACE, stop_s=45.0), s).stop_s == 45.0  # only a minimum
    assert strategy.with_stops(replace(RACE, stop_s=45.0), replace(s, complete=2)).stop_s == 32.0
    assert strategy.with_stops(RACE, None) == RACE


def test_the_page_measures_by_itself_and_respects_what_is_typed(clean, qt_app):
    from coach_lmu.cli import _analyze_session
    from coach_lmu.storage import paths
    from coach_lmu.storage.db import Database
    from test_gui import _wait, _window
    from test_strategy import with_fuel
    events, laps = clean
    paths.ensure_dirs()
    strategy.save(RACE, "")
    assert _analyze_session(str(record("laps", with_fuel(events, lambda lap: 2.4)))) is not None
    _analyze_session(str(record("stop", visit(events, laps[0], 30.0, 4.0, 0.025))))
    w = _window()
    w.show()
    assert w.strategy.warning.isVisibleTo(w.strategy) and "esempi" in w.strategy.stop_note.text()
    w.go(7)
    assert _wait(qt_app, lambda: not w.busy)
    s = w.strategy
    assert "1 tua sosta" in s.stop_note.text() and not s.warning.isVisibleTo(s)
    assert s.race.stop_s == pytest.approx(_lost(laps[0], 10.0), abs=1.5) and s.race.refuel_s == pytest.approx(40, abs=2)
    s.boxes["stop_s"].setValue(5)
    assert s.warning.isVisibleTo(s) and s.by_hand == s.view.key_id
    w.go(7)
    assert _wait(qt_app, lambda: not w.busy) and s.race.stop_s == 5
    s.reset_btn.click()
    assert s.race.stop_s > 15
    db = Database(paths.database_path())
    assert all(r["stops"] is not None for r in db.sessions())                 # read once
    db.close()
    w.close()


# --------------------------------------------------------------------------- recordings marked as seen by mistake


def test_what_an_old_version_marked_as_seen_is_offered_once_more():
    from coach_lmu.storage import paths
    ev = SyntheticSource(SyntheticScenario(laps=("out", "flying", "flying"))).events
    good = record("20261229-161503", ev)
    empty = record("empty", ev[:200])
    recovery._seen_file().write_text(json.dumps([good.name, empty.name, "gone.clmu"]), encoding="utf-8")       # 0.19.0
    assert [x.path.name for x in recovery.find()] == [good.name]
    assert [x.path.name for x in recovery.find()] == [good.name]              # until the driver decides
    recovery.ignore([good.name])
    assert recovery.find() == [] and good.exists() and empty.exists()
    assert set(json.loads((paths.data_dir() / "recordings-seen.json").read_text())["seen"]) == {good.name, empty.name}
