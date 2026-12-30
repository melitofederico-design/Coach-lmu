"""Lap building: split an event stream into laps, rebuild lap distance, resample.

Pure (numpy only, no I/O). Lap distance at telemetry rate follows ADR-0004:
the cumulative path length of the world position, piecewise-calibrated on
the scoring ``lap_dist`` anchors (~5 Hz) of the same lap.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Iterable

import numpy as np

from coach_lmu.sources.base import Compound, Event, FuelSample, ScoringSample, SessionInfo, TelemetrySample, TrackState

CHANNELS = ("t", "speed", "throttle", "brake", "clutch", "steering", "gear", "rpm",
            "x", "y", "z", "yaw_rate")


@dataclass
class RawLap:
    """Telemetry of one lap as recorded (time domain)."""

    info: SessionInfo
    game_session: int
    lap_number: int                      # telemetry lap number
    index: int                           # order of the lap in the recording
    t: np.ndarray
    speed: np.ndarray                    # m/s
    throttle: np.ndarray
    brake: np.ndarray
    clutch: np.ndarray
    steering: np.ndarray
    gear: np.ndarray
    rpm: np.ndarray
    x: np.ndarray
    y: np.ndarray
    z: np.ndarray
    yaw_rate: np.ndarray
    in_pit: np.ndarray                   # bool per sample
    invalidated: bool
    anchors_t: np.ndarray                # scoring times inside the lap
    anchors_d: np.ndarray                # scoring lap distance at those times
    track_length: float
    closed: bool                         # ended by crossing the line (not by end of data)
    lap_time: float = 0.0                # from scoring when available, else from telemetry
    sector1: float = -1.0
    sector2: float = -1.0
    raining: float = 0.0
    wetness: float = 0.0
    fuel: float | None = None            # share of the tank at the start of the lap
    track: TrackState | None = None      # at the start of the lap (recorded since 0.12.0)
    distance: np.ndarray | None = None   # rebuilt lap distance per sample
    counted: bool = True                 # False: the game gave it no time (track limits, lap out of the pits)

    @property
    def n(self) -> int:
        return len(self.t)

    def track_meta(self) -> dict:
        """Older recordings have the temperatures of the session start only, and no grip."""
        s, i = self.track, self.info
        return {"grip": s.grip if s else None, "temp": s.track_temp if s else (i.track_temp or None),
                "air": s.ambient_temp if s else (i.ambient_temp or None), "wet": self.wetness, "rain": self.raining}


@dataclass
class LapTrace:
    """One lap resampled on the fixed distance grid (brief §2: 1 m)."""

    d: np.ndarray                        # grid (m)
    t: np.ndarray                        # time since the lap start (s)
    speed: np.ndarray                    # m/s
    throttle: np.ndarray
    brake: np.ndarray
    clutch: np.ndarray
    steering: np.ndarray
    gear: np.ndarray
    rpm: np.ndarray
    x: np.ndarray
    y: np.ndarray
    z: np.ndarray
    yaw_rate: np.ndarray
    lap_time: float
    label: str = ""                      # e.g. "S1 giro 3" or "#4 S1 giro 3"
    meta: dict = field(default_factory=dict)

    @property
    def step(self) -> float:
        return float(self.d[1] - self.d[0])

    def at(self, channel: str, d: float) -> float:
        return float(np.interp(d, self.d, getattr(self, channel)))

    def time_at(self, d: float) -> float:
        return self.at("t", d)


def counted(laps: list[LapTrace]) -> list[LapTrace]:
    """Without the warm-up laps, kept only for their lap time."""
    return [t for t in laps if not t.meta.get("warm")]


# a session restarted in the game counts its laps from zero again under the same number: keep the two apart
RESTART = 100


class SessionNumbers:
    """A number of its own for every session of a recording, also when the game uses the same one again."""

    def __init__(self) -> None:
        self.now = 0
        self._used: set[int] = set()

    def start(self, number: int) -> int:
        while number in self._used:
            number += RESTART
        self.now = number
        return number

    def driven(self) -> None:
        """There is data: the next session cannot have this number."""
        self._used.add(self.now)

    def restart(self) -> int:
        self.driven()
        return self.start(self.now)


# --------------------------------------------------------------------------- split


class _LapAccumulator:
    def __init__(self, info: SessionInfo, game_session: int, lap_number: int, index: int) -> None:
        self.info = info
        self.game_session = game_session
        self.lap_number = lap_number
        self.index = index
        self.rows: list[tuple] = []
        self.pit: list[bool] = []
        self.invalid = False
        self.anchors: list[tuple[float, float]] = []
        self.track_length = info.track_length
        self.rain: list[float] = []
        self.wet: list[float] = []
        self.fuel: float | None = None
        self.track: TrackState | None = None

    def add(self, s: TelemetrySample) -> None:
        self.rows.append((s.elapsed_time, s.speed, s.throttle, s.brake, s.clutch, s.steering,
                          s.gear, s.rpm, s.pos_x, s.pos_y, s.pos_z, s.yaw_rate))
        self.pit.append(s.in_pit_lane)
        self.invalid = self.invalid or s.lap_invalidated

    def build(self, closed: bool) -> RawLap | None:
        if len(self.rows) < 2:
            return None
        a = np.asarray(self.rows, dtype=float)
        anchors = np.asarray(self.anchors, dtype=float).reshape(-1, 2)
        return RawLap(
            info=self.info, game_session=self.game_session, lap_number=self.lap_number,
            index=self.index, t=a[:, 0], speed=a[:, 1], throttle=a[:, 2], brake=a[:, 3],
            clutch=a[:, 4], steering=a[:, 5], gear=a[:, 6], rpm=a[:, 7], x=a[:, 8], y=a[:, 9],
            z=a[:, 10], yaw_rate=a[:, 11], in_pit=np.asarray(self.pit, dtype=bool),
            invalidated=self.invalid, anchors_t=anchors[:, 0], anchors_d=anchors[:, 1],
            track_length=self.track_length, closed=closed,
            raining=float(np.mean(self.rain)) if self.rain else 0.0,
            wetness=float(np.mean(self.wet)) if self.wet else 0.0, fuel=self.fuel,
            track=self.track,
        )


class LapSplitter:
    """Builds the laps from the events, a piece at a time.

    A lap is ``closed`` when the next lap started in the same game session;
    the last lap of a session (or of the recording) is not. Lap and sector
    times come from the scoring row that reports the completed lap: only the
    last lap of ``laps`` can still change.
    """

    def __init__(self) -> None:
        self.laps: list[RawLap] = []
        self._info: SessionInfo | None = None
        self._number = SessionNumbers()
        self._session = 0
        self._cur: _LapAccumulator | None = None
        self._last_total: int | None = None
        self._flag = 2                       # mCountLapFlag of the latest scoring row
        self._pending: ScoringSample | None = None
        self._fuel: float | None = None
        self._track: TrackState | None = None

    def open_lap(self) -> RawLap | None:
        """The lap under way, as it is now."""
        return self._cur.build(False) if self._cur is not None else None

    def close(self, closed: bool = False) -> None:
        if self._cur is not None:
            lap = self._cur.build(closed)
            if lap is not None:
                self.laps.append(lap)
        self._cur = None

    def feed(self, ev: Event) -> None:
        cur = self._cur
        if isinstance(ev, TelemetrySample):
            if self._info is None:
                return
            if cur is not None and ev.lap_number != cur.lap_number:
                self.close(ev.lap_number == cur.lap_number + 1)
                if ev.lap_number < cur.lap_number:
                    self._session = self._number.restart()
            if self._cur is None:
                self._number.driven()
                self._cur = _LapAccumulator(self._info, self._session, ev.lap_number, len(self.laps))
                self._cur.fuel, self._cur.track = self._fuel, self._track
                if self._pending is not None:
                    _add_anchor(self._cur, self._pending)
                    self._pending = None
            self._cur.add(ev)
        elif isinstance(ev, ScoringSample):
            if self._last_total is not None and ev.total_laps > self._last_total:
                # the lap that just ended is the last closed one
                target = next((lap for lap in reversed(self.laps) if lap.game_session == self._session), None)
                # the flag goes to 1 while the game judges an off, and stays there if the lap is cancelled:
                # only its last value before the line counts
                if target is not None and ev.last_lap_time <= 0 and self._flag != 2:
                    target.counted = False
                if target is not None and target.lap_time <= 0 and ev.last_lap_time > 0:
                    target.lap_time = ev.last_lap_time
                    target.sector1 = ev.last_sector1
                    target.sector2 = ev.last_sector2
            self._last_total, self._flag = ev.total_laps, ev.count_lap_flag
            if cur is not None:
                _add_anchor(cur, ev)
            else:
                self._pending = ev
        elif isinstance(ev, SessionInfo):
            self.close(False)
            self._info = ev
            self._session = self._number.start(ev.session)
            self._last_total = None
            self._fuel = self._track = None
        elif isinstance(ev, FuelSample):
            self._fuel = ev.fuel
            if cur is not None and cur.fuel is None:
                cur.fuel = ev.fuel
        elif isinstance(ev, Compound):
            if self._info is not None:                       # a lap belongs to the tyres it ends on
                self._info = replace(self._info, front_compound=ev.front, rear_compound=ev.rear)
                if cur is not None:
                    cur.info = self._info
        elif isinstance(ev, TrackState):
            self._track = ev
            if cur is not None and cur.track is None:
                cur.track = ev


def split_laps(events: Iterable[Event]) -> list[RawLap]:
    """Split a recorded event stream into laps (telemetry lap number changes)."""
    s = LapSplitter()
    for ev in events:
        s.feed(ev)
    s.close(False)
    return s.laps


def _add_anchor(acc: _LapAccumulator, ev: ScoringSample) -> None:
    acc.anchors.append((ev.current_et, ev.lap_dist))
    if ev.track_length > 0:
        acc.track_length = ev.track_length
    acc.rain.append(ev.raining)
    acc.wet.append(ev.avg_path_wetness)


# --------------------------------------------------------------------------- distance


def path_length(x: np.ndarray, y: np.ndarray, z: np.ndarray) -> np.ndarray:
    seg = np.sqrt(np.diff(x) ** 2 + np.diff(y) ** 2 + np.diff(z) ** 2)
    return np.concatenate([[0.0], np.cumsum(seg)])


def rebuild_distance(lap: RawLap) -> np.ndarray:
    """Lap distance per telemetry sample (ADR-0004).

    Path length is mapped piecewise-linearly onto the scoring anchors, so
    the result is the game's own track coordinate at every scoring update
    and follows the driven path in between. Anchors that disagree with the
    position along the lap (e.g. a stale scoring row across the line) are
    dropped. Outside the anchors the path length is scaled by the overall
    ratio.
    """
    s_arc = path_length(lap.x, lap.y, lap.z)
    total = s_arc[-1]
    L = lap.track_length
    if total <= 0:
        return s_arc
    ok_t = (lap.anchors_t >= lap.t[0]) & (lap.anchors_t <= lap.t[-1])
    a_arc = np.interp(lap.anchors_t[ok_t], lap.t, s_arc)
    a_d = lap.anchors_d[ok_t]
    if L > 0 and lap.closed and len(a_d):
        keep = np.abs(a_d / L - a_arc / total) < 0.2
        a_arc, a_d = a_arc[keep], a_d[keep]
    # strictly increasing in both coordinates
    sel_arc, sel_d = [], []
    for sa, sd in zip(a_arc, a_d):
        if not sel_arc or (sa > sel_arc[-1] + 1e-6 and sd > sel_d[-1] + 1e-6):
            sel_arc.append(sa)
            sel_d.append(sd)
    if len(sel_arc) < 2:
        scale = L / total if (L > 0 and lap.closed) else 1.0
        return s_arc * scale
    sel_arc_a, sel_d_a = np.asarray(sel_arc), np.asarray(sel_d)
    scale = (sel_d_a[-1] - sel_d_a[0]) / (sel_arc_a[-1] - sel_arc_a[0])
    d = np.interp(s_arc, sel_arc_a, sel_d_a)
    before = s_arc < sel_arc_a[0]
    after = s_arc > sel_arc_a[-1]
    d[before] = sel_d_a[0] - (sel_arc_a[0] - s_arc[before]) * scale
    d[after] = sel_d_a[-1] + (s_arc[after] - sel_arc_a[-1]) * scale
    return d


# --------------------------------------------------------------------------- resample


def lap_time_of(lap: RawLap) -> float:
    if lap.lap_time > 0:
        return lap.lap_time
    dt = float(np.median(np.diff(lap.t))) if lap.n > 1 else 0.0
    return float(lap.t[-1] - lap.t[0] + dt)


def resample(lap: RawLap, step: float = 1.0, edge_fill_m: float = 5.0) -> LapTrace:
    """Resample a lap on the distance grid 0, step, ... <= track length.

    Grid points the lap does not cover (incomplete laps) are NaN. A gap of at
    most ``edge_fill_m`` between the first/last sample and the line counts as
    covered: at 100 Hz and 70 m/s the last real sample can be 2-3 m short of it.
    Time is relative to the interpolated crossing of distance 0.
    """
    d = lap.distance if lap.distance is not None else rebuild_distance(lap)
    lap.distance = d
    # keep strictly increasing distance (car stopped / reversing)
    keep = np.concatenate([[True], np.diff(np.maximum.accumulate(d)) > 1e-6])
    d_k = np.maximum.accumulate(d)[keep]
    L = lap.track_length if lap.track_length > 0 else float(d_k[-1])
    grid = np.arange(0.0, math.floor(L / step) * step + step / 2, step)
    edge = max(step, edge_fill_m)
    covered = (grid >= d_k[0] - edge) & (grid <= d_k[-1] + edge)

    def ch(values: np.ndarray) -> np.ndarray:
        out = np.interp(grid, d_k, values[keep])
        out[~covered] = np.nan
        return out

    t = np.interp(grid, d_k, lap.t[keep], left=np.nan, right=np.nan)
    # extrapolate time a little at both ends (first sample is just after the line)
    if np.isnan(t[0]) and covered[0] and len(d_k) > 1:
        v0 = max(float(lap.speed[keep][0]), 1.0)
        t[0] = lap.t[keep][0] - (d_k[0] - grid[0]) / v0
    for i in range(1, len(grid)):
        if np.isnan(t[i]) and covered[i] and not np.isnan(t[i - 1]):
            v = max(float(lap.speed[keep][-1]), 1.0)
            t[i] = t[i - 1] + step / v
    finite = np.flatnonzero(~np.isnan(t))
    t0 = t[finite[0]] if len(finite) else 0.0   # lap that misses the line: first covered point
    gear = lap.gear[keep]
    idx = np.clip(np.searchsorted(d_k, grid, side="right") - 1, 0, len(d_k) - 1)
    gear_grid = gear[idx].astype(float)
    gear_grid[~covered] = np.nan
    return LapTrace(
        d=grid, t=t - t0, speed=ch(lap.speed), throttle=ch(lap.throttle), brake=ch(lap.brake),
        clutch=ch(lap.clutch), steering=ch(lap.steering), gear=gear_grid, rpm=ch(lap.rpm),
        x=ch(lap.x), y=ch(lap.y), z=ch(lap.z), yaw_rate=ch(lap.yaw_rate),
        lap_time=lap_time_of(lap),
        label=f"S{lap.game_session} giro {lap.lap_number}",
        meta={"game_session": lap.game_session, "lap_number": lap.lap_number, "index": lap.index},
    )
