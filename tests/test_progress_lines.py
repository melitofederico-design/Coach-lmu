"""0.6.0: lines compared corner by corner, own laps and fuel, progress across sessions, car state."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from coach_lmu.config import load_defaults
from coach_lmu.core.analysis import analyze
from coach_lmu.core.lines import line_diffs, normals, offset_of
from coach_lmu.core.progress import progress
from coach_lmu.sources.base import CAR_FIELDS, WHEEL_FIELDS, CarState, FuelSample, SessionInfo, TelemetrySample
from coach_lmu.sources.lmu_native import LmuNativeSource
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
from coach_lmu.storage.recording import RecordingWriter, read_all
from lmu_fake import FakeLmu

CFG = load_defaults()


@pytest.fixture(scope="module")
def events():
    return SyntheticSource(SyntheticScenario()).events


@pytest.fixture(scope="module")
def ka(events):
    return analyze(events, CFG).keys[0]


def test_offset_and_side(ka):
    ref = ka.reference
    nx, nz = normals(ref)
    off = offset_of(ref.x + nx * 1.5, ref.z + nz * 1.5, ref)
    assert np.allclose(off, 1.5)
    for s in ka.corner_summaries:
        c = s.corner
        toward = -c.direction                                     # normal side that is the inside of this corner
        diffs = line_diffs(off * toward, ref, c, s.ref, 60.0)
        assert [x.where for x in diffs] == ["brake", "apex", "exit"]
        assert all(x.inside_m == pytest.approx(1.5, abs=0.01) for x in diffs)
        # the inside really is where the centre of the bend lies
        i, a, b = (int(np.searchsorted(ref.d, d)) for d in (c.apex_d, c.start_d, c.end_d))
        chord = np.array([(ref.x[a] + ref.x[b]) / 2 - ref.x[i], (ref.z[a] + ref.z[b]) / 2 - ref.z[i]])
        assert chord @ np.array([nx[i], nz[i]]) * toward > 0


def _with_fuel(events, by_lap):
    out, last = [], None
    for e in events:
        if isinstance(e, TelemetrySample) and e.lap_number != last:
            last = e.lap_number
            out.append(FuelSample(by_lap(last)))
        out.append(e)
    return out


def test_own_light_lap_is_not_the_reference(events, ka):
    best = min(ka.valid_laps, key=lambda lap: lap.lap_time)
    n = best.raw.lap_number
    got = analyze(_with_fuel(events, lambda lap: 0.05 if lap == n else 0.7), CFG).keys[0]
    assert got.own_lighter.lap_time == best.lap_time
    assert got.reference.lap_time > best.lap_time and got.reference.meta["fuel"] == 0.7
    assert sum(lap.is_reference for lap in got.laps) == 1
    assert best.trace.label not in got.ideal_labels
    same = analyze(_with_fuel(events, lambda lap: 0.7), CFG).keys[0]
    assert same.own_lighter is None and same.reference.lap_time == best.lap_time


def test_progress(ka):
    laps = [lap.trace for lap in ka.valid_laps]
    slow = [replace(t, t=t.t * 1.02, lap_time=t.lap_time * 1.02) for t in laps]
    pr = progress([(1, "2026-12-01 10:00:00", slow), (2, "x", []), (3, "2026-12-02 10:00:00", laps)], ka.corners, CFG)
    assert [x.session_id for x in pr.points] == [1, 3]
    assert pr.points[1].best == ka.reference.lap_time < pr.points[0].best
    assert len(pr.corners) == len(ka.corners) and all(c.change < 0 for c in pr.corners)
    assert [c.change for c in pr.corners] == sorted(c.change for c in pr.corners)
    assert progress([(1, "x", laps)], [], CFG).corners == []


def test_car_state_is_read_and_recorded(events, tmp_path):
    game = FakeLmu()
    game.write_session(next(e for e in events if isinstance(e, SessionInfo)))
    game.player_telem.mWheels[2].mTemperature[1] = 361.0
    game.player_telem.mWheels[2].mPressure = 172.5
    game.player_telem.mVirtualEnergy = 0.5
    src = LmuNativeSource(open_view=game.view, open_waiter=None, monotonic=lambda: 0.0, car_state_hz=10.0)
    src.open()
    out, n = [], 0
    for ev in events:
        if isinstance(ev, TelemetrySample):
            n += 1
            game.write_telemetry(ev)
            out += src.read()
            if n == 300:
                break
    states = [e for e in out if isinstance(e, CarState)]
    assert len(states) == pytest.approx(30, abs=1)
    with RecordingWriter(tmp_path / "c.clmu", {}) as w:
        for s in states:
            w.write(s)
    got = read_all(tmp_path / "c.clmu")[1]
    assert len(got) == len(states) and got[5].elapsed_time == states[5].elapsed_time
    rear_left = got[5].wheels[2 * len(WHEEL_FIELDS):3 * len(WHEEL_FIELDS)]
    assert rear_left[WHEEL_FIELDS.index("surface_center")] == 361.0
    assert rear_left[WHEEL_FIELDS.index("pressure")] == 172.5
    assert got[5].car[CAR_FIELDS.index("virtual_energy")] == 0.5
