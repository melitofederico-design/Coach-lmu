"""Corner detection on the reference lap and stable numbering (brief §3). Pure.

Geometry is computed in the horizontal plane of the world position (x, z).
Curvature sign follows the heading atan2(dz, dx); "inside" of a corner is
the side the path turns towards, which does not depend on the game's axis
handedness (open question Q4).
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from coach_lmu.core.laps import LapTrace


@dataclass
class CornerDef:
    number: int                 # stable number shown to the user
    name: str                   # "Curva N" unless renamed
    apex_d: float               # reference apex (speed minimum) distance (m)
    start_d: float              # curvature region on the reference
    end_d: float
    direction: int              # sign of the heading change (+1 / -1), geometric only
    seg_start: float = 0.0      # metric window (max-speed points between corners)
    seg_end: float = 0.0


def _smooth(values: np.ndarray, window_pts: int) -> np.ndarray:
    if window_pts <= 1:
        return values.copy()
    pad = window_pts // 2
    padded = np.pad(values, pad, mode="edge")
    kernel = np.ones(window_pts) / window_pts
    return np.convolve(padded, kernel, mode="valid")[: len(values)]


def path_curvature(trace: LapTrace, smoothing_m: float) -> np.ndarray:
    """Signed curvature dθ/ds (1/m) of the driven path on the distance grid."""
    step = trace.step
    w = max(1, int(round(smoothing_m / step)))
    x = _smooth(np.nan_to_num(trace.x), w)
    z = _smooth(np.nan_to_num(trace.z), w)
    heading = np.unwrap(np.arctan2(np.gradient(z), np.gradient(x)))
    kappa = np.gradient(heading, step)
    return _smooth(kappa, w)


def _regions(mask: np.ndarray) -> list[tuple[int, int]]:
    out, start = [], None
    for i, m in enumerate(mask):
        if m and start is None:
            start = i
        elif not m and start is not None:
            out.append((start, i - 1))
            start = None
    if start is not None:
        out.append((start, len(mask) - 1))
    return out


def detect_corners(ref: LapTrace, cfg: dict) -> list[CornerDef]:
    """Detect corners on the reference lap. ``cfg`` is the ``[corners]`` section."""
    step = ref.step
    d = ref.d
    n = len(d)
    v = _smooth(np.nan_to_num(ref.speed), max(1, int(round(5.0 / step))))
    kappa = path_curvature(ref, cfg["smoothing_m"])
    margin = int(round(cfg["apex_search_margin_m"] / step))

    candidates: list[tuple[int, int, int]] = []          # (apex, start, end)
    for a, b in _regions(np.abs(kappa) > cfg["min_curvature_1_m"]):
        turn = abs(float(np.sum(kappa[a:b + 1]) * step))
        if np.degrees(turn) < cfg["min_heading_change_deg"]:
            continue
        lo, hi = max(0, a - margin), min(n - 1, b + margin)
        apex = lo + int(np.argmin(v[lo:hi + 1]))
        candidates.append((apex, a, b))

    # speed minima with enough prominence (chicanes, braking without much curvature)
    win = int(round(cfg["prominence_window_m"] / step))
    prom = cfg["speed_min_prominence_kmh"] / 3.6
    nb = max(1, int(round(10.0 / step)))
    for i in range(1, n - 1):
        lo, hi = max(0, i - nb), min(n, i + nb + 1)
        if v[i] > v[lo:hi].min():
            continue
        left = v[max(0, i - win):i + 1].max()
        right = v[i:min(n, i + win + 1)].max()
        if min(left, right) - v[i] >= prom:
            candidates.append((i, max(0, i - margin), min(n - 1, i + margin)))

    candidates.sort()
    merged: list[list[int]] = []
    merge_pts = cfg["merge_distance_m"] / step
    for apex, a, b in candidates:
        if merged and apex - merged[-1][0] < merge_pts:
            prev = merged[-1]
            if v[apex] < v[prev[0]]:
                prev[0] = apex
            prev[1], prev[2] = min(prev[1], a), max(prev[2], b)
        else:
            merged.append([apex, a, b])

    corners = []
    for k, (apex, a, b) in enumerate(merged, start=1):
        turn = float(np.sum(kappa[a:b + 1]))
        corners.append(CornerDef(number=k, name=f"Curva {k}", apex_d=float(d[apex]),
                                 start_d=float(d[a]), end_d=float(d[b]),
                                 direction=1 if turn >= 0 else -1))
    return set_segments(corners, ref)


def set_segments(corners: list[CornerDef], ref: LapTrace) -> list[CornerDef]:
    """Window of each corner: between the max-speed points that separate corners."""
    if not corners:
        return corners
    corners = sorted(corners, key=lambda c: c.apex_d)
    v = np.nan_to_num(ref.speed)
    bounds = [float(ref.d[0])]
    for c1, c2 in zip(corners, corners[1:]):
        i1, i2 = np.searchsorted(ref.d, [c1.apex_d, c2.apex_d])
        bounds.append(float(ref.d[i1 + int(np.argmax(v[i1:i2 + 1]))]) if i2 > i1 else (c1.apex_d + c2.apex_d) / 2)
    bounds.append(float(ref.d[-1]))
    return [replace(c, seg_start=bounds[i], seg_end=bounds[i + 1]) for i, c in enumerate(corners)]


def match_corners(detected: list[CornerDef], stored: list[CornerDef], tolerance_m: float,
                  ref: LapTrace) -> list[CornerDef]:
    """Keep the numbers and names of a stored corner map (stable across sessions).

    Detected corners within ``tolerance_m`` of a stored apex take its number
    and name; new ones get the next free numbers. Stored corners not
    detected this time are kept at their stored position, so the map never
    loses a corner the user may have renamed.
    """
    if not stored:
        return detected
    out: list[CornerDef] = []
    used: set[int] = set()
    next_no = max(c.number for c in stored) + 1
    for c in detected:
        best = None
        for s in stored:
            if s.number in used:
                continue
            dist = abs(s.apex_d - c.apex_d)
            if dist <= tolerance_m and (best is None or dist < abs(best.apex_d - c.apex_d)):
                best = s
        if best is not None:
            used.add(best.number)
            out.append(replace(c, number=best.number, name=best.name))
        else:
            out.append(replace(c, number=next_no, name=f"Curva {next_no}"))
            next_no += 1
    for s in stored:
        if s.number not in used:
            out.append(s)
    return set_segments(out, ref)
