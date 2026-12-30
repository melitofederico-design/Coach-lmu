"""Laps of the other cars as a reference (ADR-0013). Pure: no I/O, no Qt.

LMU publishes the telemetry of every car, online ones included. ``RivalLaps``
turns the frames of the cars of the player's own model into complete,
quality-checked laps; ``step_targets`` moves the driver towards a faster
lap in small steps, never straight to someone else's braking point.
No driver name or id is read or kept.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

import numpy as np

from coach_lmu.core import lap_filter
from coach_lmu.core.laps import CHANNELS, LapTrace, RawLap, rebuild_distance, resample, split_laps
from coach_lmu.core.metrics import CornerMetrics
from coach_lmu.sources.base import RivalFrame, RivalLap, ScoringSample, SessionInfo, TelemetrySample

RIVAL_LABEL = "il più veloce con la tua stessa auto"
_MAX_EVENTS = 60000            # a car that never completes a lap must not grow without bound

# reasons a lap is not used (written to the log, to judge the data of online cars)
NOT_OFFICIAL = "tempo non ufficiale"
LOW_RATE = "frequenza bassa"
GAPS = "buchi nei dati"
TIME_MISMATCH = "tempo incoerente"
BRAKE_MISMATCH = "freno incoerente con la velocità"


@dataclass
class _Car:
    events: list = field(default_factory=list)
    last_total: int | None = None
    last_flag: int = -1
    pending: tuple[ScoringSample, int] | None = None     # (first row after the line, flag before it)
    last_pos: tuple | None = None
    model: str = ""
    compound: str = ""
    lap_fuel: float | None = None                          # at the start of the lap being driven
    done_fuel: float | None = None                         # at the start of the lap just completed


def brake_agreement(raw: RawLap, min_brake: float = 0.3, min_speed: float = 15.0) -> float:
    """Share of the braking samples in which the car really slows down."""
    if raw.n < 10:
        return 0.0
    decel = -np.gradient(raw.speed, raw.t)
    on = (raw.brake > min_brake) & (raw.speed > min_speed)
    return float(np.mean(decel[on] > 1.0)) if on.any() else 0.0


def quality_problems(raw: RawLap, cfg: dict) -> list[str]:
    """Checks on top of the lap filter: is another car's data good enough to brake by?"""
    out = []
    dt = np.diff(raw.t)
    if 1.0 / max(float(np.median(dt)), 1e-6) < cfg["min_rate_hz"]:
        out.append(LOW_RATE)
    if float(dt.max()) > cfg["max_gap_s"]:
        out.append(GAPS)
    if abs(float(raw.t[-1] - raw.t[0]) - raw.lap_time) > cfg["max_time_error_s"]:
        out.append(TIME_MISMATCH)
    if brake_agreement(raw) < cfg["min_brake_agreement"]:
        out.append(BRAKE_MISMATCH)
    return out


