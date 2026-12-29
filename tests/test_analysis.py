"""Phase 3: analysis on synthetic data with known ground truth (brief §7 tolerances)."""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest

from coach_lmu.config import load_defaults
from coach_lmu.core import lap_filter as F
from coach_lmu.core.analysis import analyze, track_id
from coach_lmu.core.corners import CornerDef, detect_corners, match_corners
from coach_lmu.core.laps import LapTrace, RawLap, rebuild_distance, resample, split_laps
from coach_lmu.core.metrics import CornerMetrics, lap_metrics
from coach_lmu.core.reference import (
    BrakingEstimate,
    braking_estimate,
    confidence,
    ideal_lap,
    inside_offset,
    lateral_offset,
)
from coach_lmu.sources.base import ScoringSample, SessionInfo
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource

CFG = load_defaults()
BRAKE_TOL_M = 5.0
VMIN_TOL_KMH = 2.0

MIXED = ("out", "flying", "flying", "invalid", "flying", "spin", "flying", "in")


@pytest.fixture(scope="module")
def mixed() -> SyntheticSource:
    return SyntheticSource(SyntheticScenario(laps=MIXED))


@pytest.fixture(scope="module")
def mixed_analysis(mixed):
    return analyze(mixed.events, CFG)


# --------------------------------------------------------------------------- corners and metrics


@pytest.mark.parametrize("seed", [397, 11, 2024])
def test_finds_every_generated_corner(seed):
    src = SyntheticSource(SyntheticScenario(seed=seed))
    ka = analyze(src.events, CFG).keys[0]
    assert len(ka.corners) == len(src.track.corners)
    for found, true in zip(ka.corners, src.track.corners):
        assert abs(found.apex_d - true.apex_s) < 5.0
        assert found.number == true.index


@pytest.mark.parametrize("seed", [397, 11, 2024])
def test_metrics_recover_ground_truth_within_qa_tolerances(seed):
    src = SyntheticSource(SyntheticScenario(seed=seed))
    ka = analyze(src.events, CFG).keys[0]
    checked = 0
    for lap, truth in zip(ka.laps, src.truth):
        if truth.kind != "flying":
            continue
        assert lap.valid
        for m, ct in zip(lap.metrics, truth.corners):
            assert abs(m.brake_point - ct.brake_point) <= BRAKE_TOL_M, (lap.label, m.corner)
            assert abs(m.vmin_kmh - ct.vmin_kmh) <= VMIN_TOL_KMH, (lap.label, m.corner)
            assert abs(m.apex - ct.apex) <= BRAKE_TOL_M
            assert abs(m.throttle_on - ct.throttle_on) <= BRAKE_TOL_M
            assert abs(m.brake_peak - ct.brake_peak) < 0.05
            checked += 1
    assert checked == 4 * 6


def test_metrics_are_ordered_and_complete(mixed_analysis):
    ka = mixed_analysis.keys[0]
    for s in ka.corner_summaries:
        r = s.ref
        assert r.brake_point < r.apex < r.throttle_on < r.full_throttle
        assert s.corner.seg_start <= r.turn_in <= r.apex      # may precede braking (turn-in while lifting)
        assert r.brake_point < r.brake_release <= r.apex + 5
        assert r.brake_distance > 0 and r.brake_duration > 0 and r.trail_brake >= 0
        assert r.min_gear >= 1 and r.exit_speed_kmh > r.vmin_kmh
        assert r.segment_time > 0


def test_corner_without_braking_has_no_brake_metrics():
    src = SyntheticSource(SyntheticScenario(laps=("flying",)))
    raw = split_laps(src.events)[0]
    raw.closed = True
    trace = resample(raw)
    trace.brake[:] = 0.0
    corners = detect_corners(trace, CFG["corners"])
    m = lap_metrics(trace, corners, CFG["metrics"], CFG["corners"]["smoothing_m"])[0]
    assert m.brake_point is None and m.brake_distance is None and m.vmin_kmh is not None


