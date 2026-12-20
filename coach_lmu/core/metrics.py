"""Per-corner, per-lap metrics (brief §3, race engineer). Pure.

All thresholds come from the ``[metrics]`` config section. Distances are
lap distances (m) on the resampled grid; crossings are interpolated
between grid points.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, fields

import numpy as np

from coach_lmu.core.corners import CornerDef, path_curvature
from coach_lmu.core.laps import LapTrace


@dataclass
class CornerMetrics:
    corner: int
    brake_point: float | None = None      # m, first brake > threshold sustained
    brake_peak: float | None = None       # 0..1
    brake_release: float | None = None    # m
    brake_distance: float | None = None   # m
    brake_duration: float | None = None   # s
    trail_brake: float | None = None      # m of braking after turn-in
    turn_in: float | None = None          # m
    vmin_kmh: float | None = None
    apex: float | None = None             # m, position of the speed minimum
    min_gear: int | None = None
    throttle_on: float | None = None      # m, > threshold sustained
    full_throttle: float | None = None    # m
    exit_speed_kmh: float | None = None   # at apex + exit distance
    entry_speed_kmh: float | None = None  # at the brake point
    mean_decel: float | None = None       # m/s^2 from brake point to apex
    peak_decel: float | None = None       # m/s^2
    segment_time: float | None = None     # s, corner window
    delta_ref: float | None = None        # s vs reference lap (+ = slower)
    delta_ideal: float | None = None      # s vs ideal lap

    def as_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in fields(self)}


def _sustained_crossing(trace: LapTrace, values: np.ndarray, i0: int, i1: int, threshold: float,
                        min_duration: float, above: bool = True) -> float | None:
    """First distance in [i0, i1] where ``values`` crosses ``threshold`` and stays for ``min_duration``."""
    t = trace.t
    cond = values > threshold if above else values < threshold
    n = len(cond)
    i = i0
    while i > 0 and cond[i] and cond[i - 1]:    # a run already under way at i0: find its start
        i -= 1
    while i <= i1:
        if not cond[i]:
            i += 1
            continue
        j = i                                   # end of the run that starts at i
        while j + 1 < n and cond[j + 1]:
            j += 1
        if t[j] - t[i] >= min_duration or j == n - 1:
            if i > 0 and not cond[i - 1]:       # interpolate the crossing between i-1 and i
                a, b = values[i - 1], values[i]
                frac = (threshold - a) / (b - a) if b != a else 0.0
                return float(trace.d[i - 1] + frac * (trace.d[i] - trace.d[i - 1]))
            return float(trace.d[i])
        i = j + 1
    return None


def _idx(trace: LapTrace, d: float) -> int:
    return int(np.clip(np.searchsorted(trace.d, d), 0, len(trace.d) - 1))


def decel_profile(trace: LapTrace, half_window_m: float) -> np.ndarray:
    """Longitudinal deceleration (m/s^2, positive when slowing) from speed and time."""
    k = max(1, int(round(half_window_m / trace.step)))
    v, t = trace.speed, trace.t
    out = np.zeros_like(v)
    n = len(v)
    lo = np.clip(np.arange(n) - k, 0, n - 1)
    hi = np.clip(np.arange(n) + k, 0, n - 1)
    dt = t[hi] - t[lo]
    ok = dt > 0
    out[ok] = -(v[hi][ok] - v[lo][ok]) / dt[ok]
    return out


def corner_metrics(trace: LapTrace, corner: CornerDef, cfg: dict, smoothing_m: float,
                   kappa: np.ndarray | None = None, decel: np.ndarray | None = None) -> CornerMetrics:
    m = CornerMetrics(corner.number)
    if np.isnan(trace.speed).any() or np.isnan(trace.t).any():
        return m
    i_start, i_end = _idx(trace, corner.seg_start), _idx(trace, corner.seg_end)
    i_ref_apex = _idx(trace, corner.apex_d)
    w = int(round(cfg["apex_window_m"] / trace.step))
    # apex: speed minimum around the reference apex
    lo, hi = max(i_start, i_ref_apex - w), min(i_end, i_ref_apex + w)
    i_apex = lo + int(np.argmin(trace.speed[lo:hi + 1]))
    m.apex = float(trace.d[i_apex])
    m.vmin_kmh = float(trace.speed[i_apex] * 3.6)
    th_b, dur_b = cfg["brake_on_threshold"], cfg["brake_on_min_duration_s"]
    m.brake_point = _sustained_crossing(trace, trace.brake, i_start, i_apex, th_b, dur_b)
    if m.brake_point is not None:
        i_b = _idx(trace, m.brake_point)
        m.brake_release = _sustained_crossing(trace, trace.brake, i_b, i_end, th_b, dur_b, above=False)
        i_r = _idx(trace, m.brake_release) if m.brake_release is not None else i_end
        m.brake_peak = float(np.max(trace.brake[i_b:i_r + 1]))
        m.brake_distance = (m.brake_release or float(trace.d[i_end])) - m.brake_point
        m.brake_duration = float(trace.time_at(m.brake_point + m.brake_distance) - trace.time_at(m.brake_point))
        m.entry_speed_kmh = trace.at("speed", m.brake_point) * 3.6
        span = m.apex - m.brake_point
        if span > 1.0:
            vb, va = m.entry_speed_kmh / 3.6, m.vmin_kmh / 3.6
            m.mean_decel = (vb * vb - va * va) / (2 * span)
        if decel is None:
            decel = decel_profile(trace, cfg["decel_window_m"])
        m.peak_decel = float(np.max(decel[i_b:i_apex + 1])) if i_apex >= i_b else None
    # turn-in: path curvature in the corner's own direction reaches a fraction
    # of its peak, before the apex (the swing to the outside does not count)
    if kappa is None:
        kappa = path_curvature(trace, smoothing_m)
    ak = kappa * corner.direction
    lo_k = max(i_start, i_apex - w)
    i_peak = lo_k + int(np.argmax(ak[lo_k:min(i_end, i_apex + w // 2) + 1]))
    thr_k = cfg["turn_in_curvature_fraction"] * ak[i_peak]
    i = i_peak
    while i > i_start and ak[i] >= thr_k:
        i -= 1
    m.turn_in = float(trace.d[i])
    if m.brake_release is not None and m.turn_in is not None:
        m.trail_brake = max(0.0, m.brake_release - m.turn_in)
    # gears
    i_g0 = _idx(trace, m.brake_point) if m.brake_point is not None else max(i_start, i_apex - w)
    gears = trace.gear[i_g0:min(i_end, i_apex + w) + 1]
    gears = gears[gears > 0]
    m.min_gear = int(gears.min()) if len(gears) else None
    # throttle: from the last lift at or before the apex
    th_t, dur_t = cfg["throttle_on_threshold"], cfg["throttle_on_min_duration_s"]
    lifted = np.flatnonzero(trace.throttle[i_start:i_apex + 1] < th_t)
    if len(lifted):
        i_lift = i_start + int(lifted[-1])
        m.throttle_on = _sustained_crossing(trace, trace.throttle, i_lift, i_end, th_t, dur_t)
        if m.throttle_on is not None:
            m.full_throttle = _sustained_crossing(trace, trace.throttle, _idx(trace, m.throttle_on), i_end,
                                                  cfg["throttle_full_threshold"] - 1e-9, dur_t)
    exit_d = min(m.apex + cfg["exit_speed_distance_m"], float(trace.d[-1]))
    m.exit_speed_kmh = trace.at("speed", exit_d) * 3.6
    m.segment_time = trace.time_at(corner.seg_end) - trace.time_at(corner.seg_start)
    return m


def lap_metrics(trace: LapTrace, corners: list[CornerDef], cfg: dict, smoothing_m: float) -> list[CornerMetrics]:
    kappa = path_curvature(trace, smoothing_m)
    decel = decel_profile(trace, cfg["decel_window_m"])
    return [corner_metrics(trace, c, cfg, smoothing_m, kappa, decel) for c in corners]


def std_or_none(values: list[float | None]) -> float | None:
    vals = [v for v in values if v is not None and not math.isnan(v)]
    if len(vals) < 2:
        return None
    return float(np.std(vals, ddof=1))