class RivalLaps:
    """Feed it frames; it returns a ``RivalLap`` when a car sets the fastest lap seen with that much fuel or more."""

    def __init__(self, cfg: dict) -> None:
        self.cfg, self.rcfg = cfg, cfg["rivals"]
        self.info: SessionInfo | None = None
        self.cars: dict[int, _Car] = {}
        self.best: dict[tuple, list[tuple[float, int]]] = {}      # conditions -> (lap time, fuel band)
        self.stats: Counter = Counter()
        self.rates: list[float] = []

    def on_session(self, info: SessionInfo) -> None:
        self.info = info
        self.cars = {}

    def on_frame(self, f: RivalFrame) -> RivalLap | None:
        if self.info is None:
            return None
        car = self.cars.setdefault(f.car, _Car())
        car.model, car.compound = f.model, f.compound or car.compound
        if f.telemetry is not None:
            s = f.telemetry
            pos = (s.pos_x, s.pos_y, s.pos_z)
            if pos != car.last_pos:                      # a repeated frame is not a new sample
                car.last_pos = pos
                car.events.append(s)
            if len(car.events) > _MAX_EVENTS:
                car.events.clear()
        return self._scoring(f.car, car, f.scoring, f.fuel) if f.scoring is not None else None

    def _scoring(self, number: int, car: _Car, s: ScoringSample, fuel: float | None) -> RivalLap | None:
        if car.last_total is not None and s.total_laps > car.last_total:
            car.pending = (s, car.last_flag)
            car.done_fuel, car.lap_fuel = car.lap_fuel, None
        if car.lap_fuel is None:
            car.lap_fuel = fuel
        car.last_total, car.last_flag = s.total_laps, s.count_lap_flag
        car.events.append(s)
        if car.pending is None:
            return None
        row, flag = car.pending
        newest = next((e for e in reversed(car.events) if isinstance(e, TelemetrySample)), None)
        if newest is None or newest.elapsed_time < row.current_et - 0.5:
            if s.current_et - row.current_et > 3.0:
                car.pending = None
            return None
        raw = None
        cond = (self.info.track_name, car.model, car.compound, row.avg_path_wetness > self._wet, row.raining > 0)
        faster = row.last_lap_time > 0.0 and not self._beaten(cond, row.last_lap_time, fuel_band(car.done_fuel))
        if faster:
            closed = [r for r in split_laps([self.info, *car.events]) if r.closed]
            if not closed and s.current_et - row.current_et <= 3.0:
                return None                              # the telemetry lap number turns a little later
            raw = closed[-1] if closed else None
        car.pending = None
        lap_start = next((i for i, e in enumerate(car.events) if isinstance(e, TelemetrySample)
                          and e.lap_number == newest.lap_number), len(car.events))
        car.events = car.events[lap_start:]
        self.stats["giri visti"] += 1
        if raw is None:
            return None
        return self._check(number, car, raw, row, flag, cond)

    def _beaten(self, cond: tuple, lap_time: float, band: int) -> bool:
        """A lap at least as fast is known with the same fuel or more (unknown fuel: only among its likes)."""
        return any(t <= lap_time and (b >= band if band >= 0 else b < 0) for t, b in self.best.get(cond, []))

    @property
    def _wet(self) -> float:
        return self.cfg["conditions"]["wet_path_wetness"]

    def _check(self, number: int, car: _Car, raw: RawLap, row: ScoringSample, flag: int,
               cond: tuple) -> RivalLap | None:
        raw.lap_time = row.last_lap_time
        raw.sector1, raw.sector2 = row.last_sector1, row.last_sector2
        raw.distance = rebuild_distance(raw)
        rate = lap_filter.telemetry_rate([raw])
        self.rates.append(rate)
        problems = list(lap_filter.classify(raw, self.cfg["lap_filter"], rate).reasons)
        # the game counts a valid lap: it is the car's official best, or its flag says "count lap and time" (2)
        if abs(row.best_lap_time - row.last_lap_time) > 0.002 and flag != 2:
            problems.append(NOT_OFFICIAL)
        problems += quality_problems(raw, self.rcfg)
        trace = resample(raw, self.cfg["resample"]["step_m"], self.cfg["resample"]["edge_fill_m"])
        if not problems and any(np.isnan(getattr(trace, c)).any() for c in CHANNELS):
            problems.append(GAPS)
        if problems:
            self.stats.update(set(problems))
            return None
        self.best.setdefault(cond, []).append((raw.lap_time, fuel_band(car.done_fuel)))
        self.stats["giri usabili"] += 1
        self.stats["con carburante noto"] += car.done_fuel is not None
        return RivalLap(vehicle_model=car.model, track_name=self.info.track_name, track_length=raw.track_length,
                        compound=car.compound, raining=raw.raining, avg_path_wetness=raw.wetness,
                        lap_time=raw.lap_time, step=trace.step,
                        channels={c: getattr(trace, c).astype(np.float32) for c in CHANNELS},
                        fuel=car.done_fuel)

    def summary(self) -> str:
        if not self.stats:
            return ""
        rate = f"{np.median(self.rates):.0f} Hz" if self.rates else "–"
        return f"{len(self.cars)} auto · {rate} · " + " · ".join(f"{k}: {n}" for k, n in sorted(self.stats.items()))


