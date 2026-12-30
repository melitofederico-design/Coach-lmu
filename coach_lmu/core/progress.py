"""How a driver's laps change from session to session on one car/track/conditions key (pure)."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from coach_lmu.core.corners import CornerDef, detect_corners, match_corners
from coach_lmu.core.laps import LapTrace, counted


@dataclass
class SessionPoint:
    session_id: int
    date: str                       # UTC text from the database
    n: int
    best: float
    typical: float                  # median of the valid laps
    spread: float | None            # standard deviation, from 3 laps
    fuel: float | None              # median share of the tank, when known


@dataclass
class CornerTrend:
    number: int
    name: str
    first: float                    # median time in the corner window, first session (s)
    last: float

    @property
    def change(self) -> float:
        return self.last - self.first


@dataclass
class Progress:
    points: list[SessionPoint] = field(default_factory=list)
    corners: list[CornerTrend] = field(default_factory=list)      # most improved first


def progress(sessions: list[tuple[int, str, list[LapTrace]]], stored: list[CornerDef], cfg: dict) -> Progress:
    best_of = {sid: min(t.lap_time for t in laps) for sid, _, laps in sessions if laps}          # a record is a record ...
    sessions = [(sid, date, counted(laps) or laps) for sid, date, laps in sessions if laps]     # ... the rest without warm-up
    points = []
    for sid, date, laps in sessions:
        times = [t.lap_time for t in laps]
        fuels = [t.meta["fuel"] for t in laps if t.meta.get("fuel") is not None]
        points.append(SessionPoint(sid, date, len(laps), best_of[sid], float(np.median(times)),
                                   float(np.std(times, ddof=1)) if len(times) >= 3 else None,
                                   float(np.median(fuels)) if fuels else None))
    if len(sessions) < 2:
        return Progress(points)
    best = min((t for _, _, laps in sessions for t in laps), key=lambda t: t.lap_time)
    corners = match_corners(detect_corners(best, cfg["corners"]), stored,
                            cfg["corners"]["renumber_match_tolerance_m"], best)

    def typical(laps: list[LapTrace], c: CornerDef) -> float:
        return float(np.median([t.time_at(c.seg_end) - t.time_at(c.seg_start) for t in laps]))

    trends = [CornerTrend(c.number, c.name, typical(sessions[0][2], c), typical(sessions[-1][2], c)) for c in corners]
    return Progress(points, sorted((t for t in trends if np.isfinite(t.change)), key=lambda t: t.change))
