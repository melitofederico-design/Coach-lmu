"""Pure summary of an event stream (no I/O): rates, sessions, laps from scoring."""

from __future__ import annotations

from array import array
from dataclasses import dataclass, field, replace
from typing import Iterable

import numpy as np

from coach_lmu.core.laps import SessionNumbers
from coach_lmu.sources.base import Compound, Event, ScoringSample, SessionInfo, SourceStatus, TelemetrySample


@dataclass
class LapRecord:
    session: int
    lap_number: int          # completed-lap count after this lap (1-based)
    lap_time: float
    sector1: float
    sector2: float           # cumulative S1+S2, as the game reports it
    invalidated: bool        # cancelled by the game (see RawLap.counted)

    @property
    def sector3(self) -> float:
        return self.lap_time - self.sector2 if self.sector2 > 0 else -1.0


@dataclass
class SessionSummary:
    sessions: list[SessionInfo] = field(default_factory=list)
    statuses: list[str] = field(default_factory=list)
    telemetry_count: int = 0
    scoring_count: int = 0
    telemetry_hz: float = 0.0
    scoring_hz: float = 0.0
    duration_s: float = 0.0
    max_speed_kmh: float = 0.0
    laps: list[LapRecord] = field(default_factory=list)


def _rate(times: array) -> float:
    gaps = np.diff(np.array(times))
    gaps = np.sort(gaps[gaps > 0])
    if not len(gaps):
        return 0.0
    return float(1.0 / gaps[len(gaps) // 2])      # median, robust to session restarts


def summarize(events: Iterable[Event]) -> SessionSummary:
    out = SessionSummary()
    tel_t, sco_t = array("d"), array("d")
    number = SessionNumbers()
    session_no = 0
    last_total: int | None = None
    lap_invalid = pits = False
    flag = 2
    duration = 0.0
    seg_start: float | None = None
    seg_last = 0.0
    for ev in events:
        if isinstance(ev, SessionInfo):
            out.sessions.append(ev)
            session_no = number.start(ev.session)
            last_total = None
            if seg_start is not None:
                duration += seg_last - seg_start
            seg_start = None
        elif isinstance(ev, Compound):
            if out.sessions and not any(lap.session == session_no for lap in out.laps):   # before the first lap: the real start
                out.sessions[-1] = replace(out.sessions[-1], front_compound=ev.front, rear_compound=ev.rear)
        elif isinstance(ev, SourceStatus):
            out.statuses.append(ev.state.value)
        elif isinstance(ev, TelemetrySample):
            if out.telemetry_count == 0 or seg_start is None:
                number.driven()
            out.telemetry_count += 1
            tel_t.append(ev.elapsed_time)
            if seg_start is None:
                seg_start = ev.elapsed_time
            seg_last = ev.elapsed_time
            out.max_speed_kmh = max(out.max_speed_kmh, ev.speed * 3.6)
            lap_invalid = lap_invalid or ev.lap_invalidated
        elif isinstance(ev, ScoringSample):
            out.scoring_count += 1
            sco_t.append(ev.current_et)
            if last_total is not None and ev.total_laps < last_total:
                session_no = number.restart()
                lap_invalid = pits = False
            if last_total is not None and ev.total_laps > last_total:
                cancelled = ev.last_lap_time <= 0 and flag != 2 and not pits
                out.laps.append(
                    LapRecord(session_no, ev.total_laps, ev.last_lap_time,
                              ev.last_sector1, ev.last_sector2, lap_invalid or cancelled)
                )
                lap_invalid = pits = False
            pits = pits or ev.in_pits
            last_total, flag = ev.total_laps, ev.count_lap_flag
    if seg_start is not None:
        duration += seg_last - seg_start
    out.duration_s = duration
    out.telemetry_hz = _rate(tel_t)
    out.scoring_hz = _rate(sco_t)
    return out
