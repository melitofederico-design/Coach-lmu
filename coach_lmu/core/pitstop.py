"""What a stop costs, measured on the driver's own passages through the pit lane. Pure (ADR-0030).

Two separate things, which can come from different passages: the time lost by going through the lane, from before the
braking to back at speed, and how fast fuel and energy are filled.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

from coach_lmu.core.laps import LapTrace
from coach_lmu.sources.base import CAR_FIELDS, CarState, ScoringSample, SessionInfo, TelemetrySample, WHEEL_FIELDS

_FUEL, _ENERGY = CAR_FIELDS.index("fuel"), CAR_FIELDS.index("virtual_energy")
_WEAR = WHEEL_FIELDS.index("wear")
_NEW_TYRE = 0.0005         # what is left of a tyre only goes up when another one is fitted
_STANDING = 0.5            # m/s
_STOPPED = 4               # mPitState while the crew works on the car (seen in the recordings)


@dataclass(frozen=True)
class Passage:
    car: str
    track: str
    start_d: float = 0.0               # the stretch that was timed, on the lap; it can cross the line
    end_d: float = 0.0
    time_s: float = 0.0                # 0: not a whole passage from the track to the track
    still_s: float = 0.0
    fill_s: float = 0.0                # with fuel or energy going in
    fuel_l_s: float = 0.0              # litres per second; 0: not measured
    energy_s: float = 0.0              # share per second
    tyres: bool = False                # at least one changed

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Stops:
    lost_s: float = 0.0                # median, without changing tyres; 0: not measured
    complete: int = 0                  # stops with a refill behind ``lost_s``; 0: only drive-throughs, without the time standing
    through: int = 0
    fuel_l_s: float = 0.0
    energy_s: float = 0.0
    fills: int = 0
    tyre_s: float = 0.0                # more when the tyres are changed; 0: not measured
    tyre_stops: int = 0

    def refuel_s(self, tank_l: float, fuel_share: float, energy_share: float) -> float:
        """Seconds for a full load of what limits the stint, when both are filled together; 0: not measured."""
        need = max(fuel_share, energy_share)
        fuel = tank_l / self.fuel_l_s * fuel_share if self.fuel_l_s > 0 else 0.0
        energy = energy_share / self.energy_s if self.energy_s > 0 else 0.0
        measured = energy > 0 if energy_share > fuel_share else fuel > 0
        return max(fuel, energy) / need if need > 0 and measured else 0.0


def _rate(t: np.ndarray, v: np.ndarray, least: float, noise: float) -> tuple[float, float, float]:
    """(per second, begin, end) of the filling."""
    up = np.flatnonzero(np.diff(v) > noise)
    if not len(up):
        return 0.0, 0.0, 0.0
    a, b = up[0], up[-1] + 1
    return (float((v[b] - v[a]) / (t[b] - t[a])) if v[b] - v[a] >= least else 0.0), float(t[a]), float(t[b])


def _passage(info: SessionInfo, rows: list[tuple], i: int, j: int, speeds: list, cars: list, cfg: dict) -> Passage | None:
    """``rows[i:j]`` are in the pit lane. rows: (time, distance driven, in the lane, stopped, in the garage)."""
    garage = next((r[0] for r in rows[i:j] if r[4]), np.inf)
    begin, end = rows[i][0], min(rows[j - 1][0], garage)
    out = {}
    work = [c for c in cars if begin <= c[0] <= end]
    if any(r[3] for r in rows[i:j]) and len(work) > 2:
        t = np.array([c[0] for c in work])
        fuel, a, b = _rate(t, np.array([c[1] for c in work]), cfg["min_fill_l"], 1e-3)
        energy, c, d = _rate(t, np.array([c[2] for c in work]), cfg["min_fill_energy"], 1e-5)
        spans = [(x, y) for r, x, y in ((fuel, a, b), (energy, c, d)) if r > 0]
        if spans:
            out = {"fuel_l_s": fuel, "energy_s": energy, "fill_s": max(y for _, y in spans) - min(x for x, _ in spans)}
    if len(work) > 1 and any(b - a > _NEW_TYRE for x, y in zip(work, work[1:]) for a, b in zip(x[3], y[3])):
        out["tyres"] = True
    before, after = rows[i][1] - cfg["stop_before_m"], rows[j - 1][1] + cfg["stop_after_m"]
    if i > 0 and garage == np.inf and rows[0][1] <= before and rows[-1][1] >= after:
        a = max(k for k in range(i + 1) if rows[k][1] <= before)
        b = min(k for k in range(j - 1, len(rows)) if rows[k][1] >= after)
        if not any(r[2] for r in (*rows[a:i], *rows[j:b + 1])):                # another passage is too close
            at = lambda k, d: float(np.interp(d, [rows[k][1], rows[k + 1][1]], [rows[k][0], rows[k + 1][0]]))
            still = sum(dt for t, v, dt in speeds if begin <= t <= end and v < _STANDING)
            out |= {"start_d": before % info.track_length, "end_d": after % info.track_length,
                    "time_s": at(b - 1, after) - at(a, before), "still_s": still}
    return Passage(info.vehicle_model, info.track_name, **out) if out else None


def passages(events, cfg: dict) -> list[Passage]:
    out: list[Passage] = []
    info: SessionInfo | None = None
    rows: list[tuple] = []
    speeds: list[tuple] = []
    cars: list[tuple] = []
    last: ScoringSample | None = None
    lane, last_t = False, None

    def close() -> None:
        i = 0
        while i < len(rows):
            j = i
            while j < len(rows) and rows[j][2]:
                j += 1
            if j > i and info is not None:
                p = _passage(info, rows, i, j, speeds, cars, cfg)
                if p is not None:
                    out.append(p)
            i = max(j, i + 1)
        rows.clear(), speeds.clear(), cars.clear()

    for e in events:
        if isinstance(e, SessionInfo):
            close()
            info, last, lane, last_t = e, None, False, None
        elif isinstance(e, ScoringSample):
            d = 0.0
            if last is not None and rows:
                dt, half = e.current_et - last.current_et, e.track_length / 2
                step = (e.lap_dist - last.lap_dist + half) % e.track_length - half
                if not 0 < dt < 2 or abs(step) > 120 * dt + 20:                # a hole, a new session or back to the garage
                    close()
                else:
                    d = rows[-1][1] + step
            if not rows:
                d = e.lap_dist
            rows.append((e.current_et, d, e.in_pits, e.pit_state == _STOPPED, e.in_garage))
            last, lane = e, e.in_pits
        elif isinstance(e, TelemetrySample):
            if lane and last_t is not None and 0 < e.elapsed_time - last_t < 1:
                speeds.append((e.elapsed_time, e.speed, e.elapsed_time - last_t))
            last_t = e.elapsed_time
        elif isinstance(e, CarState) and lane:
            cars.append((e.elapsed_time, e.car[_FUEL], e.car[_ENERGY], e.wheels[_WEAR::len(WHEEL_FIELDS)]))
    close()
    return out


def _racing(laps: list[LapTrace], p: Passage) -> float:
    """The usual time over the same stretch without stopping."""
    def one(t: LapTrace) -> float:
        a, b = t.time_at(p.start_d), t.time_at(p.end_d)
        return b - a if p.end_d >= p.start_d else t.lap_time - a + b
    return float(np.median([one(t) for t in laps]))


def measure_stops(found: list[Passage], car: str, track: str, laps: list[LapTrace], cfg: dict) -> Stops | None:
    """The lane belongs to the track, the filling to the car."""
    mine = [p for p in found if p.car == car]
    med = lambda v: float(np.median(v)) if v else 0.0
    full, through, tyres = [], [], []
    for p in mine if laps else ():
        if p.track != track or p.time_s <= 0:
            continue
        lost = p.time_s - p.fill_s - _racing(laps, p)
        if not 0 < lost <= cfg["stop_max_s"]:                                  # standing there for other reasons
            continue
        if p.tyres:
            tyres.append(lost)
        elif p.fill_s > 0:
            full.append(lost)
        elif p.still_s < 1.0:
            through.append(lost)
    fuel, energy = [p.fuel_l_s for p in mine if p.fuel_l_s > 0], [p.energy_s for p in mine if p.energy_s > 0]
    if not (full or through or tyres or fuel or energy):
        return None
    base = med(full or through)                              # without one, how much is due to the tyres is not known
    return Stops(base, len(full), len(through), med(fuel), med(energy), max(len(fuel), len(energy)),
                 max(0.0, med(tyres) - base) if tyres and base else 0.0, len(tyres))
