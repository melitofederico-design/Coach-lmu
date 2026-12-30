"""Race mode and traffic messages (ADR-0016)."""

from __future__ import annotations

import math
from dataclasses import replace

import pytest

from coach_lmu.coaching.race_coach import RaceCoach
from coach_lmu.config import load_defaults
from coach_lmu.core.race import RaceTracker, crossings_until
from coach_lmu.live_pipeline import LiveSession
from coach_lmu.sources.base import (RaceCar, RaceFrame, ScoringSample, SessionInfo, SourceState, SourceStatus,
                                    TelemetrySample, TelemetrySource)
from coach_lmu.sources.lmu_native import LmuNativeSource
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
from lmu_fake import AI_ID, PLAYER_ID, FakeLmu

CFG = load_defaults()
L = 4000.0


def car(i=1, player=False, vclass="GT3", place=1, laps=0, d=0.0, speed=50.0, last=-1.0, best=-1.0, pits=False,
        behind=0.0, lb=0, ahead=500.0, left=0.0):
    return RaceCar(i, player, vclass, place, laps, d, speed, last, best, pits, behind, lb, ahead, left)


def frame(et, cars, fuel=50.0, energy=0.5, left=3600.0, max_laps=None, session=10):
    return RaceFrame(et, left, max_laps, session, 5, L, fuel, 100.0, energy, tuple(cars))


def race(laps, per_lap=2.5, per_lap_e=0.04, pace=100.0, total=1000.0, fuel=50.0, refill_at=None, max_laps=None):
    """Drive ``laps`` laps at 1 Hz; returns the last info."""
    tr, info, stock = RaceTracker(CFG["race"]), None, fuel
    for et in range(int(laps * pace) + 1):
        n, frac = divmod(et / pace, 1.0)
        if refill_at is not None and et == refill_at * pace + 50:
            stock += 30.0
        me = car(1, True, place=2, laps=int(n), d=frac * L, last=pace if n else -1.0, behind=4.0)
        lead = car(2, place=1, laps=int(n), d=frac * L, last=pace - 0.5 if n else -1.0)
        info = tr.update(frame(et, [me, lead], stock - per_lap * et / pace, 0.9 - per_lap_e * et / pace,
                               total - et, max_laps))
    return info


def test_crossings():
    assert crossings_until(0.0, 30.0, 100.0) == 1
    assert crossings_until(30.0, 30.0, 100.0) == 1 and crossings_until(31.0, 30.0, 100.0) == 2
    assert crossings_until(231.0, 30.0, 100.0) == 4


def test_fuel_and_energy_to_the_finish():
    i = race(4.25)
    assert i.fuel.per_lap == pytest.approx(2.5, abs=1e-6) and i.fuel.laps == pytest.approx(i.fuel.left / 2.5)
    assert i.energy.per_lap == pytest.approx(4.0)
    assert i.limit is (i.energy if i.energy.laps < i.fuel.laps else i.fuel)
    # 575 s left: the leader (99.5 s laps) crosses at 572.1 s, still in time, so he drives one more lap to 671.6 s;
    # you cross at 75, 175 ... 675 s: 7 times, with 0.25 of this lap already done
    assert i.laps_to_go == pytest.approx(6.75)
    assert i.fuel.spare == pytest.approx(i.fuel.left - 2.5 * 6.75)
    assert (i.place, i.of) == (2, 2) and i.behind is None
    assert i.ahead.gap_s == 4.0 and i.ahead.pace_diff == pytest.approx(-0.5)


def test_no_estimate_before_two_laps_and_refill_is_ignored():
    assert race(1.5).fuel.laps is None
    assert race(5.2, refill_at=2).fuel.per_lap == pytest.approx(2.5)


def test_race_by_laps():
    assert race(4.25, max_laps=10, total=1e6).laps_to_go == pytest.approx(5.75)


def test_practice_has_no_finish():
    tr = RaceTracker(CFG["race"])
    i = tr.update(frame(0, [car(1, True)], session=1, energy=0.0))
    assert not i.race and i.laps_to_go is None and i.energy is None and i.ahead is None


def test_fuel_warning_once_and_only_if_it_does_not_last():
    c = RaceCoach(CFG["race"], CFG["traffic"])
    base = race(4.25)
    from coach_lmu.core.race import Stock
    low = lambda laps, spare: replace(base, energy=None, fuel=Stock(laps * 2.5, 2.5, laps, spare))
    assert c.fuel_warning(low(3.5, 1.0)) is None
    assert c.fuel_warning(low(3.4, -5.0)) == "Carburante per 3 giri."
    assert c.fuel_warning(low(3.1, -5.0)) is None
    assert c.fuel_warning(low(1.9, -5.0)) == "Carburante per un giro."
    c.fuel_warning(low(20, -5.0))
    assert c.fuel_warning(low(3.4, -5.0)) == "Carburante per 3 giri."


def test_faster_class_from_behind():
    c = RaceCoach(CFG["race"], CFG["traffic"])
    said = []
    for k in range(60):
        et = k * 0.2
        me = car(1, True, best=110.0, d=1000.0 + 50 * et)
        hyper = car(2, vclass="Hyper", best=95.0, speed=70.0, d=1000.0 - 400 + 70 * et)
        same = car(3, best=109.0, speed=60.0, d=1000.0 - 100 + 60 * et)
        text = c.traffic(frame(et, [me, hyper, same]), True, braking=k < 55)
        if text:
            said.append((k, text))
    assert said == [(55, "Hypercar dietro, 3 secondi")]          # not under braking, once, never your own class