def trace_of(lap: RivalLap) -> LapTrace:
    ch = {c: np.asarray(v, dtype=float) for c, v in lap.channels.items()}
    return LapTrace(d=np.arange(len(ch["t"])) * lap.step, lap_time=lap.lap_time, label=RIVAL_LABEL,
                    meta={"fuel": lap.fuel}, **ch)


def fuel_band(fuel: float | None) -> int:
    """Tenths of the tank; -1 when the game does not publish it."""
    return -1 if fuel is None else min(int(fuel * 10), 9)


def is_lighter(lap: LapTrace, own_fuel: float | None, max_lighter: float) -> bool:
    """Known to have had clearly less fuel than the driver has."""
    fuel = lap.meta.get("fuel")
    return fuel is not None and own_fuel is not None and fuel < own_fuel - max_lighter


@dataclass
class RivalChoice:
    trace: LapTrace | None = None
    note: str = ""                      # what is known about its fuel (Italian)
    lighter: LapTrace | None = None     # the fastest lap left out because that car was lighter


def choose_rival(rivals: list[LapTrace], own_time: float, own_fuel: float | None, max_lighter: float) -> RivalChoice:
    """The fastest lap worth following: never one set with clearly less fuel than the driver has.

    A lap with known, comparable fuel wins over a faster one whose fuel is not published.
    """
    out = RivalChoice()
    faster = sorted((r for r in rivals if r.lap_time < own_time), key=lambda r: r.lap_time)
    unknown = None
    for r in faster:
        fuel = r.meta.get("fuel")
        if fuel is None or own_fuel is None:
            unknown = unknown or r
        elif is_lighter(r, own_fuel, max_lighter):
            out.lighter = out.lighter or r
        elif out.trace is None:
            out.trace, out.note = r, f"carburante {fuel:.0%}, tu {own_fuel:.0%}"
    if out.trace is None and unknown is not None:
        out.trace, out.note = unknown, "carburante non noto"
    if out.trace is not None and out.lighter is not None and out.lighter.lap_time >= out.trace.lap_time:
        out.lighter = None
    return out


# --------------------------------------------------------------------------- steps


def _towards(base: float, goal: float, step: float) -> float:
    return base + float(np.clip(goal - base, -step, step))


def step_targets(rival: CornerMetrics, own: list[CornerMetrics], cfg: dict,
                 max_shift_m: float) -> tuple[float | None, float | None]:
    """(braking point, minimum speed) to aim at now in one corner.

    ``own``: this corner in the driver's valid laps, oldest first. The base is the median of the last
    laps in which the corner *worked* (time close to the driver's best there), so a step that fails does
    not move the target on, and one repeated successfully does. Where the other driver is not faster, the
    driver's own base stays.
    """
    timed = [m for m in own if m.segment_time is not None]
    if not timed:
        return None, None
    best = min(m.segment_time for m in timed)
    good = [m for m in timed if m.segment_time <= best + cfg["corner_ok_loss_s"]][-cfg["base_laps"]:]
    brakes = [m.brake_point for m in good if m.brake_point is not None]
    vmins = [m.vmin_kmh for m in good if m.vmin_kmh is not None]
    brake = float(np.median(brakes)) if brakes else None
    vmin = float(np.median(vmins)) if vmins else None
    if rival.segment_time is not None and rival.segment_time < best:
        if brake is not None and rival.brake_point is not None:
            brake = _towards(brake, rival.brake_point, max_shift_m)
        if vmin is not None and rival.vmin_kmh is not None:
            vmin = _towards(vmin, rival.vmin_kmh, cfg["vmin_step_kmh"])
    return brake, vmin