# --------------------------------------------------------------------------- lap filter


def test_lap_classification(mixed_analysis):
    reasons = {lap.label: lap.status.reasons for lap in mixed_analysis.keys[0].laps}
    assert reasons["S1 giro 0"] == [F.OUT_LAP]
    assert reasons["S1 giro 1"] == [] and reasons["S1 giro 2"] == []
    assert reasons["S1 giro 3"] == [F.INVALID]
    assert reasons["S1 giro 5"] == [F.SPIN]
    assert F.IN_LAP in reasons["S1 giro 7"] and F.INCOMPLETE in reasons["S1 giro 7"]


def test_reference_is_best_valid_lap(mixed, mixed_analysis):
    ka = mixed_analysis.keys[0]
    valid_truth = [t.lap_time for t in mixed.truth if t.kind == "flying"]
    assert ka.reference.lap_time == pytest.approx(min(valid_truth), abs=1e-6)
    refs = [lap for lap in ka.laps if lap.is_reference]
    assert len(refs) == 1 and refs[0].valid
    assert ka.n_valid_session == 4


def test_pit_pass_without_stopping_is_excluded():
    src = SyntheticSource(SyntheticScenario(laps=("flying", "flying")))
    events = list(src.events)
    raws = split_laps(events)
    lap = raws[0]
    lap.in_pit[len(lap.in_pit) // 3: len(lap.in_pit) // 3 + 50] = True
    lap.distance = rebuild_distance(lap)
    assert F.PIT in F.classify(lap, CFG["lap_filter"], 100.0).reasons


def test_missing_samples_exclude_the_lap():
    src = SyntheticSource(SyntheticScenario(laps=("flying", "flying")))
    lap = split_laps(src.events)[0]
    keep = np.ones(lap.n, dtype=bool)
    keep[::10] = False                                # drop 10 % of the samples
    for name in ("t", "speed", "throttle", "brake", "clutch", "steering", "gear", "rpm",
                 "x", "y", "z", "yaw_rate", "in_pit"):
        setattr(lap, name, getattr(lap, name)[keep])
    lap.distance = rebuild_distance(lap)
    assert F.FEW_SAMPLES in F.classify(lap, CFG["lap_filter"], 100.0).reasons


def test_speed_collapse_without_braking_is_an_incident():
    src = SyntheticSource(SyntheticScenario(laps=("flying", "flying")))
    lap = split_laps(src.events)[0]
    i = int(np.searchsorted(lap.t, lap.t[0] + 20.0))
    lap.speed[i:i + 50] = np.linspace(lap.speed[i], 5.0, 50)   # wall hit, no brake
    lap.brake[i:i + 100] = 0.0
    assert F._spin(lap, CFG["lap_filter"]) is not None


def test_heavy_braking_is_not_an_incident(mixed):
    lap = split_laps(mixed.events)[1]
    assert F._spin(lap, CFG["lap_filter"]) is None


def test_abrupt_end_leaves_an_incomplete_lap():
    src = SyntheticSource(SyntheticScenario(laps=("out", "flying", "flying"), abrupt_end_after_s=150.0))
    ka = analyze(src.events, CFG).keys[0]
    assert F.INCOMPLETE in ka.laps[-1].status.reasons
    assert ka.laps[-1].trace is None


def test_session_change_keeps_same_key_and_merges_laps():
    src = SyntheticSource(SyntheticScenario(laps=("out", "flying", "flying", "out", "flying", "flying", "in"),
                                            session_change_after_lap=2))
    a = analyze(src.events, CFG)
    assert len(a.keys) == 1
    labels = [lap.label for lap in a.keys[0].laps]
    assert "S1 giro 1" in labels and "S2 giro 1" in labels
    # the lap that ends the first session has no confirmation from the game
    # (no next lap, no lap-count update): it is not used, to be safe
    last_s1 = next(lap for lap in a.keys[0].laps if lap.label == "S1 giro 2")
    assert F.INCOMPLETE in last_s1.status.reasons
    assert a.keys[0].n_valid_session == 3


# --------------------------------------------------------------------------- keys, confidence, estimates


def test_wet_and_dry_laps_get_separate_references():
    src = SyntheticSource(SyntheticScenario(laps=("out", "flying", "flying", "out", "flying", "flying", "in"),
                                            session_change_after_lap=2))
    events, session = [], 0
    for ev in src.events:
        if isinstance(ev, SessionInfo):
            session = ev.session
        if isinstance(ev, ScoringSample) and session == 2:
            ev = dataclasses.replace(ev, avg_path_wetness=0.6)
        events.append(ev)
    a = analyze(events, CFG)
    assert sorted(k.key.conditions for k in a.keys) == ["asciutto", "bagnato"]
    assert all(k.reference is not None for k in a.keys)


def test_fewer_than_three_valid_laps_gives_no_estimates_or_priorities():
    src = SyntheticSource(SyntheticScenario(laps=("out", "flying", "flying", "in")))
    ka = analyze(src.events, CFG).keys[0]
    assert ka.n_valid_total == 2 and not ka.enough_laps
    assert all(s.estimate is None and s.confidence == 0.0 for s in ka.corner_summaries)


def test_confidence_index():
    ref = CFG["reference"]
    assert confidence(2, 1.0, ref, 8.0) == 0.0
    assert confidence(3, None, ref, 8.0) == 0.5
    assert confidence(6, 0.0, ref, 8.0) == 1.0
    assert confidence(6, 8.0, ref, 8.0) == 0.5


def test_braking_estimate_is_capped_and_labelled():
    cfg = CFG["braking_margin"]
    ref = CornerMetrics(1, brake_point=100.0, apex=200.0, entry_speed_kmh=250.0, vmin_kmh=90.0, mean_decel=20.0)
    better = CornerMetrics(1, mean_decel=26.0)
    est = braking_estimate(1, ref, [ref, better], cfg)
    assert isinstance(est, BrakingEstimate)
    assert est.margin_m > 5.0 and est.shift_m == cfg["max_shift_m"]
    # nobody braked harder than the reference: no estimate
    assert braking_estimate(1, ref, [ref], cfg) is None


def test_mixed_session_estimates_never_exceed_five_metres(mixed_analysis):
    for s in mixed_analysis.keys[0].corner_summaries:
        if s.estimate is not None:
            assert 0 < s.estimate.shift_m <= 5.0


# --------------------------------------------------------------------------- ideal lap


def _trace(speeds: list[float], times_per_m: list[float], label: str) -> LapTrace:
    d = np.arange(0.0, len(speeds))
    t = np.concatenate([[0.0], np.cumsum(times_per_m[1:])])
    z = np.zeros_like(d)
    return LapTrace(d=d, t=t, speed=np.asarray(speeds, float), throttle=z, brake=z, clutch=z, steering=z,
                    gear=z + 3, rpm=z, x=d.copy(), y=z, z=z, yaw_rate=z, lap_time=float(t[-1]), label=label)


def test_ideal_lap_composes_best_pieces_when_junction_speeds_match():
    n = 201
    a = _trace([50.0] * n, [0.010] * 100 + [0.012] * 101, "A")   # fast first half
    b = _trace([50.0] * n, [0.012] * 100 + [0.010] * 101, "B")   # fast second half
    ideal = ideal_lap([a, b], [0.0, 100.0, 200.0], 3.0)
    assert [p.lap for p in ideal.pieces] == [0, 1]
    expected = (a.time_at(100.0) - a.time_at(0.0)) + (b.time_at(200.0) - b.time_at(100.0))
    assert ideal.time == pytest.approx(expected, abs=1e-9)
    assert ideal.time < min(a.lap_time, b.lap_time)


def test_ideal_lap_falls_back_to_continuous_piece_on_speed_mismatch():
    n = 201
    a = _trace([50.0] * n, [0.010] * 100 + [0.012] * 101, "A")
    b = _trace([50.0 + 5 / 3.6] * n, [0.012] * 100 + [0.010] * 101, "B")   # 5 km/h apart
    ideal = ideal_lap([a, b], [0.0, 100.0, 200.0], 3.0)
    assert len(ideal.pieces) == 1 and ideal.merged_junctions == 1
    assert ideal.time == pytest.approx(min(a.lap_time, b.lap_time), abs=1e-9)


def test_ideal_lap_is_not_slower_than_reference(mixed_analysis):
    ka = mixed_analysis.keys[0]
    assert ka.ideal.time <= ka.reference.lap_time + 1e-9
    assert ka.ideal.time == pytest.approx(sum(p.time for p in ka.ideal.pieces))


# --------------------------------------------------------------------------- trajectory


def test_inside_offset_is_independent_of_axis_handedness():
    s = np.linspace(0, np.pi / 2, 200)
    for mirror in (1.0, -1.0):
        for radius_lap in (95.0, 105.0):                  # 5 m inside / outside a 100 m bend
            ref = _circle(100.0, s, mirror)
            lap = _circle(radius_lap, s, mirror)
            off = lateral_offset(lap, ref)[100]
            corner = detect_direction(ref)
            inside = inside_offset(float(off), corner)
            assert inside == pytest.approx(100.0 - radius_lap, abs=0.2)


def _circle(r: float, s: np.ndarray, mirror: float) -> LapTrace:
    x, z = r * np.sin(s) * mirror, r * (1 - np.cos(s)) + (100.0 - r)
    tr = _trace([30.0] * len(s), [0.01] * len(s), "c")
    tr.x, tr.z = x, z
    return tr


def detect_direction(ref: LapTrace) -> CornerDef:
    heading = np.unwrap(np.arctan2(np.gradient(ref.z), np.gradient(ref.x)))
    direction = 1 if heading[-1] - heading[0] > 0 else -1
    return CornerDef(1, "Curva 1", 0.0, 0.0, 1.0, direction)


def test_usable_width_from_envelope_of_valid_laps(mixed_analysis):
    traj = mixed_analysis.keys[0].trajectory
    width = traj.usable_width
    assert np.all(width >= 0)
    assert 0.1 < float(np.nanmax(width)) < 3.0          # lateral wobble of the generator: sd 0.3 m


# --------------------------------------------------------------------------- numbering


def test_corner_numbers_and_names_are_stable_across_sessions(mixed_analysis):
    ka = mixed_analysis.keys[0]
    stored = [dataclasses.replace(c, apex_d=c.apex_d + 20.0) for c in ka.corners]
    stored[2] = dataclasses.replace(stored[2], name="Variante")
    stored.append(CornerDef(9, "Curva 9", 3700.0, 3690.0, 3710.0, 1))
    matched = match_corners(ka.corners, stored, CFG["corners"]["renumber_match_tolerance_m"], ka.reference)
    by_no = {c.number: c for c in matched}
    assert by_no[3].name == "Variante"
    assert 9 in by_no                                     # a stored corner is never dropped
    assert [c.number for c in matched] == sorted(c.number for c in matched)


def test_new_corner_gets_next_free_number(mixed_analysis):
    ka = mixed_analysis.keys[0]
    stored = [c for c in ka.corners if c.number != 4]
    matched = match_corners(ka.corners, stored, 60.0, ka.reference)
    assert {c.number for c in matched} == {1, 2, 3, 5, 6, 7}


def test_analysis_uses_stored_corner_map(mixed):
    first = analyze(mixed.events, CFG).keys[0]
    stored = [dataclasses.replace(c, name=f"Nome {c.number}") for c in first.corners]
    again = analyze(mixed.events, CFG, stored_corners={track_id(first.key): stored}).keys[0]
    assert [c.name for c in again.corners] == [f"Nome {c.number}" for c in first.corners]


# --------------------------------------------------------------------------- prior sessions


def test_prior_session_lap_can_be_the_reference(mixed, mixed_analysis):
    ka = mixed_analysis.keys[0]
    faster = dataclasses.replace(ka.reference, t=ka.reference.t * 0.99, lap_time=ka.reference.lap_time * 0.99,
                                 label="#1 S1 giro 2")
    again = analyze(mixed.events, CFG, prior={ka.key.as_id(): [faster]}).keys[0]
    assert again.reference_source == "#1 S1 giro 2"
    assert not any(lap.is_reference for lap in again.laps)
    assert again.n_valid_total == ka.n_valid_session + 1 and again.prior_used == 1
    assert all(lap.delta_ref > 0 for lap in again.valid_laps)


# --------------------------------------------------------------------------- distance


def test_distance_without_scoring_spans_the_lap():
    src = SyntheticSource(SyntheticScenario(laps=("flying", "flying")))
    lap: RawLap = split_laps(src.events)[0]
    lap.anchors_t = np.array([])
    lap.anchors_d = np.array([])
    d = rebuild_distance(lap)
    assert d[0] == 0.0 and d[-1] == pytest.approx(lap.track_length, rel=0.01)
    assert np.all(np.diff(d) >= 0)


def _cut(lap: RawLap, keep: np.ndarray) -> RawLap:
    arrays = {f.name: getattr(lap, f.name)[keep] for f in dataclasses.fields(lap)
              if isinstance(getattr(lap, f.name), np.ndarray) and len(getattr(lap, f.name)) == lap.n}
    return dataclasses.replace(lap, **arrays)


def test_last_sample_short_of_the_line_still_covers_the_lap():
    # real LMU laps (Watkins Glen, 100 Hz) end 1.5-3 m before the line
    src = SyntheticSource(SyntheticScenario(laps=("flying", "flying")))
    lap: RawLap = split_laps(src.events)[0]
    lap.distance = rebuild_distance(lap)
    short = _cut(lap, lap.distance <= lap.track_length - 3.0)
    short.distance = None
    tr = resample(short, 1.0, edge_fill_m=5.0)
    assert not np.isnan(tr.speed).any() and not np.isnan(tr.t).any()
    corners = detect_corners(tr, load_defaults()["corners"])
    ms = lap_metrics(tr, corners, load_defaults()["metrics"], load_defaults()["corners"]["smoothing_m"])
    assert all(m.segment_time is not None for m in ms)


def test_lap_starting_past_the_line_has_finite_times_where_covered():
    src = SyntheticSource(SyntheticScenario(laps=("flying", "flying")))
    lap: RawLap = split_laps(src.events)[0]
    lap.distance = rebuild_distance(lap)
    late = _cut(lap, lap.distance >= 25.0)
    late.distance = None
    tr = resample(late, 1.0, edge_fill_m=5.0)
    assert np.isnan(tr.t[:15]).all()
    assert not np.isnan(tr.t[30:]).any()


def test_lap_with_gaps_does_not_break_the_analysis(monkeypatch):
    # regression: the report of a real 21-lap session crashed (None - float) on a
    # lap whose trace had gaps; such a lap gets no corner deltas, the others do
    import coach_lmu.core.analysis as A
    real = A.resample

    def gappy(raw, step, edge_fill_m=5.0):
        tr = real(raw, step, edge_fill_m)
        if raw.index == 0:
            tr.t[-2:] = np.nan
            tr.speed[-2:] = np.nan
        return tr

    monkeypatch.setattr(A, "resample", gappy)
    src = SyntheticSource(SyntheticScenario(laps=("flying", "flying", "flying", "flying")))
    ka = analyze(src.events, load_defaults()).keys[0]
    assert ka.reference is not None and ka.corner_summaries
    assert all(m.delta_ref is None for m in ka.laps[0].metrics)
    assert all(s.loss_vs_ref is not None for s in ka.corner_summaries)