@pytest.mark.parametrize("left,word", [(2.5, "auto a sinistra"), (-2.5, "auto a destra")])
def test_car_alongside(left, word):
    def run(mode):
        c, said = RaceCoach(CFG["race"], CFG["traffic"], mode), []
        for k in range(40):
            other = car(2, ahead=-10.0 + k * 1.0, left=left)
            t = c.traffic(frame(k * 0.2, [car(1, True, ahead=0.0), other]), True, True)
            if t:
                said.append(t)
        return said
    assert run("all") == [word, "libero"]
    assert run("classes") == []


def test_native_source_reads_the_field():
    """Positions in the player's frame for any heading: 3 m to the left and 2 m ahead stay so."""
    game = FakeLmu()
    info = next(e for e in SyntheticSource(SyntheticScenario()).events if isinstance(e, SessionInfo))
    game.write_session(info)
    si, rows = game.obj.scoring.scoringInfo, game.obj.scoring.vehScoringInfo
    si.mSession, si.mGamePhase, si.mEndET, si.mMaxLaps, si.mNumVehicles = 10, 5, 3600.0, 2147483647, 3
    game.player_telem.mFuel, game.player_telem.mFuelCapacity, game.player_telem.mVirtualEnergy = 40.0, 100.0, 0.75
    me, other = rows[2], rows[0]
    me.mNumPitstops = 2
    other.mVehicleClass, other.mPlace, other.mLocalVel.z = b"Hyper", 1, -60.0
    src = LmuNativeSource(open_view=game.view, open_waiter=None, monotonic=lambda: 0.0, race=True)
    src.open()
    src.read()
    for k, a in enumerate((0.0, 0.7, 2.0, -1.8)):
        cs, sn = math.cos(a), math.sin(a)
        # columns = the car's left (+x), up and rear (+z) in the world
        me.mOri[0].x, me.mOri[0].z, me.mOri[1].y, me.mOri[2].x, me.mOri[2].z = cs, sn, 1.0, -sn, cs
        me.mPos.x, me.mPos.z = 100.0, 200.0
        lx, lz = 3.0, -2.0
        other.mPos.x, other.mPos.z = 100.0 + cs * lx + sn * lz, 200.0 - sn * lx + cs * lz
        si.mCurrentET = 600.0 + k
        game.player_telem.mElapsedTime = 600.0 + k
        f = next(e for e in src.read() if isinstance(e, RaceFrame))
        o = next(c for c in f.cars if c.car == AI_ID)
        assert (o.left_m, o.ahead_m) == (pytest.approx(3.0), pytest.approx(2.0)) and o.speed == 60.0
        assert next(c for c in f.cars if c.player).car == PLAYER_ID
        assert next(c for c in f.cars if c.player).stops == 2
        assert f.time_left == 3000.0 - k and f.max_laps is None and f.fuel == 40.0 and f.energy == 0.75


class _Scripted(TelemetrySource):
    name = "scripted"

    def __init__(self, events):
        super().__init__()
        self.events = events

    def open(self):
        pass

    def read(self):
        out, self.events = self.events[:200], self.events[200:]
        if not self.events:
            out = out + [self._status(SourceState.ENDED, "", 0)]
        return out

    def close(self):
        pass


def test_live_session_carries_race_and_traffic(tmp_path):
    events, k = [], 0
    for e in SyntheticSource(SyntheticScenario(laps=("out", "flying"))).events:
        if isinstance(e, SourceStatus):
            continue
        events.append(e)
        if isinstance(e, ScoringSample):
            k += 1
            events.append(frame(k * 0.2, [car(1, True, ahead=0.0), car(2, ahead=-30 + k * 0.1, left=2.0, place=2)]))
    cfg = {**CFG, "hud": {**CFG["hud"], "live_queue_size": 0}}
    ups = []
    sess = LiveSession(_Scripted(events), cfg, ups.append, tmp_path / "r.clmu", None, analyze_fn=lambda ev: None,
                       traffic="all")
    sess.start()
    sess.join(60)
    assert sess.worker.error is None and sess.recorder.error is None
    assert any(u.race is not None and u.race.of == 2 for u in ups)
    assert [s.text for u in ups for s in u.says if s.reason == "traffic"] == ["auto a sinistra", "libero"]
    assert not any(isinstance(e, RaceFrame) for e in sess.worker.history)


def test_race_element():
    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from coach_lmu.ui.overlay import Overlay, OverlaySettings
    o = Overlay(OverlaySettings(elements=["race"]))
    o.set_race(race(4.25))
    e = o.elements["race"]
    assert e.title == "Gara · 2° di 2 in classe · 6,8 giri"
    assert [r[0] for r in e.rows] == ["Carburante", "Energia", "Davanti", "Dietro"]
    assert "avanzano" in e.rows[0][1] and e.rows[2][1] == "4,0 s · 0,5 s/giro più veloce"
    assert not e.grab().isNull()
    o.close()
