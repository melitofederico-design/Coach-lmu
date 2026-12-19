import math

import numpy as np
import pytest

from coach_lmu.sources.base import ScoringSample, SessionInfo, SourceState, SourceStatus, TelemetrySample
from coach_lmu.sources.synthetic import (
    DEFAULT_LAYOUT, Corner, SyntheticScenario, SyntheticSource, build_track, close_layout,
)


def telemetry(src):
    return [e for e in src.events if isinstance(e, TelemetrySample)]


def scoring(src):
    return [e for e in src.events if isinstance(e, ScoringSample)]


def test_track_closes_and_has_known_corners():
    tr = build_track()
    assert tr.closure_error < 1e-6
    assert len(tr.corners) == sum(isinstance(s, Corner) for s in DEFAULT_LAYOUT) == 6
    assert abs(tr.heading[-1] + 2 * math.pi) < 1e-6          # one clockwise turn
    apexes = [c.apex_s for c in tr.corners]
    assert apexes == sorted(apexes)
    assert min(np.diff(apexes)) > 50.0                        # merge rule never joins them


def test_close_layout_rejects_wrong_turning():
    bad = DEFAULT_LAYOUT[:-2] + DEFAULT_LAYOUT[-1:]           # drop T6
    with pytest.raises(ValueError):
        close_layout(bad)


def test_rates_100hz_telemetry_5hz_scoring(default_source):
    tel, sco = telemetry(default_source), scoring(default_source)
    dt = np.diff([s.elapsed_time for s in tel])
    assert np.allclose(dt, 0.01, atol=1e-6)
    dts = np.diff([s.current_et for s in sco])
    assert np.allclose(dts, 0.2, atol=1e-6)


def test_lap_structure_and_times(default_source):
    truth = default_source.truth
    assert [t.kind for t in truth] == ["out", "flying", "flying", "flying", "flying", "in"]
    flying = [t.lap_time for t in truth if t.kind == "flying"]
    assert max(flying) - min(flying) < 1.0
    assert truth[0].lap_time > min(flying) + 5               # pit exit is slow
    # scoring reports the same lap times
    reported = {}
    for s in scoring(default_source):
        reported[s.total_laps] = s.last_lap_time
    for n, lap in enumerate(truth[:-1], start=1):
        assert reported[n] == pytest.approx(lap.lap_time, abs=1e-6)


def _lap_samples(src, lap):
    return [s for s in telemetry(src) if s.lap_number == lap]


def _lap_dist(src, lap):
    """Exact lap distance per sample, interpolated from 5 Hz scoring (test oracle only)."""
    sco = [s for s in scoring(src)]
    t = np.array([s.current_et for s in sco]); d = np.array([s.lap_dist for s in sco])
    return t, d


def test_ground_truth_brake_points_and_vmin_are_in_the_signals(default_source):
    tr = default_source.track
    for lt in default_source.truth:
        if lt.kind != "flying":
            continue
        samples = _lap_samples(default_source, lt.session_lap)
        # reconstruct distance by integrating speed from lap start (offline oracle)
        t = np.array([s.elapsed_time for s in samples]); v = np.array([s.speed for s in samples])
        brake = np.array([s.brake for s in samples])
        dist = np.concatenate([[0.0], np.cumsum((v[1:] + v[:-1]) / 2 * np.diff(t))])
        dist += samples[0].elapsed_time and 0.0
        for c, ct in zip(tr.corners, lt.corners):
            window = (dist > ct.brake_point - 60) & (dist < ct.apex + 10)
            idx = np.flatnonzero(window & (brake > 0.05))
            assert idx.size, f"no braking found for {c.name}"
            assert abs(dist[idx[0]] - ct.brake_point) < 3.0, c.name
            near = (dist > ct.apex - 30) & (dist < ct.apex + 30)
            vmin = v[near].min() * 3.6
            assert vmin == pytest.approx(ct.vmin_kmh, abs=1.0), c.name


def test_deterministic_with_seed():
    a = SyntheticSource(SyntheticScenario(laps=("flying",), seed=7))
    b = SyntheticSource(SyntheticScenario(laps=("flying",), seed=7))
    c = SyntheticSource(SyntheticScenario(laps=("flying",), seed=8))
    assert a.events == b.events
    assert a.events != c.events


def test_pit_flags_out_and_in_lap(default_source):
    sco = scoring(default_source)
    assert sco[0].in_pits
    assert any(s.in_pits for s in sco[-20:])
    tel = telemetry(default_source)
    assert tel[0].in_pit_lane and tel[0].speed * 3.6 <= 80.5
    flying = [s for s in tel if s.lap_number == 2]
    assert not any(s.in_pit_lane for s in flying)


def test_invalid_and_spin_laps():
    src = SyntheticSource(SyntheticScenario(laps=("flying", "invalid", "spin", "flying")))
    tel = telemetry(src)
    inv = [s for s in tel if s.lap_number == 1]
    assert any(s.lap_invalidated for s in inv) and not inv[0].lap_invalidated
    assert not any(s.lap_invalidated for s in tel if s.lap_number in (0, 2, 3))
    spin = [s for s in tel if s.lap_number == 2]
    assert max(abs(s.yaw_rate) for s in spin) >= 2.5
    assert min(s.speed for s in spin) * 3.6 < 20
    assert src.truth[2].spin_at is not None


def test_session_change_restarts_clock():
    src = SyntheticSource(SyntheticScenario(laps=("flying", "flying", "flying"), session_change_after_lap=0))
    infos = [e for e in src.events if isinstance(e, SessionInfo)]
    assert [i.session for i in infos] == [1, 2]
    tel = telemetry(src)
    restarts = [i for i in range(1, len(tel)) if tel[i].elapsed_time < tel[i - 1].elapsed_time]
    assert len(restarts) == 1
    assert tel[restarts[0]].lap_number == 0


def test_abrupt_end_reports_stale_then_disconnected():
    src = SyntheticSource(SyntheticScenario(laps=("flying", "flying"), abrupt_end_after_s=30.0))
    statuses = [e.state for e in src.events if isinstance(e, SourceStatus)]
    assert statuses == [SourceState.STALE, SourceState.DISCONNECTED]
    assert telemetry(src)[-1].elapsed_time == pytest.approx(30.0, abs=0.011)
    src.open()
    read = list(src.iter_all())
    assert read[-1].state == SourceState.ENDED


def test_read_contract_batches_and_ends(default_source):
    src = SyntheticSource(SyntheticScenario(laps=("flying",)), batch=100)
    src.open()
    first = src.read()
    assert isinstance(first[0], SourceStatus) and first[0].state == SourceState.CONNECTED
    assert len(first) <= 101
    rest = list(src.iter_all())
    assert rest[-1].state == SourceState.ENDED
    assert src.read() == []
    assert all(e.host_ns > 0 for e in first[1:])
