"""Comparison of two driven lines in one corner (pure): offsets at the braking point, apex and exit."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from coach_lmu.core.corners import CornerDef
from coach_lmu.core.laps import LapTrace
from coach_lmu.core.metrics import CornerMetrics
from coach_lmu.core.reference import inside_offset


def normals(ref: LapTrace) -> tuple[np.ndarray, np.ndarray]:
    """Unit normal of the reference line, on the positive side of ``lateral_offset``."""
    tx, tz = np.gradient(ref.x), np.gradient(ref.z)
    n = np.hypot(tx, tz)
    n[n == 0] = 1.0
    return tz / n, -tx / n


def offset_of(x: np.ndarray, z: np.ndarray, ref: LapTrace) -> np.ndarray:
    """Lateral offset (m) of the line (x, z) from the reference at equal distance."""
    nx, nz = normals(ref)
    return (x - ref.x) * nx + (z - ref.z) * nz


@dataclass
class LineDiff:
    where: str               # "brake" | "apex" | "exit"
    inside_m: float          # + = closer to the inside of the corner than the reference


def line_diffs(offset: np.ndarray, ref: LapTrace, corner: CornerDef, m: CornerMetrics, exit_m: float) -> list[LineDiff]:
    """Where the compared line runs at the reference's braking point, apex and exit."""
    apex = m.apex if m.apex is not None else corner.apex_d
    out = []
    for where, d in (("brake", m.brake_point), ("apex", apex), ("exit", min(apex + exit_m, corner.seg_end))):
        if d is not None:
            v = float(np.interp(d, ref.d, offset))
            if np.isfinite(v):
                out.append(LineDiff(where, inside_offset(v, corner)))
    return out
