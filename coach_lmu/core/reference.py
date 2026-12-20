"""Reference lap, ideal lap, trajectory and braking-margin estimate (brief §2). Pure."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from coach_lmu.core.corners import CornerDef
from coach_lmu.core.laps import LapTrace
from coach_lmu.core.metrics import CornerMetrics


# --------------------------------------------------------------------------- key


@dataclass(frozen=True)
class RefKey:
    """References are kept apart by car + track + layout + conditions (+ compound).

    Layout = track name + lap length rounded to the metre (ADR-0006, Q3).
    """

    vehicle: str
    track: str
    track_length_m: int
    conditions: str          # "asciutto" | "bagnato"
    compound: str = ""

    def as_text(self) -> str:
        base = f"{self.vehicle} · {self.track} ({self.track_length_m} m) · {self.conditions}"
        return base + (f" · gomme {self.compound}" if self.compound else "")

    def as_id(self) -> str:
        return "|".join([self.vehicle, self.track, str(self.track_length_m), self.conditions, self.compound])

    @staticmethod
    def from_id(text: str) -> "RefKey":
        v, t, length, cond, comp = text.split("|")
        return RefKey(v, t, int(length), cond, comp)


def conditions_of(raining: float, wetness: float, cfg: dict) -> str:
    wet = wetness > cfg["wet_path_wetness"] or raining > cfg["wet_raining"]
    return "bagnato" if wet else "asciutto"


# --------------------------------------------------------------------------- deltas


def delta_trace(lap: LapTrace, ref: LapTrace) -> np.ndarray:
    """Time delta (s) of ``lap`` vs ``ref`` along the grid (+ = lap is slower)."""
    return lap.t - ref.t


# --------------------------------------------------------------------------- ideal lap


@dataclass
class IdealPiece:
    start: float
    end: float
    lap: int                 # index into the candidate list
    time: float


@dataclass
class IdealLap:
    time: float
    pieces: list[IdealPiece]
    speed: np.ndarray        # composed speed trace on the grid
    t: np.ndarray            # composed cumulative time on the grid
    merged_junctions: int    # junctions rejected (speed mismatch) and merged


def _piece_time(trace: LapTrace, a: float, b: float) -> float:
    return trace.time_at(b) - trace.time_at(a)


def ideal_lap(laps: list[LapTrace], bounds: list[float], max_dv_kmh: float) -> IdealLap | None:
    """Compose the best pieces between ``bounds`` (corner-to-corner points).

    A junction is accepted only if the speeds of the two chosen laps at the
    junction differ by less than ``max_dv_kmh``; otherwise the two pieces are
    merged and the best continuous piece over the merged span is used. This
    repeats until every junction is accepted (worst case: the best lap).
    """
    if not laps or len(bounds) < 2:
        return None
    spans = [(bounds[i], bounds[i + 1]) for i in range(len(bounds) - 1)]
    merged = 0
    while True:
        choice = []
        for a, b in spans:
            times = [_piece_time(tr, a, b) for tr in laps]
            k = int(np.argmin(times))
            choice.append((k, times[k]))
        bad = None
        for i in range(len(spans) - 1):
            j = spans[i][1]
            dv = abs(laps[choice[i][0]].at("speed", j) - laps[choice[i + 1][0]].at("speed", j)) * 3.6
            if dv >= max_dv_kmh and choice[i][0] != choice[i + 1][0]:
                bad = i
                break
        if bad is None:
            break
        spans[bad:bad + 2] = [(spans[bad][0], spans[bad + 1][1])]
        merged += 1
    d = laps[0].d
    speed = np.empty_like(d)
    dt = np.zeros_like(d)
    pieces = []
    for (a, b), (k, tm) in zip(spans, choice):
        tr = laps[k]
        sel = (d >= a) & (d <= b)
        speed[sel] = tr.speed[sel]
        step_dt = np.diff(tr.t, prepend=tr.t[0])
        dt[sel & (d > a)] = step_dt[sel & (d > a)]
        pieces.append(IdealPiece(a, b, k, tm))
    total = float(sum(p.time for p in pieces))
    return IdealLap(time=total, pieces=pieces, speed=speed, t=np.cumsum(dt), merged_junctions=merged)


def corner_bounds(corners: list[CornerDef], ref: LapTrace) -> list[float]:
    if not corners:
        return [float(ref.d[0]), float(ref.d[-1])]
    return [corners[0].seg_start] + [c.seg_end for c in corners]


# --------------------------------------------------------------------------- trajectory


@dataclass
class Trajectory:
    offsets: list[np.ndarray]        # per lap, signed lateral offset (m) from the reference line
    width_min: np.ndarray            # envelope of offsets across laps
    width_max: np.ndarray

    @property
    def usable_width(self) -> np.ndarray:
        return self.width_max - self.width_min


def lateral_offset(lap: LapTrace, ref: LapTrace) -> np.ndarray:
    """Signed horizontal offset of ``lap`` from the reference line at equal distance.

    Positive = to the right normal (t_z, -t_x) of the reference tangent in
    the x-z plane; use ``inside_offset`` for a convention-free reading.
    """
    tx = np.gradient(ref.x)
    tz = np.gradient(ref.z)
    norm = np.hypot(tx, tz)
    norm[norm == 0] = 1.0
    nx, nz = tz / norm, -tx / norm
    return (lap.x - ref.x) * nx + (lap.z - ref.z) * nz


def inside_offset(offset: float, corner: CornerDef) -> float:
    """Offset towards the inside of the corner (+) or the outside (-).

    Turning towards the right normal means heading decreasing, i.e. curvature
    dθ/ds < 0 (corner.direction = -1).
    """
    return offset * (-corner.direction)


def trajectory(laps: list[LapTrace], ref: LapTrace) -> Trajectory:
    offsets = [lateral_offset(tr, ref) for tr in laps]
    stack = np.vstack(offsets + [np.zeros_like(ref.d)])
    return Trajectory(offsets, np.nanmin(stack, axis=0), np.nanmax(stack, axis=0))


# --------------------------------------------------------------------------- estimates


@dataclass
class BrakingEstimate:
    """Prudent estimate (always shown as "stima")."""

    corner: int
    shift_m: float           # how much later the reference could brake (<= max_shift)
    margin_m: float          # uncapped margin
    best_mean_decel: float   # m/s^2, best demonstrated in this corner with this car
    ref_mean_decel: float


def braking_estimate(corner: int, ref_m: CornerMetrics, all_m: list[CornerMetrics], cfg: dict) -> BrakingEstimate | None:
    """Margin on the reference braking point from the best deceleration demonstrated.

    Distance needed to go from the reference entry speed to the reference
    minimum speed at the best mean deceleration actually reached in this
    corner; the difference with the reference braking distance is the
    margin, capped at ``max_shift_m`` (brief: never more than 5 m at a time).
    """
    if ref_m.brake_point is None or ref_m.mean_decel is None or ref_m.entry_speed_kmh is None:
        return None
    decels = [m.mean_decel for m in all_m if m.mean_decel is not None]
    if not decels:
        return None
    best = max(decels)
    vb, va = ref_m.entry_speed_kmh / 3.6, ref_m.vmin_kmh / 3.6
    needed = (vb * vb - va * va) / (2 * best)
    actual = ref_m.apex - ref_m.brake_point
    margin = actual - needed
    if margin < cfg["min_shift_m"]:
        return None
    return BrakingEstimate(corner, min(margin, cfg["max_shift_m"]), margin, best, ref_m.mean_decel)


# --------------------------------------------------------------------------- confidence


def confidence(n_valid: int, brake_std: float | None, cfg_ref: dict, inconsistent_std: float) -> float:
    """0..1 = laps factor x consistency factor (documented in docs/ANALYSIS.md)."""
    if n_valid < cfg_ref["min_valid_laps"]:
        return 0.0
    laps_factor = min(1.0, n_valid / cfg_ref["confidence_full_laps"])
    cons = 1.0 if brake_std is None else 1.0 / (1.0 + (brake_std / inconsistent_std) ** 2)
    return round(laps_factor * cons, 2)


def nan_safe(x: float | None) -> float | None:
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else x
